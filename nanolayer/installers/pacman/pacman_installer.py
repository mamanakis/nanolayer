import shlex
import shutil
import tempfile
from pathlib import Path

from nanolayer.installers.pkg_common import (
    parse_package_specs,
    resolve_package_specs,
    select_missing_ephemeral,
)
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
        return LinuxInformationDesk.is_release_or_path_fallback(
            cls.SUPPORTED_RELEASE_IDS, ("pacman",)
        )

    @staticmethod
    def _is_package_installed(package: str) -> bool:
        return (
            Invoker.invoke(
                f"pacman -Qi {shlex.quote(package)}", raise_on_failure=False
            )
            == 0
        )

    @staticmethod
    def _is_candidate_available(candidate: str) -> bool:
        quoted = shlex.quote(candidate)
        return (
            Invoker.invoke(
                f"pacman -Qi {quoted} || pacman -Sp {quoted}",
                raise_on_failure=False,
            )
            == 0
        )

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        preserve_sync_db: bool = True,
        ephemeral: list[str] | None = None,
    ) -> None:
        assert cls.is_arch_like(), (
            "pacman should be used on Arch-like linux distributions "
            "(Arch Linux, Manjaro, etc.)"
        )

        package_specs = parse_package_specs(packages, allow_empty=bool(ephemeral))
        ephemeral_specs = (
            parse_package_specs(ephemeral, allow_empty=True) if ephemeral else []
        )
        if not package_specs and not ephemeral_specs:
            raise ValueError("packages cannot be empty")

        if shutil.which("pacman") is None:
            raise FileNotFoundError("'pacman' was not found in PATH")

        needs_pre_sync = bool(ephemeral_specs) or any(
            len(spec) > 1 for spec in package_specs
        )
        with tempfile.TemporaryDirectory() as tempdir:
            sync_existed = Path(PACMAN_SYNC_DIR).exists()
            sync_backup: Path | None = None
            if preserve_sync_db and sync_existed:
                Invoker.invoke(
                    command=f"cp -p -R {shlex.quote(PACMAN_SYNC_DIR)} {shlex.quote(tempdir)}"
                )
                sync_backup = Path(tempdir) / Path(PACMAN_SYNC_DIR).name

            added_ephemeral: list[str] = []
            install_error: BaseException | None = None
            try:
                if needs_pre_sync:
                    Invoker.invoke_with_transient_retry("pacman -Sy --noconfirm")

                resolved_packages = resolve_package_specs(
                    package_specs, cls._is_candidate_available
                )
                if ephemeral_specs:
                    resolved_ephemeral = resolve_package_specs(
                        ephemeral_specs, cls._is_candidate_available
                    )
                    missing_ephemeral = select_missing_ephemeral(
                        resolved_ephemeral,
                        resolved_packages,
                        cls._is_package_installed,
                    )
                    if missing_ephemeral:
                        Invoker.invoke_with_transient_retry(
                            f"pacman -S --noconfirm --needed {shlex.join(missing_ephemeral)}"
                        )
                        added_ephemeral = missing_ephemeral

                if resolved_packages:
                    package_args = shlex.join(resolved_packages)
                    sync_flag = "-S" if needs_pre_sync else "-Sy"
                    Invoker.invoke_with_transient_retry(
                        f"pacman {sync_flag} --noconfirm --needed {package_args}"
                    )
            except BaseException as exc:
                install_error = exc
                raise
            finally:
                cleanup_commands: list[str] = []
                if added_ephemeral:
                    cleanup_commands.append(
                        f"pacman -Rns --noconfirm {shlex.join(added_ephemeral)}"
                    )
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
