import pytest

import nanolayer.installers.zypper.zypper_installer as zypper_mod
from nanolayer.installers.zypper.zypper_installer import ZypperInstaller
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


def test_zypper_installer_installs_and_cleans_on_opensuse_and_sles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.opensuse
        ),
    )
    monkeypatch.setattr(zypper_mod.shutil, "which", lambda cmd: "/usr/bin/zypper")

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    ZypperInstaller.install(["jq", "curl"])
    assert invoked == [
        "zypper --non-interactive install --no-recommends jq curl",
        "zypper --non-interactive clean --all",
    ]

    invoked.clear()
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.sles
        ),
    )
    ZypperInstaller.install(["jq"], clean_cache=False, no_recommends=False)
    assert invoked == ["zypper --non-interactive install jq"]


def test_zypper_installer_preserves_install_error_when_cleanup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.sles
        ),
    )
    monkeypatch.setattr(zypper_mod.shutil, "which", lambda cmd: "/usr/bin/zypper")

    def _failing_invoke(command: str, **kwargs: object) -> int:
        if "install" in command:
            raise RuntimeError("zypper install failed")
        raise RuntimeError("zypper clean failed")

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_failing_invoke))

    with pytest.raises(RuntimeError, match="zypper install failed") as exc_info:
        ZypperInstaller.install(["jq"])
    assert any(
        "Zypper cleanup also failed" in note for note in exc_info.value.__notes__
    )


def test_zypper_installer_validation_and_environment_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.debian
        ),
    )
    with pytest.raises(AssertionError, match="SUSE/openSUSE-like"):
        ZypperInstaller.install(["jq"])

    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.opensuse
        ),
    )
    monkeypatch.setattr(zypper_mod.shutil, "which", lambda cmd: None)

    with pytest.raises(ValueError, match="packages cannot be empty"):
        ZypperInstaller.install(["", "  "])

    with pytest.raises(ValueError, match="invalid package name"):
        ZypperInstaller.install(["--no-gpg-checks"])

    with pytest.raises(FileNotFoundError, match="zypper"):
        ZypperInstaller.install(["jq"])
