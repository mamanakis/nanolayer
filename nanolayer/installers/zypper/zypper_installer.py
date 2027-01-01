import shlex
import shutil

from nanolayer.installers.pkg_common import (
    parse_package_specs,
    resolve_package_specs,
    select_missing_ephemeral,
)
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


class ZypperInstaller:
    SUPPORTED_RELEASE_IDS = frozenset(
        {
            LinuxInformationDesk.LinuxReleaseID.opensuse,
            LinuxInformationDesk.LinuxReleaseID.sles,
        }
    )

    @classmethod
    def is_suse_like(cls) -> bool:
        return LinuxInformationDesk.is_release_or_path_fallback(
            cls.SUPPORTED_RELEASE_IDS, ("zypper",)
        )

    @staticmethod
    def _is_package_installed(package: str) -> bool:
        return (
            Invoker.invoke(f"rpm -q {shlex.quote(package)}", raise_on_failure=False)
            == 0
        )

    @staticmethod
    def _is_candidate_available(candidate: str) -> bool:
        quoted = shlex.quote(candidate)
        return (
            Invoker.invoke(
                f"rpm -q {quoted} || zypper --non-interactive install --dry-run {quoted}",
                raise_on_failure=False,
            )
            == 0
        )

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        no_recommends: bool = True,
        ephemeral: list[str] | None = None,
    ) -> None:
        assert cls.is_suse_like(), (
            "zypper should be used on SUSE/openSUSE-like linux distributions "
            "(openSUSE, SLES, SUSE BCI, etc.)"
        )

        package_specs = parse_package_specs(packages, allow_empty=bool(ephemeral))
        ephemeral_specs = (
            parse_package_specs(ephemeral, allow_empty=True) if ephemeral else []
        )
        if not package_specs and not ephemeral_specs:
            raise ValueError("packages cannot be empty")

        if shutil.which("zypper") is None:
            raise FileNotFoundError("'zypper' was not found in PATH")

        recommends_flag = " --no-recommends" if no_recommends else ""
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
                        f"zypper --non-interactive install{recommends_flag} "
                        f"{shlex.join(missing_ephemeral)}"
                    )
                    added_ephemeral = missing_ephemeral

            if resolved_packages:
                package_args = shlex.join(resolved_packages)
                Invoker.invoke_with_transient_retry(
                    f"zypper --non-interactive install{recommends_flag} {package_args}"
                )
        except BaseException as exc:
            install_error = exc
            raise
        finally:
            cleanup_commands: list[str] = []
            if added_ephemeral:
                cleanup_commands.append(
                    f"zypper --non-interactive remove --clean-deps {shlex.join(added_ephemeral)}"
                )
            if clean_cache:
                cleanup_commands.append("zypper --non-interactive clean --all")

            cleanup_errors: list[Exception] = []
            for cmd in cleanup_commands:
                try:
                    Invoker.invoke(command=cmd)
                except Exception as cleanup_exc:
                    cleanup_errors.append(cleanup_exc)

            if install_error is not None:
                for failure in cleanup_errors:
                    install_error.add_note(f"Zypper cleanup also failed: {failure}")
            elif len(cleanup_errors) == 1:
                raise cleanup_errors[0]
            elif cleanup_errors:
                raise ExceptionGroup("Zypper cleanup failed", cleanup_errors)
