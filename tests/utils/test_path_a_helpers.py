import hashlib
import io
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from nanolayer.utils import user as user_mod
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk
from nanolayer.utils.shell_rc import PROFILE_HOOK_MARKER, ShellProfileManager


def test_writable_target_checks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    writable_sub = tmp_path / "nested" / "bin"
    assert LinuxInformationDesk.is_writable_target_dir(writable_sub) is True

    existing_file = tmp_path / "somefile"
    existing_file.write_text("x", encoding="utf-8")
    assert LinuxInformationDesk.is_writable_target_dir(existing_file) is False
    assert LinuxInformationDesk.is_writable_target_file(tmp_path) is False
    assert (
        LinuxInformationDesk.is_writable_target_file(tmp_path / "new" / "tool")
        is True
    )

    monkeypatch.setattr(os, "access", lambda *_args, **_kwargs: False)
    assert LinuxInformationDesk.is_writable_target_dir(writable_sub) is False


def test_gh_release_fails_fast_when_bin_dir_unwritable_and_allows_rootless_custom_bin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("natsort")
    from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller

    monkeypatch.setattr("platform.system", lambda: "Linux")
    custom_bin = tmp_path / "user-bin"

    def _fake_writable(target: str | os.PathLike[str]) -> bool:
        p = Path(target)
        return p == custom_bin or tmp_path in p.parents or p == tmp_path

    monkeypatch.setattr(
        LinuxInformationDesk,
        "is_writable_target_dir",
        staticmethod(_fake_writable),
    )

    with pytest.raises(PermissionError, match="--bin-location"):
        GHReleaseInstaller.install(
            repo="BurntSushi/ripgrep",
            binary_names=["rg"],
            bin_location="/usr/local/bin",
        )

    fake_asset = SimpleNamespace(
        name="rg-linux-x86_64",
        browser_download_url="https://example.invalid/rg",
        size=4,
        digest=None,
    )
    monkeypatch.setattr(
        GHReleaseInstaller,
        "_resolve_release_and_asset",
        classmethod(lambda cls, **_kwargs: ("v14.0.0", fake_asset)),
    )
    monkeypatch.setattr(
        GHReleaseInstaller,
        "_get_asset",
        classmethod(lambda cls, url, headers=None: b"#!/bin/sh\necho rg\n"),
    )

    GHReleaseInstaller.install(
        repo="BurntSushi/ripgrep",
        binary_names=["rg"],
        bin_location=custom_bin,
    )
    assert (custom_bin / "rg").is_file()


def test_resolve_target_user_auto_and_provisioning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_users = {
        "root": user_mod.UserIdentity("root", 0, 0, "/root", "/bin/bash"),
        "vscode": user_mod.UserIdentity(
            "vscode", 1000, 1000, "/home/vscode", "/bin/bash"
        ),
    }
    monkeypatch.delenv("_REMOTE_USER", raising=False)
    monkeypatch.delenv("SUDO_USER", raising=False)
    monkeypatch.delenv("SUDO_UID", raising=False)
    monkeypatch.setattr(
        user_mod,
        "lookup_user",
        lambda spec: fake_users.get(str(spec)),
    )
    monkeypatch.setattr(user_mod, "current_effective_uid", lambda: 0)

    resolved = user_mod.resolve_target_user("auto")
    assert resolved.name == "vscode"
    assert resolved.uid == 1000

    fake_users.pop("vscode")
    with pytest.raises(LookupError, match="--provision-user"):
        user_mod.resolve_target_user("auto")

    invoked_cmds: list[str] = []

    def _fake_invoke(cmd: str, **_kwargs: Any) -> int:
        invoked_cmds.append(cmd)
        fake_users["linuxbrew"] = user_mod.UserIdentity(
            "linuxbrew", 1001, 1001, "/home/linuxbrew", "/bin/bash"
        )
        return 0

    monkeypatch.setattr(
        "shutil.which",
        lambda name: "/usr/sbin/useradd" if name == "useradd" else "/bin/bash",
    )
    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    provisioned = user_mod.resolve_target_user("auto", provision_user="linuxbrew")
    assert provisioned.name == "linuxbrew"
    assert provisioned.uid == 1001
    assert len(invoked_cmds) == 1
    assert "useradd" in invoked_cmds[0] and "linuxbrew" in invoked_cmds[0]

    with pytest.raises(ValueError, match="invalid POSIX username"):
        user_mod.validate_posix_username("-baduser")


