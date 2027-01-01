import shlex
import tempfile
from pathlib import Path

from nanolayer.installers.pkg_common import (
    parse_package_specs,
    resolve_package_specs,
    select_missing_ephemeral,
)
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

APK_CACHE_DIR = "/var/cache/apk"


class ApkInstaller:
    SUPPORTED_RELEASE_IDS = frozenset(
        {
            LinuxInformationDesk.LinuxReleaseID.alpine,
            LinuxInformationDesk.LinuxReleaseID.wolfi,
        }
    )

    @staticmethod
    def _clean_packages(packages: list[str]) -> list[str]:
        specs = parse_package_specs(packages)
        return ["|".join(spec) for spec in specs]

    @staticmethod
    def _is_candidate_available(candidate: str) -> bool:
        quoted = shlex.quote(candidate)
        return (
            Invoker.invoke(
                f"apk add --no-cache --simulate {quoted}",
                raise_on_failure=False,
            )
            == 0
        )

    @staticmethod
    def _is_package_installed(package: str) -> bool:
        return (
            Invoker.invoke(
                f"apk info -e {shlex.quote(package)}",
                raise_on_failure=False,
            )
            == 0
        )

    @classmethod
    def is_alpine(cls) -> bool:
        return (
            LinuxInformationDesk.get_release_id()
            == LinuxInformationDesk.LinuxReleaseID.alpine
        )

    @classmethod
    def is_apk_based(cls) -> bool:
        return LinuxInformationDesk.is_release_or_path_fallback(
            cls.SUPPORTED_RELEASE_IDS, ("apk",)
        )

    @classmethod
    def delete(cls, packages: list[str]) -> None:
        assert (
            cls.is_apk_based()
        ), "apk should be used on alpine or wolfi linux distributions"
        specs = parse_package_specs(packages)
        if any(len(spec) > 1 for spec in specs):
            raise ValueError("apk delete does not accept '|' fallback candidates")
        cleaned_packages = [spec[0] for spec in specs]
        Invoker.invoke(command=f"apk del {shlex.join(cleaned_packages)}")

    @classmethod
    def install(
        cls,
        packages: list[str],
        preserve_apk_cache: bool = True,
        ephemeral: list[str] | None = None,
    ) -> None:
        assert (
            cls.is_apk_based()
        ), "apk should be used on alpine or wolfi linux distributions"

        package_specs = parse_package_specs(packages, allow_empty=bool(ephemeral))
        ephemeral_specs = (
            parse_package_specs(ephemeral, allow_empty=True) if ephemeral else []
        )
        if not package_specs and not ephemeral_specs:
            raise ValueError("packages cannot be empty")

        with tempfile.TemporaryDirectory() as tempdir:
            cache_existed = Path(APK_CACHE_DIR).exists()
            backup: Path | None = None
            if preserve_apk_cache and cache_existed:
                Invoker.invoke(
                    command=f"cp -p -R {shlex.quote(APK_CACHE_DIR)} {shlex.quote(tempdir)}"
                )
                backup = Path(tempdir) / Path(APK_CACHE_DIR).name

            added_ephemeral: list[str] = []
            install_error: BaseException | None = None
            try:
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
                            f"apk add --no-cache {shlex.join(missing_ephemeral)}"
                        )
                        added_ephemeral = missing_ephemeral

                if resolved_packages:
                    package_args = shlex.join(resolved_packages)
                    Invoker.invoke_with_transient_retry(
                        f"apk add --no-cache {package_args}"
                    )
            except BaseException as exc:
                install_error = exc
                raise
            finally:
                cleanup_commands: list[str] = []
                if added_ephemeral:
                    cleanup_commands.append(
                        f"apk del {shlex.join(added_ephemeral)}"
                    )
                if preserve_apk_cache:
                    if backup is not None:
                        # Note: not using dir/* syntax as that doesnt work on 'sh' shell (alpine)
                        cleanup_commands.append(
                            f"rm -rf -- {shlex.quote(APK_CACHE_DIR)} "
                            f"&& mv -- {shlex.quote(str(backup))} {shlex.quote(APK_CACHE_DIR)}"
                        )
                    elif not cache_existed and Path(APK_CACHE_DIR).exists():
                        cleanup_commands.append(
                            f"rm -rf -- {shlex.quote(APK_CACHE_DIR)}"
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
                            f"APK cache restore also failed: {failure}"
                        )
                elif len(cleanup_errors) == 1:
                    raise cleanup_errors[0]
                elif cleanup_errors:
                    raise ExceptionGroup("APK cleanup failed", cleanup_errors)
