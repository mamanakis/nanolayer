import shlex
from pathlib import Path

import pytest

import nanolayer.installers.pacman.pacman_installer as pacman_mod
from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


def test_pacman_installer_install_and_cleanup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "_get_release_id_str",
        classmethod(lambda cls, id_like=False: "arch"),
    )
    monkeypatch.setattr(pacman_mod.shutil, "which", lambda cmd: "/usr/bin/pacman")

    sync_dir = tmp_path / "sync"
    sync_dir.mkdir()
    cache_dir = tmp_path / "pkg"
    cache_dir.mkdir()
    monkeypatch.setattr(pacman_mod, "PACMAN_SYNC_DIR", str(sync_dir))
    monkeypatch.setattr(pacman_mod, "PACMAN_CACHE_DIR", str(cache_dir))

    invoked: list[str] = []
    monkeypatch.setattr(
        Invoker,
        "invoke",
        staticmethod(lambda command, **kwargs: invoked.append(command) or 0),
    )

    PacmanInstaller.install(["jq", "curl"])
    assert len(invoked) == 4
    quoted_sync = shlex.quote(str(sync_dir))
    quoted_cache = shlex.quote(str(cache_dir))
    assert invoked[0].startswith(f"cp -p -R {quoted_sync} ")
    assert invoked[1] == "pacman -Sy --noconfirm --needed jq curl"
    assert invoked[2] == f"rm -rf -- {quoted_cache}/*"
    assert invoked[3].startswith(f"rm -rf -- {quoted_sync} && mv -- ")


def test_pacman_installer_rejects_empty_packages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "_get_release_id_str",
        classmethod(lambda cls, id_like=False: "arch"),
    )
    monkeypatch.setattr(pacman_mod.shutil, "which", lambda cmd: "/usr/bin/pacman")

    with pytest.raises(ValueError, match="packages cannot be empty"):
        PacmanInstaller.install(["", "  "])
