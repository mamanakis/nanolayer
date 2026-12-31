import shlex
import shutil
import tempfile
from pathlib import Path

from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

PACMAN_SYNC_DIR = "/var/lib/pacman/sync"
PACMAN_CACHE_DIR = "/var/cache/pacman/pkg"


class PacmanInstaller:
    SUPPORTED_RELEASE_IDS = frozenset(
        {
            LinuxInformationDesk.LinuxReleaseID.arch,
            LinuxInformationDesk.LinuxReleaseID.manjaro,
        }
    )

    @classmethod
    def is_arch_like(cls) -> bool:
        return (
            LinuxInformationDesk.get_release_id(id_like=True)
            in cls.SUPPORTED_RELEASE_IDS
        )

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        preserve_sync_db: bool = True,
    ) -> None:
        assert cls.is_arch_like(), (
            "pacman should be used on Arch-like linux distributions "
            "(Arch Linux, Manjaro, etc.)"
        )

        cleaned_packages = [package.strip() for package in packages if package.strip()]
        if not cleaned_packages:
            raise ValueError("packages cannot be empty")
        for package in cleaned_packages:
            if package.startswith("-"):
                raise ValueError(f"invalid package name: {package}")

        if shutil.which("pacman") is None:
            raise FileNotFoundError("'pacman' was not found in PATH")

        package_args = shlex.join(cleaned_packages)
        with tempfile.TemporaryDirectory() as tempdir:
            sync_existed = Path(PACMAN_SYNC_DIR).exists()
            sync_backup: Path | None = None
            if preserve_sync_db and sync_existed:
                Invoker.invoke(
                    command=f"cp -p -R {shlex.quote(PACMAN_SYNC_DIR)} {shlex.quote(tempdir)}"
                )
                sync_backup = Path(tempdir) / Path(PACMAN_SYNC_DIR).name

            install_error: BaseException | None = None
            try:
                Invoker.invoke_with_transient_retry(
                    f"pacman -Sy --noconfirm --needed {package_args}"
                )
            except BaseException as exc:
                install_error = exc
                raise
            finally:
                cleanup_commands: list[str] = []
                if clean_cache and Path(PACMAN_CACHE_DIR).exists():
                    cleanup_commands.append(
                        f"rm -rf -- {shlex.quote(PACMAN_CACHE_DIR)}/*"
                    )
                if preserve_sync_db:
                    if sync_backup is not None:
                        cleanup_commands.append(
                            f"rm -rf -- {shlex.quote(PACMAN_SYNC_DIR)} "
                            f"&& mv -- {shlex.quote(str(sync_backup))} {shlex.quote(PACMAN_SYNC_DIR)}"
                        )
                    elif not sync_existed and Path(PACMAN_SYNC_DIR).exists():
                        cleanup_commands.append(
                            f"rm -rf -- {shlex.quote(PACMAN_SYNC_DIR)}"
                        )

                cleanup_errors: list[Exception] = []
                for cmd in cleanup_commands:
                    try:
                        Invoker.invoke(command=cmd)
                    except Exception as cleanup_exc:
                        cleanup_errors.append(cleanup_exc)

                if install_error is not None:
                    for failure in cleanup_errors:
                        install_error.add_note(
                            f"Pacman cleanup also failed: {failure}"
                        )
                elif len(cleanup_errors) == 1:
                    raise cleanup_errors[0]
                elif cleanup_errors:
                    raise ExceptionGroup("Pacman cleanup failed", cleanup_errors)
