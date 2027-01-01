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

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    PacmanInstaller.install(["jq", "curl"])
    assert len(invoked) == 4
    quoted_sync = shlex.quote(str(sync_dir))
    quoted_cache = shlex.quote(str(cache_dir))
    assert invoked[0].startswith(f"cp -p -R {quoted_sync} ")
    assert invoked[1] == "pacman -Sy --noconfirm --needed jq curl"
    assert invoked[2] == f"rm -rf -- {quoted_cache}/*"
    assert invoked[3].startswith(f"rm -rf -- {quoted_sync} && mv -- ")


def test_pacman_installer_removes_newly_created_sync_db_when_initially_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "_get_release_id_str",
        classmethod(lambda cls, id_like=False: "manjaro"),
    )
    monkeypatch.setattr(pacman_mod.shutil, "which", lambda cmd: "/usr/bin/pacman")

    sync_dir = tmp_path / "sync"
    cache_dir = tmp_path / "pkg"
    monkeypatch.setattr(pacman_mod, "PACMAN_SYNC_DIR", str(sync_dir))
    monkeypatch.setattr(pacman_mod, "PACMAN_CACHE_DIR", str(cache_dir))

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        if command.startswith("pacman -Sy"):
            sync_dir.mkdir()
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    PacmanInstaller.install(["jq"])
    quoted_sync = shlex.quote(str(sync_dir))
    assert invoked == [
        "pacman -Sy --noconfirm --needed jq",
        f"rm -rf -- {quoted_sync}",
    ]


def test_pacman_installer_honors_disabled_cleanup_flags(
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

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    PacmanInstaller.install(["jq"], clean_cache=False, preserve_sync_db=False)
    assert invoked == ["pacman -Sy --noconfirm --needed jq"]


def test_pacman_installer_attempts_sync_restore_even_if_cache_cleanup_fails(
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
    quoted_cache = shlex.quote(str(cache_dir))
    quoted_sync = shlex.quote(str(sync_dir))

    def _invoke_cache_fail(command: str, **kwargs: object) -> int:
        invoked.append(command)
        if command == f"rm -rf -- {quoted_cache}/*":
            raise RuntimeError("cache cleanup failed")
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_invoke_cache_fail))

    with pytest.raises(RuntimeError, match="cache cleanup failed"):
        PacmanInstaller.install(["jq"])
    assert invoked[-1].startswith(f"rm -rf -- {quoted_sync} && mv -- ")

    invoked.clear()

    def _invoke_install_and_cleanup_fail(command: str, **kwargs: object) -> int:
        invoked.append(command)
        if command.startswith("pacman -Sy"):
            raise RuntimeError("pacman install failed")
        if command.startswith("rm -rf"):
            raise RuntimeError(f"failed: {command}")
        return 0

    monkeypatch.setattr(
        Invoker, "invoke", staticmethod(_invoke_install_and_cleanup_fail)
    )

    with pytest.raises(RuntimeError, match="pacman install failed") as exc_info:
        PacmanInstaller.install(["jq"])
    assert len(exc_info.value.__notes__) == 2
    assert all(
        "Pacman cleanup also failed" in note for note in exc_info.value.__notes__
    )


def test_pacman_installer_validation_and_environment_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "_get_release_id_str",
        classmethod(lambda cls, id_like=False: "debian"),
    )
    with pytest.raises(AssertionError, match="Arch-like"):
        PacmanInstaller.install(["jq"])

    monkeypatch.setattr(
        LinuxInformationDesk,
        "_get_release_id_str",
        classmethod(lambda cls, id_like=False: "arch"),
    )
    monkeypatch.setattr(pacman_mod.shutil, "which", lambda cmd: None)

    with pytest.raises(ValueError, match="packages cannot be empty"):
        PacmanInstaller.install(["", "  "])

    with pytest.raises(ValueError, match="invalid package name"):
        PacmanInstaller.install(["--noconfirm"])

    with pytest.raises(FileNotFoundError, match="pacman"):
        PacmanInstaller.install(["jq"])
