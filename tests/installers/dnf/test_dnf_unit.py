import pytest

import nanolayer.installers.dnf.dnf_installer as dnf_mod
from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


def test_dnf_installer_falls_back_to_microdnf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.rhel
        ),
    )
    monkeypatch.setattr(
        dnf_mod.shutil,
        "which",
        lambda cmd: "/usr/bin/microdnf" if cmd == "microdnf" else None,
    )

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    monkeypatch.delenv("NANOLAYER_NETWORK_RETRIES", raising=False)
    DnfInstaller.install(["jq", "curl"])
    assert invoked == [
        "microdnf install -y --setopt=install_weak_deps=0 --setopt=retries=3 jq curl",
        "microdnf clean all",
    ]


def test_dnf_installer_raises_when_neither_dnf_nor_microdnf_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.fedora
        ),
    )
    monkeypatch.setattr(dnf_mod.shutil, "which", lambda cmd: None)

    with pytest.raises(FileNotFoundError, match="microdnf"):
        DnfInstaller.install(["jq"])


def test_dnf_installer_preserves_install_error_when_cleanup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.rhel
        ),
    )
    monkeypatch.setattr(dnf_mod.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")

    def _failing_invoke(command: str, **kwargs: object) -> int:
        if "install" in command:
            raise RuntimeError("install failed")
        raise RuntimeError("cleanup failed")

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_failing_invoke))

    with pytest.raises(RuntimeError, match="install failed") as exc_info:
        DnfInstaller.install(["jq"])
    assert any("DNF cleanup also failed" in note for note in exc_info.value.__notes__)


def test_dnf_installer_skips_clean_when_clean_cache_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.fedora
        ),
    )
    monkeypatch.setattr(dnf_mod.shutil, "which", lambda cmd: "/usr/bin/dnf")

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    monkeypatch.setenv("NANOLAYER_NETWORK_RETRIES", "5")
    DnfInstaller.install(["jq"], clean_cache=False)
    assert invoked == [
        "dnf install -y --setopt=install_weak_deps=0 --setopt=retries=5 jq"
    ]


def test_dnf_installer_supports_tdnf_and_yum_without_weak_deps_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.azurelinux
        ),
    )
    monkeypatch.setattr(
        dnf_mod.shutil,
        "which",
        lambda cmd: "/usr/bin/tdnf" if cmd == "tdnf" else None,
    )

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    DnfInstaller.install(["jq"])
    assert invoked == ["tdnf install -y jq", "tdnf clean all"]

    invoked.clear()
    monkeypatch.delenv("NANOLAYER_NETWORK_RETRIES", raising=False)
    monkeypatch.setattr(
        dnf_mod.shutil,
        "which",
        lambda cmd: "/usr/bin/dnf5" if cmd == "dnf5" else None,
    )
    DnfInstaller.install(["jq"])
    assert invoked == [
        "dnf5 install -y --setopt=install_weak_deps=0 --setopt=retries=3 jq",
        "dnf5 clean all",
    ]

    invoked.clear()
    monkeypatch.setenv("NANOLAYER_NETWORK_RETRIES", "0")
    DnfInstaller.install(["jq"])
    assert invoked == [
        "dnf5 install -y --setopt=install_weak_deps=0 jq",
        "dnf5 clean all",
    ]


def test_dnf_installer_rejects_flag_like_package_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.fedora
        ),
    )

    with pytest.raises(ValueError, match="invalid package name"):
        DnfInstaller.install(["--setopt=tsflags=test"])
