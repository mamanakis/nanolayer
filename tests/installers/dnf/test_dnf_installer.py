from pathlib import Path
from unittest.mock import patch

import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


@pytest.mark.parametrize(
    "os_release_content,expected",
    [
        ('ID=fedora\nVERSION_ID=41\n', True),
        ('ID="rhel"\nID_LIKE="fedora"\n', True),
        ('ID="rhel"\n', True),
        ('ID="centos"\nID_LIKE="rhel fedora"\n', True),
        ('ID="rocky"\nID_LIKE="rhel centos fedora"\n', True),
        ('ID="almalinux"\nID_LIKE="rhel centos fedora"\n', True),
        ('ID="bluefin"\nID_LIKE="fedora"\n', True),
        ('ID="amzn"\nVERSION_ID="2023"\n', True),
        ('ID="azurelinux"\nID_LIKE="mariner"\n', True),
        ('ID="photon"\n', True),
        ('ID=ubuntu\nID_LIKE=debian\n', False),
        ('ID=debian\n', False),
        ('ID=alpine\n', False),
        ('ID=arch\n', False),
    ],
)
def test_is_rhel_or_fedora_like(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    os_release_content: str,
    expected: bool,
) -> None:
    os_release_file = tmp_path / "os-release"
    os_release_file.write_text(os_release_content, encoding="utf-8")
    monkeypatch.setattr(LinuxInformationDesk, "OS_RELEASE_PATH", str(os_release_file))

    assert DnfInstaller.is_rhel_or_fedora_like() is expected


def test_dnf_install_invokes_install_and_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NANOLAYER_NETWORK_RETRIES", raising=False)
    monkeypatch.setattr(DnfInstaller, "is_rhel_or_fedora_like", classmethod(lambda cls: True))
    monkeypatch.setattr(DnfInstaller, "_resolve_package_manager", staticmethod(lambda: "dnf"))
    invoked_commands: list[str] = []

    def fake_invoke(command: str, **kwargs: object) -> str:
        invoked_commands.append(command)
        return ""

    monkeypatch.setattr(Invoker, "invoke", staticmethod(fake_invoke))

    DnfInstaller.install(["jq", " curl "])

    assert invoked_commands == [
        "dnf install -y --setopt=install_weak_deps=0 --setopt=retries=3 jq curl",
        "dnf clean all",
    ]


def test_dnf_install_cleans_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NANOLAYER_NETWORK_RETRIES", raising=False)
    monkeypatch.setattr(DnfInstaller, "is_rhel_or_fedora_like", classmethod(lambda cls: True))
    monkeypatch.setattr(DnfInstaller, "_resolve_package_manager", staticmethod(lambda: "dnf"))
    invoked_commands: list[str] = []

    def fake_invoke(command: str, **kwargs: object) -> str:
        invoked_commands.append(command)
        if command.startswith("dnf install"):
            raise Invoker.InvokerException(command=command, error="boom")
        return ""

    monkeypatch.setattr(Invoker, "invoke", staticmethod(fake_invoke))

    with pytest.raises(Invoker.InvokerException):
        DnfInstaller.install(["nonexistent-pkg"])

    assert invoked_commands == [
        "dnf install -y --setopt=install_weak_deps=0 --setopt=retries=3 nonexistent-pkg",
        "dnf clean all",
    ]


def test_dnf_install_rejects_unsupported_distro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        DnfInstaller, "is_rhel_or_fedora_like", classmethod(lambda cls: False)
    )

    with pytest.raises(AssertionError, match="RHEL/Fedora-like"):
        DnfInstaller.install(["jq"])


def test_dnf_install_rejects_empty_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DnfInstaller, "is_rhel_or_fedora_like", classmethod(lambda cls: True))

    with pytest.raises(ValueError, match="packages cannot be empty"):
        DnfInstaller.install(["", "  "])


def test_cli_install_dnf_command() -> None:
    pytest.importorskip("typer")
    pytest.importorskip("pydantic_settings")
    from typer.testing import CliRunner

    from nanolayer.cli.install import app as install_app

    runner = CliRunner()
    with patch.object(DnfInstaller, "install") as mock_install:
        result = runner.invoke(install_app, ["dnf", "jq,curl"])

    assert result.exit_code == 0
    mock_install.assert_called_once_with(packages=["jq", "curl"], clean_cache=True)

    with patch.object(DnfInstaller, "install") as mock_install_no_clean:
        result_no_clean = runner.invoke(
            install_app, ["dnf", "jq,curl", "--no-clean-cache"]
        )

    assert result_no_clean.exit_code == 0
    mock_install_no_clean.assert_called_once_with(
        packages=["jq", "curl"], clean_cache=False
    )


@pytest.mark.integration
@pytest.mark.parametrize(
    "packages,extra_flags,test_command,image,expected_result,docker_platform",
    [
        pytest.param(
            '"nanolayer-missing-xyz|jq,which"',
            "--ephemeral patch",
            "jq --version && which jq && ! rpm -q patch >/dev/null 2>&1",
            "almalinux:9",
            0,
            "linux/amd64",
            id="almalinux-9-amd64",
        ),
        pytest.param(
            "jq",
            "--no-clean-cache",
            (
                "jq --version && "
                'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install pkg which --ephemeral patch && '
                "which jq && ! rpm -q patch >/dev/null 2>&1"
            ),
            "rockylinux:9",
            0,
            "linux/amd64",
            id="rockylinux-9-amd64",
        ),
    ],
)
def test_dnf_install_integration(
    packages: str,
    extra_flags: str,
    test_command: str,
    image: str,
    expected_result: int,
    docker_platform: str,
) -> None:
    pythonpath = get_container_pythonpath(image=image, docker_platform=docker_platform)
    full_test_command = (
        f"export NL_PYTHONPATH={pythonpath} && "
        f"! rpm -q patch >/dev/null 2>&1 && "
        f'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install dnf {packages} {extra_flags} && '
        f"{test_command}"
    )

    assert expected_result == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
