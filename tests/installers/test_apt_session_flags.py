import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from apt_test_state import FakeAptState

from nanolayer.installers import apt_common
from nanolayer.installers.apt.apt_installer import AptInstaller
from nanolayer.installers.apt_get.apt_get_installer import AptGetInstaller
from nanolayer.installers.aptitude.aptitude_installer import AptitudeInstaller
from nanolayer.utils import invoker as invoker_mod
from nanolayer.utils.invoker import Invoker


@pytest.mark.parametrize(
    ("subcommand", "installer_cls"),
    [
        ("apt", AptInstaller),
        ("apt-get", AptGetInstaller),
        ("aptitude", AptitudeInstaller),
    ],
)
def test_cli_apt_family_accepts_legacy_cleanup_flags(
    monkeypatch: pytest.MonkeyPatch,
    subcommand: str,
    installer_cls: Any,
) -> None:
    pytest.importorskip("typer")
    pytest.importorskip("pydantic")
    from typer.testing import CliRunner

    from nanolayer.__main__ import app

    runner = CliRunner()
    calls: list[dict[str, Any]] = []

    def _fake_install(cls: Any, **kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(installer_cls, "install", classmethod(_fake_install))

    res_explicit_true = runner.invoke(
        app,
        [
            "install",
            subcommand,
            "neovim",
            "--ppas",
            "ppa:neovim-ppa/stable",
            "--clean-ppas",
            "--clean-cache",
            "--preserve-apt-list",
        ],
    )
    assert res_explicit_true.exit_code == 0, res_explicit_true.output
    assert calls[-1] == {
        "packages": ["neovim"],
        "ppas": ["ppa:neovim-ppa/stable"],
        "force_ppas_on_non_ubuntu": False,
        "clean_ppas": True,
        "clean_cache": True,
        "preserve_apt_list": True,
    }

    res_explicit_false = runner.invoke(
        app,
        [
            "install",
            subcommand,
            "neovim,jq",
            "--ppas",
            "ppa:neovim-ppa/stable",
            "--no-clean-ppas",
            "--no-clean-cache",
            "--no-preserve-apt-list",
        ],
    )
    assert res_explicit_false.exit_code == 0, res_explicit_false.output
    assert calls[-1] == {
        "packages": ["neovim", "jq"],
        "ppas": ["ppa:neovim-ppa/stable"],
        "force_ppas_on_non_ubuntu": False,
        "clean_ppas": False,
        "clean_cache": False,
        "preserve_apt_list": False,
    }


def test_apt_installers_honor_clean_ppas_clean_cache_and_preserve_apt_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(AptInstaller, "is_debian_like", classmethod(lambda cls: True))
    monkeypatch.setattr(AptGetInstaller, "is_ubuntu", classmethod(lambda cls: True))
    monkeypatch.setattr(
        AptitudeInstaller, "is_debian_like", classmethod(lambda cls: True)
    )

    commands: list[str] = []
    state = FakeAptState()
    monkeypatch.setattr(apt_common, "_apt_output", state.output)

    def _fake_invoke(command: str, raise_on_failure: bool = True, **kwargs: Any) -> int:
        commands.append(command)
        state.observe_success(command)
        return 0

    orig_exists = Path.exists
    monkeypatch.setattr(
        Path,
        "exists",
        lambda p: (
            True
            if str(p).replace("\\", "/") == "/var/lib/apt/lists"
            else orig_exists(p)
        ),
    )
    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    AptInstaller.install(
        packages=["neovim"],
        ppas=["ppa:neovim-ppa/stable"],
        clean_ppas=False,
        clean_cache=False,
        preserve_apt_list=False,
    )
    assert not any(cmd.startswith("cp -p -R /var/lib/apt/lists") for cmd in commands)
    assert "add-apt-repository -y --no-update ppa:neovim-ppa/stable" in commands
    assert not any("--remove" in cmd for cmd in commands)
    assert "apt clean" not in commands
    assert "apt-get -y -o APT::Get::AutomaticRemove=false purge software-properties-common" in commands
    assert not any(cmd.startswith("rm -rf -- /var/lib/apt/lists") for cmd in commands)

    commands.clear()
    AptInstaller.install(
        packages=["neovim"],
        ppas=["ppa:neovim-ppa/stable"],
    )
    assert any(cmd.startswith("cp -p -R /var/lib/apt/lists") for cmd in commands)
    assert "add-apt-repository -y --no-update --remove ppa:neovim-ppa/stable" in commands
    assert "apt clean" in commands
    assert "apt-get -y -o APT::Get::AutomaticRemove=false purge software-properties-common" in commands
    assert any(cmd.startswith("rm -rf -- /var/lib/apt/lists") for cmd in commands)

    commands.clear()
    AptitudeInstaller.install(
        packages=["jq"],
        clean_cache=False,
        preserve_apt_list=False,
    )
    assert "aptitude clean" not in commands
    assert "apt-get -y -o APT::Get::AutomaticRemove=false purge aptitude" in commands


def test_invoker_streams_and_surfaces_stderr_lines_in_exception(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(Invoker, "check_root_privileges", staticmethod(lambda: None))
    real_popen = subprocess.Popen

    def _python_popen(command: str, **kwargs: Any) -> subprocess.Popen[bytes]:
        return real_popen(
            [sys.executable, "-c", command],
            stderr=kwargs["stderr"],
            env=kwargs["env"],
        )

    monkeypatch.setattr(invoker_mod.subprocess, "Popen", _python_popen)

    script = (
        "import sys\n"
        "for i in range(30):\n"
        "    sys.stderr.write(f'W: preliminary line {i}\\n')\n"
        "sys.stderr.write(\n"
        "    \"E: The repository 'https://ppa.launchpadcontent.net/neovim-ppa/stable/ubuntu noble Release' \"\n"
        "    \"does not have a Release file.\\n\"\n"
        ")\n"
        "sys.exit(100)\n"
    )

    with pytest.raises(Invoker.InvokerException) as exc_info:
        Invoker.invoke(script)

    captured_err = capsys.readouterr().err
    assert "W: preliminary line 0" in captured_err
    assert "does not have a Release file." in captured_err

    stderr_lines = exc_info.value.stderr.splitlines()
    assert len(stderr_lines) == invoker_mod.MAX_CAPTURED_STDERR_LINES
    assert "does not have a Release file." in stderr_lines[-1]
    assert "Return Code: 100" in str(exc_info.value)
    assert "does not have a Release file." in str(exc_info.value)


def test_apt_get_ppa_update_failure_preserves_stderr_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(AptGetInstaller, "is_debian_like", classmethod(lambda cls: True))
    monkeypatch.setattr(AptGetInstaller, "is_ubuntu", classmethod(lambda cls: True))

    commands: list[str] = []
    state = FakeAptState()
    monkeypatch.setattr(apt_common, "_apt_output", state.output)
    update_calls = 0
    ppa_release_err = (
        "E: The repository 'https://ppa.launchpadcontent.net/neovim-ppa/stable/ubuntu "
        "noble Release' does not have a Release file."
    )

    def _fake_invoke(command: str, raise_on_failure: bool = True, **kwargs: Any) -> int:
        nonlocal update_calls
        commands.append(command)
        state.observe_success(command)
        if command == "apt-get update -y":
            update_calls += 1
            if update_calls == 2:
                raise Invoker.InvokerException(
                    command=command,
                    error=f"Return Code: 100\nstderr:\n{ppa_release_err}",
                    stderr=ppa_release_err,
                )
        return 0

    orig_exists = Path.exists
    monkeypatch.setattr(
        Path,
        "exists",
        lambda p: (
            True
            if str(p).replace("\\", "/") == "/var/lib/apt/lists"
            else orig_exists(p)
        ),
    )
    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    with pytest.raises(Invoker.InvokerException, match="does not have a Release file"):
        AptGetInstaller.install(
            packages=["neovim"],
            ppas=["ppa:neovim-ppa/stable"],
        )

    assert "add-apt-repository -y --no-update --remove ppa:neovim-ppa/stable" in commands
    assert "apt-get clean" in commands
    assert "apt-get -y -o APT::Get::AutomaticRemove=false purge software-properties-common" in commands
    assert any(cmd.startswith("rm -rf -- /var/lib/apt/lists") for cmd in commands)


def test_apt_installers_reject_empty_and_flag_like_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(AptInstaller, "is_debian_like", classmethod(lambda cls: True))
    monkeypatch.setattr(
        AptGetInstaller, "is_debian_like", classmethod(lambda cls: True)
    )
    monkeypatch.setattr(AptGetInstaller, "is_ubuntu", classmethod(lambda cls: True))
    monkeypatch.setattr(
        AptitudeInstaller, "is_debian_like", classmethod(lambda cls: True)
    )

    for installer in (AptInstaller, AptGetInstaller, AptitudeInstaller):
        with pytest.raises(ValueError, match="packages cannot be empty"):
            installer.install(["", "  "])
        with pytest.raises(ValueError, match="invalid package name"):
            installer.install(["--option=Dpkg::Options::=--force-all"])

    monkeypatch.setattr(Invoker, "invoke", staticmethod(lambda cmd, **kw: 0))
    orig_exists = Path.exists
    monkeypatch.setattr(
        Path,
        "exists",
        lambda p: (
            False
            if str(p).replace("\\", "/") == "/var/lib/apt/lists"
            else orig_exists(p)
        ),
    )
    with pytest.raises(ValueError, match="invalid ppa"):
        AptGetInstaller.install(["jq"], ppas=["--remove"])


def test_apt_session_writes_and_cleans_ephemeral_retry_conf_and_retries_mirror_503(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    conf_dir = tmp_path / "apt.conf.d"
    conf_dir.mkdir()
    monkeypatch.setattr(apt_common, "APT_CONF_D_DIR", str(conf_dir))
    monkeypatch.setenv("NANOLAYER_NETWORK_RETRIES", "4")
    monkeypatch.setattr(invoker_mod.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        AptGetInstaller, "is_debian_like", classmethod(lambda cls: True)
    )

    orig_exists = Path.exists
    monkeypatch.setattr(
        Path,
        "exists",
        lambda p: (
            False
            if str(p).replace("\\", "/") == "/var/lib/apt/lists"
            else orig_exists(p)
        ),
    )

    observed_retry_conf: list[str] = []
    attempts = 0

    def _flaky_invoke(command: str, raise_on_failure: bool = True) -> int:
        nonlocal attempts
        conf_file = conf_dir / apt_common.APT_RETRY_CONF_FILENAME
        if conf_file.is_file():
            observed_retry_conf.append(conf_file.read_text(encoding="utf-8"))
        if command == "apt-get update -y":
            attempts += 1
            if attempts == 1:
                raise Invoker.InvokerException(
                    command=command,
                    error="Return Code: 100",
                    stderr="E: Failed to fetch http://deb.debian.org/... 503 Service Unavailable",
                )
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_flaky_invoke))

    AptGetInstaller.install(["jq"])
    assert attempts == 2
    assert observed_retry_conf and observed_retry_conf[0] == 'Acquire::Retries "4";\n'
    assert not (conf_dir / apt_common.APT_RETRY_CONF_FILENAME).exists()