def test_invoker_privilege_demotion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brew_user = user_mod.UserIdentity(
        "linuxbrew", 1001, 1001, "/home/linuxbrew", "/bin/bash"
    )
    monkeypatch.setattr(
        "nanolayer.utils.invoker.resolve_target_user",
        lambda spec, provision_user=None: brew_user,
    )
    monkeypatch.setattr("nanolayer.utils.invoker.current_effective_uid", lambda: 0)
    monkeypatch.setattr(
        "nanolayer.utils.invoker.get_supplementary_gids",
        lambda identity: [identity.gid],
    )
    monkeypatch.setenv("SUDO_USER", "root")
    monkeypatch.setenv("SUDO_UID", "0")

    captured_calls: list[dict[str, Any]] = []

    def _fake_subprocess_run(
        argv: list[str],
        *,
        shell: bool = False,
        env: dict[str, str] | None = None,
        check: bool = False,
        **kwargs: Any,
    ) -> SimpleNamespace:
        del check
        captured_calls.append(
            {"argv": argv, "shell": shell, "env": env or {}, "kwargs": kwargs}
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", _fake_subprocess_run)
    monkeypatch.setattr(
        "shutil.which",
        lambda name, path=None: f"/home/linuxbrew/.linuxbrew/bin/{name}",
    )

    rc = Invoker.invoke_argv(
        ["brew", "install", "--ignore-dependencies", "jq"],
        user="auto",
        provision_user="linuxbrew",
        prepend_paths=["/home/linuxbrew/.linuxbrew/bin"],
        envs={"HOMEBREW_NO_AUTO_UPDATE": "1"},
        load_profile=False,
    )
    assert rc == 0
    assert len(captured_calls) == 1
    call = captured_calls[0]
    assert call["shell"] is False
    assert call["argv"] == [
        "/home/linuxbrew/.linuxbrew/bin/brew",
        "install",
        "--ignore-dependencies",
        "jq",
    ]
    assert call["kwargs"]["user"] == 1001
    assert call["kwargs"]["group"] == 1001
    assert call["kwargs"]["extra_groups"] == [1001]
    assert call["env"]["HOME"] == "/home/linuxbrew"
    assert call["env"]["USER"] == "linuxbrew"
    assert call["env"]["LOGNAME"] == "linuxbrew"
    assert call["env"]["HOMEBREW_NO_AUTO_UPDATE"] == "1"
    assert call["env"]["PATH"].startswith("/home/linuxbrew/.linuxbrew/bin")
    assert "SUDO_USER" not in call["env"]
    assert "SUDO_UID" not in call["env"]

    monkeypatch.setattr("nanolayer.utils.invoker.current_effective_uid", lambda: 2000)
    with pytest.raises(PermissionError, match="Root privileges are required"):
        Invoker.invoke_argv(["brew", "--version"], user="linuxbrew", load_profile=False)


def test_exec_cli_command(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("typer")
    from typer.testing import CliRunner

    from nanolayer.__main__ import app

    captured: dict[str, Any] = {}

    def _fake_invoke_argv(args: list[str], **kwargs: Any) -> int:
        captured["args"] = list(args)
        captured["kwargs"] = kwargs
        return 0

    monkeypatch.setattr(Invoker, "invoke_argv", classmethod(lambda cls, a, **k: _fake_invoke_argv(a, **k)))
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "exec",
            "--user",
            "auto",
            "--provision-user",
            "linuxbrew",
            "--prepend-path",
            "/home/linuxbrew/.linuxbrew/bin",
            "--env",
            "HOMEBREW_NO_AUTO_UPDATE=1",
            "--no-load-profile",
            "--",
            "brew",
            "install",
            "jq",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured["args"] == ["brew", "install", "jq"]
    assert captured["kwargs"]["user"] == "auto"
    assert captured["kwargs"]["provision_user"] == "linuxbrew"


def test_download_cli_verifies_sha256_and_cleans_up_on_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("typer")
    from typer.testing import CliRunner

    from nanolayer.__main__ import app
    from nanolayer.cli import helpers as helpers_mod

    runner = CliRunner()
    payload = b"hello nanolayer download\n"
    valid_sha = hashlib.sha256(payload).hexdigest()

    class _FakeResp(io.BytesIO):
        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_args: object) -> None:
            self.close()

    monkeypatch.setattr(
        helpers_mod,
        "_open_download_stream",
        lambda url, headers=None: _FakeResp(payload),
    )

    dest = tmp_path / "bin" / "tool"
    res_ok = runner.invoke(
        app,
        [
            "download",
            "https://example.invalid/tool",
            str(dest),
            "--sha256",
            f"sha256:{valid_sha}",
            "--mode",
            "755",
        ],
    )
    assert res_ok.exit_code == 0, res_ok.output
    assert dest.read_bytes() == payload

    bad_dest = tmp_path / "bin" / "bad-tool"
    res_bad = runner.invoke(
        app,
        [
            "download",
            "https://example.invalid/tool",
            str(bad_dest),
            "--sha256",
            "0" * 64,
        ],
    )
    assert res_bad.exit_code != 0
    assert not bad_dest.exists()
    assert list((tmp_path / "bin").glob(".bad-tool.*")) == []


def test_shell_profile_manager_hooks_rc_files_and_supports_rootless_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sys_profile = tmp_path / "etc" / "profile.d"
    bashrc = tmp_path / "etc" / "bash.bashrc"
    zshrc = tmp_path / "etc" / "zsh" / "zshrc"
    bashrc.parent.mkdir(parents=True)
    zshrc.parent.mkdir(parents=True)
    bashrc.write_text("# existing bashrc\n", encoding="utf-8")
    zshrc.write_text("# existing zshrc\n", encoding="utf-8")

    snippet = ShellProfileManager.write_profile_snippet(
        "homebrew",
        envs={"HOMEBREW_PREFIX": "/home/linuxbrew/.linuxbrew"},
        prepend_paths=["/home/linuxbrew/.linuxbrew/bin"],
        system_profile_dir=sys_profile,
        system_rc_candidates=(bashrc, zshrc),
    )
    ShellProfileManager.write_profile_snippet(
        "homebrew",
        envs={"HOMEBREW_PREFIX": "/home/linuxbrew/.linuxbrew"},
        prepend_paths=["/home/linuxbrew/.linuxbrew/bin"],
        system_profile_dir=sys_profile,
        system_rc_candidates=(bashrc, zshrc),
    )

    snippet_text = snippet.read_text(encoding="utf-8")
    assert snippet_text.count("export HOMEBREW_PREFIX=/home/linuxbrew/.linuxbrew") == 1
    assert snippet_text.count("/home/linuxbrew/.linuxbrew/bin") == 2
    assert bashrc.read_text(encoding="utf-8").count(PROFILE_HOOK_MARKER) == 1
    assert zshrc.read_text(encoding="utf-8").count(PROFILE_HOOK_MARKER) == 1

    user_home = tmp_path / "home" / "vscode"
    user_home.mkdir(parents=True)
    real_writable = LinuxInformationDesk.is_writable_target_dir
    monkeypatch.setattr(
        LinuxInformationDesk,
        "is_writable_target_dir",
        staticmethod(
            lambda p: False if Path(p) == sys_profile else real_writable(p)
        ),
    )
    user_snippet = ShellProfileManager.write_profile_snippet(
        "local-bin",
        prepend_paths=[str(user_home / ".local" / "bin")],
        system_profile_dir=sys_profile,
        user_home=user_home,
    )
    assert user_snippet == (
        user_home / ".config" / "nanolayer" / "profile.d" / "nanolayer-local-bin.sh"
    )
    assert PROFILE_HOOK_MARKER in (user_home / ".profile").read_text(encoding="utf-8")


def test_oci_feature_installer_auto_bootstraps_bash_on_linux(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("pydantic")
    pytest.importorskip("pydantic_settings")
    from nanolayer.installers.devcontainer_feature.models.devcontainer_feature import (
        Feature,
    )
    from nanolayer.installers.devcontainer_feature.oci_feature import OCIFeature
    from nanolayer.installers.devcontainer_feature.oci_feature_installer import (
        OCIFeatureInstaller,
    )
    from nanolayer.installers.pkg.pkg_installer import PkgInstaller

    feature_meta = Feature.model_validate({"id": "demo", "version": "1.0.0"})
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / OCIFeature.DEVCONTAINER_JSON_FILENAME).write_text("{}", encoding="utf-8")
    (stage / "install.sh").write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")

    bash_installed = {"ready": False}
    pkg_calls: list[list[str]] = []

    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(
        "nanolayer.installers.devcontainer_feature.oci_feature_installer.shutil.which",
        lambda name: ("/bin/bash" if bash_installed["ready"] else None)
        if name == "bash"
        else f"/usr/bin/{name}",
    )

    def _fake_pkg_install(packages: list[str], **_kwargs: Any) -> None:
        pkg_calls.append(packages)
        bash_installed["ready"] = True

    monkeypatch.setattr(
        PkgInstaller,
        "install",
        classmethod(lambda cls, packages, **kw: _fake_pkg_install(packages, **kw)),
    )
    monkeypatch.setattr(
        OCIFeatureInstaller,
        "_resolve_remote_user",
        classmethod(
            lambda cls, name=None: SimpleNamespace(pw_name="root", pw_dir="/root")
        ),
    )
    monkeypatch.setattr(OCIFeatureInstaller, "_PROFILE_DIR", tmp_path / "profile.d")
    monkeypatch.setattr(Invoker, "invoke", staticmethod(lambda cmd, envs=None: 0))

    OCIFeatureInstaller._install_staged_feature(
        str(stage), feature_meta, options={}, envs={}, remote_user=None, verbose=False
    )
    assert pkg_calls == [["bash"]]
