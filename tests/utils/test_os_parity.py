import lzma
from pathlib import Path

import pytest

from nanolayer.installers.apt.apt_installer import AptInstaller
from nanolayer.installers.gh_release.utils.compressed_file import (
    XZFile,
    get_compressed_file,
)
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


@pytest.mark.parametrize(
    ("os_release_content", "id_like", "expected"),
    [
        ('ID="wolfi"\n', False, LinuxInformationDesk.LinuxReleaseID.wolfi),
        ('ID="chainguard"\n', True, LinuxInformationDesk.LinuxReleaseID.wolfi),
        (
            'ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n',
            False,
            LinuxInformationDesk.LinuxReleaseID.opensuse,
        ),
        (
            'ID="sles"\nID_LIKE="suse"\n',
            True,
            LinuxInformationDesk.LinuxReleaseID.sles,
        ),
        (
            'ID="fedora"\nID_LIKE=""\n',
            True,
            LinuxInformationDesk.LinuxReleaseID.fedora,
        ),
        ('ID="almalinux"\n', True, LinuxInformationDesk.LinuxReleaseID.rhel),
        ('ID="rocky"\n', True, LinuxInformationDesk.LinuxReleaseID.rhel),
        ('ID="ol"\n', True, LinuxInformationDesk.LinuxReleaseID.rhel),
        ('ID="nobara"\n', True, LinuxInformationDesk.LinuxReleaseID.fedora),
        ('ID="kali"\n', True, LinuxInformationDesk.LinuxReleaseID.debian),
        ('ID="cachyos"\n', True, LinuxInformationDesk.LinuxReleaseID.arch),
        ('ID="sle-micro"\n', True, LinuxInformationDesk.LinuxReleaseID.sles),
        ('ID="loongarch"\n', False, None),
    ],
)
def test_linux_information_desk_token_matching_and_empty_id_like(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    os_release_content: str,
    id_like: bool,
    expected: LinuxInformationDesk.LinuxReleaseID | None,
) -> None:
    os_release_file = tmp_path / "os-release"
    os_release_file.write_text(os_release_content, encoding="utf-8")
    monkeypatch.setattr(LinuxInformationDesk, "OS_RELEASE_PATH", str(os_release_file))

    assert LinuxInformationDesk.get_release_id(id_like=id_like) is expected


def test_apt_is_debian_like_accepts_mint_and_raspbian(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    os_release_file = tmp_path / "os-release"
    monkeypatch.setattr(LinuxInformationDesk, "OS_RELEASE_PATH", str(os_release_file))

    os_release_file.write_text('ID=linuxmint\nID_LIKE="ubuntu debian"\n', encoding="utf-8")
    assert AptInstaller.is_debian_like() is True

    os_release_file.write_text("ID=raspbian\n", encoding="utf-8")
    assert AptInstaller.is_debian_like() is True


def test_get_compressed_file_recognizes_xz(tmp_path: Path) -> None:
    xz_path = tmp_path / "tool.xz"
    payload = b"#!/bin/sh\necho ok\n"
    xz_path.write_bytes(lzma.compress(payload))

    detected = get_compressed_file(xz_path)
    assert isinstance(detected, XZFile)
    with detected:
        assert detected.accessor.read() == payload


def test_linux_information_desk_falls_back_to_usr_lib_os_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_etc = tmp_path / "missing-etc-os-release"
    usr_lib_os_release = tmp_path / "usr-lib-os-release"
    usr_lib_os_release.write_text('ID="debian"\n', encoding="utf-8")

    monkeypatch.setattr(LinuxInformationDesk, "OS_RELEASE_PATH", str(missing_etc))
    monkeypatch.setattr(
        LinuxInformationDesk, "FALLBACK_OS_RELEASE_PATH", str(usr_lib_os_release)
    )

    assert (
        LinuxInformationDesk.get_release_id()
        == LinuxInformationDesk.LinuxReleaseID.debian
    )
