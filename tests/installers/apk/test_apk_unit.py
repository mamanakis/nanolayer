import shlex
from pathlib import Path

import pytest

import nanolayer.installers.apk.apk_installer as apk_mod
from nanolayer.installers.apk.apk_installer import ApkInstaller
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


def test_apk_installer_delete_invokes_apk_del_on_alpine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoked: list[str] = []
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    ApkInstaller.delete(["jq", "curl"])
    assert invoked == ["apk del jq curl"]


def test_apk_installer_delete_rejects_non_alpine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.debian
        ),
    )

    with pytest.raises(AssertionError, match="alpine"):
        ApkInstaller.delete(["jq"])


def test_apk_installer_install_skips_missing_cache_and_restores_when_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    missing_cache = tmp_path / "missing-apk-cache"
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(missing_cache))
    ApkInstaller.install(["jq", "curl"])
    assert invoked == ["apk add --no-cache jq curl"]

    invoked.clear()
    existing_cache = tmp_path / "apk"
    existing_cache.mkdir()
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(existing_cache))
    ApkInstaller.install(["jq"])
    assert len(invoked) == 3
    quoted_cache = shlex.quote(str(existing_cache))
    assert invoked[0].startswith(f"cp -p -R {quoted_cache} ")
    assert invoked[1] == "apk add --no-cache jq"
    assert invoked[2].startswith(f"rm -rf -- {quoted_cache} && mv -- ")


def test_apk_installer_install_rejects_empty_packages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )

    with pytest.raises(ValueError, match="packages cannot be empty"):
        ApkInstaller.install(["  ", ""])


def test_apk_installer_skips_backup_when_preserve_apk_cache_false(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )
    existing_cache = tmp_path / "apk"
    existing_cache.mkdir()
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(existing_cache))

    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    ApkInstaller.install(["jq"], preserve_apk_cache=False)
    assert invoked == ["apk add --no-cache jq"]


def test_apk_installer_preserves_install_error_when_restore_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )
    existing_cache = tmp_path / "apk"
    existing_cache.mkdir()
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(existing_cache))

    def _failing_invoke(command: str, **kwargs: object) -> int:
        if command.startswith("apk add"):
            raise RuntimeError("apk install failed")
        if command.startswith("rm -rf"):
            raise RuntimeError("restore failed")
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_failing_invoke))

    with pytest.raises(RuntimeError, match="apk install failed") as exc_info:
        ApkInstaller.install(["jq"])
    assert any(
        "APK cache restore also failed" in note for note in exc_info.value.__notes__
    )


def test_apk_installer_validates_and_quotes_delete_and_rejects_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )

    with pytest.raises(ValueError, match="packages cannot be empty"):
        ApkInstaller.delete(["", "  "])

    with pytest.raises(ValueError, match="invalid package name"):
        ApkInstaller.install(["--allow-untrusted"])

    with pytest.raises(ValueError, match="invalid package name"):
        ApkInstaller.delete(["--purge"])


def test_apk_installer_supports_wolfi_and_cleans_newly_created_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.wolfi
        ),
    )
    assert ApkInstaller.is_alpine() is False
    assert ApkInstaller.is_apk_based() is True

    cache_dir = tmp_path / "apk-cache"
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(cache_dir))
    invoked: list[str] = []

    def _fake_invoke(command: str, **kwargs: object) -> int:
        invoked.append(command)
        if command.startswith("apk add"):
            cache_dir.mkdir()
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    ApkInstaller.install(["jq"])
    assert invoked == [
        "apk add --no-cache jq",
        f"rm -rf -- {shlex.quote(str(cache_dir))}",
    ]


def test_apk_installer_retries_transient_mirror_error_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from nanolayer.utils import invoker as invoker_mod

    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(tmp_path / "no-cache"))
    monkeypatch.setattr(invoker_mod.time, "sleep", lambda _s: None)

    calls = 0

    def _transient_then_ok(command: str, **kwargs: object) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise Invoker.InvokerException(
                command=command,
                error="Return Code: 1",
                stderr="WARNING: fetching https://dl-cdn.alpinelinux.org/alpine/APKINDEX.tar.gz: temporary error (try again later)",
            )
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_transient_then_ok))
    ApkInstaller.install(["jq"])
    assert calls == 2
