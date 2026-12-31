from typing import Any

import pytest

pytest.importorskip("typer")
pytest.importorskip("pydantic")

from typer.testing import CliRunner

from nanolayer.__main__ import app
from nanolayer.installers.apk.apk_installer import ApkInstaller
from nanolayer.installers.devcontainer_feature.oci_feature_installer import (
    OCIFeatureInstaller,
)
from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller
from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.installers.zypper.zypper_installer import ZypperInstaller

runner = CliRunner()


def test_cli_devcontainer_feature_accepts_remote_user_options_and_envs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _fake_install(**kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(OCIFeatureInstaller, "install", _fake_install)

    result = runner.invoke(
        app,
        [
            "install",
            "devcontainer-feature",
            "ghcr.io/devcontainers/features/common-utils:2",
            "--remote-user",
            "vscode",
            "--option",
            "installZsh=true",
            "--env",
            "MY_VAR=hello=world",
            "--verbose",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured == {
        "feature_ref": "ghcr.io/devcontainers/features/common-utils:2",
        "options": {"installZsh": "true"},
        "envs": {"MY_VAR": "hello=world"},
        "remote_user": "vscode",
        "verbose": True,
        "invoke_entrypoint": False,
    }


def test_cli_devcontainer_feature_rejects_malformed_option() -> None:
    result = runner.invoke(
        app,
        [
            "install",
            "devcontainer-feature",
            "ghcr.io/devcontainers/features/common-utils:2",
            "--option",
            "not-a-key-value-pair",
        ],
    )
    assert result.exit_code != 0
    assert "Must be formatted as 'key=value'" in result.output


def test_cli_gh_release_rejects_empty_binary_names() -> None:
    result = runner.invoke(app, ["install", "gh-release", "cli/cli", ""])
    assert result.exit_code != 0
    assert "binary names cannot be empty string" in result.output


def test_cli_gh_release_passes_prerelease_and_splits_binaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _fake_install(**kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(GHReleaseInstaller, "install", _fake_install)

    result = runner.invoke(
        app,
        [
            "install",
            "gh-release",
            "bufbuild/buf",
            "buf,protoc-gen-buf-lint",
            "--prerelease",
            "--force",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured["repo"] == "bufbuild/buf"
    assert captured["binary_names"] == ["buf", "protoc-gen-buf-lint"]
    assert captured["prerelease"] is True
    assert captured["force"] is True


def test_cli_version_and_release_version_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "nanolayer.__main__.resolve_own_package_version", lambda: "0.6.0"
    )
    monkeypatch.setattr(
        "nanolayer.__main__.resolve_own_release_version", lambda: "v0.6.0"
    )

    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert res_ver.output.strip() == "0.6.0"

    res_rel = runner.invoke(app, ["--release-version"])
    assert res_rel.exit_code == 0
    assert res_rel.output.strip() == "v0.6.0"


def test_cli_apk_dnf_and_pacman_forward_packages_and_cache_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    apk_calls: list[dict[str, Any]] = []
    dnf_calls: list[dict[str, Any]] = []
    pacman_calls: list[dict[str, Any]] = []
    zypper_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        ApkInstaller,
        "install",
        classmethod(lambda cls, **kwargs: apk_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        DnfInstaller,
        "install",
        classmethod(lambda cls, **kwargs: dnf_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        PacmanInstaller,
        "install",
        classmethod(lambda cls, **kwargs: pacman_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        ZypperInstaller,
        "install",
        classmethod(lambda cls, **kwargs: zypper_calls.append(kwargs)),
    )

    res_apk = runner.invoke(
        app, ["install", "apk", "jq,curl", "--no-preserve-apk-cache"]
    )
    assert res_apk.exit_code == 0, res_apk.output
    assert apk_calls == [{"packages": ["jq", "curl"], "preserve_apk_cache": False}]

    res_dnf = runner.invoke(app, ["install", "dnf", "jq,curl", "--no-clean-cache"])
    assert res_dnf.exit_code == 0, res_dnf.output
    assert dnf_calls == [{"packages": ["jq", "curl"], "clean_cache": False}]

    res_pacman_default = runner.invoke(app, ["install", "pacman", "jq,curl"])
    assert res_pacman_default.exit_code == 0, res_pacman_default.output
    res_pacman_flags = runner.invoke(
        app,
        ["install", "pacman", "--no-clean-cache", "--no-preserve-sync-db"],
    )
    assert res_pacman_flags.exit_code == 0, res_pacman_flags.output
    assert pacman_calls == [
        {
            "packages": ["jq", "curl"],
            "clean_cache": True,
            "preserve_sync_db": True,
        },
        {
            "packages": [],
            "clean_cache": False,
            "preserve_sync_db": False,
        },
    ]

    res_zypper = runner.invoke(
        app, ["install", "zypper", "jq,curl", "--no-clean-cache"]
    )
    assert res_zypper.exit_code == 0, res_zypper.output
    assert zypper_calls == [{"packages": ["jq", "curl"], "clean_cache": False}]
