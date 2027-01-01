import os
import shlex
import shutil

from nanolayer.installers.pkg_common import (
    parse_package_specs,
    resolve_package_specs,
    select_missing_ephemeral,
)
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

DEFAULT_DNF_RETRIES = 3


class DnfInstaller:
    SUPPORTED_RELEASE_IDS = frozenset(
        {
            LinuxInformationDesk.LinuxReleaseID.amzn,
            LinuxInformationDesk.LinuxReleaseID.azurelinux,
            LinuxInformationDesk.LinuxReleaseID.fedora,
            LinuxInformationDesk.LinuxReleaseID.mariner,
            LinuxInformationDesk.LinuxReleaseID.photon,
            LinuxInformationDesk.LinuxReleaseID.rhel,
        }
    )
    SETOPT_PACKAGE_MANAGERS = ("dnf", "dnf5", "microdnf")

    @classmethod
    def is_rhel_or_fedora_like(cls) -> bool:
        return LinuxInformationDesk.is_release_or_path_fallback(
            cls.SUPPORTED_RELEASE_IDS,
            ("dnf", "dnf5", "microdnf", "tdnf", "yum"),
        )

    @staticmethod
    def _resolve_package_manager() -> str:
        for cmd in ("dnf", "dnf5", "microdnf", "tdnf", "yum"):
            if shutil.which(cmd) is not None:
                return cmd
        raise FileNotFoundError(
            "None of 'dnf', 'dnf5', 'microdnf', 'tdnf', or 'yum' was found in PATH"
        )

    @staticmethod
    def _resolve_network_retries() -> int:
        raw = os.environ.get("NANOLAYER_NETWORK_RETRIES", "").strip()
        if not raw:
            return DEFAULT_DNF_RETRIES
        try:
            return int(raw)
        except ValueError:
            return DEFAULT_DNF_RETRIES

    @staticmethod
    def _is_package_installed(package: str) -> bool:
        return (
            Invoker.invoke(f"rpm -q {shlex.quote(package)}", raise_on_failure=False)
            == 0
        )

    @classmethod
    def _is_candidate_available(
        cls, candidate: str, pkg_manager: str, retries_flag: str
    ) -> bool:
        quoted = shlex.quote(candidate)
        if pkg_manager == "microdnf":
            probe_cmd = (
                f'rpm -q {quoted} || test -n "$({pkg_manager}{retries_flag} repoquery {quoted})"'
            )
        else:
            probe_cmd = f"rpm -q {quoted} || {pkg_manager}{retries_flag} info {quoted}"
        return Invoker.invoke(probe_cmd, raise_on_failure=False) == 0

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        install_weak_deps: bool = False,
        ephemeral: list[str] | None = None,
    ) -> None:
        assert cls.is_rhel_or_fedora_like(), (
            "dnf should be used on RHEL/Fedora-like linux distributions "
            "(RHEL, CentOS, Rocky, Alma, Fedora, Amazon Linux, Azure Linux, Photon, etc.)"
        )

        package_specs = parse_package_specs(packages, allow_empty=bool(ephemeral))
        ephemeral_specs = (
            parse_package_specs(ephemeral, allow_empty=True) if ephemeral else []
        )
        if not package_specs and not ephemeral_specs:
            raise ValueError("packages cannot be empty")

        pkg_manager = cls._resolve_package_manager()
        weak_deps_flag = (
            " --setopt=install_weak_deps=0"
            if not install_weak_deps and pkg_manager in cls.SETOPT_PACKAGE_MANAGERS
            else ""
        )
        retries = cls._resolve_network_retries()
        retries_flag = (
            f" --setopt=retries={retries}"
            if retries > 0 and pkg_manager in cls.SETOPT_PACKAGE_MANAGERS
            else ""
        )

        def _probe(cand: str) -> bool:
            return cls._is_candidate_available(cand, pkg_manager, retries_flag)

        added_ephemeral: list[str] = []
        install_error: BaseException | None = None
        try:
            resolved_packages = resolve_package_specs(package_specs, _probe)
            if ephemeral_specs:
                resolved_ephemeral = resolve_package_specs(ephemeral_specs, _probe)
                missing_ephemeral = select_missing_ephemeral(
                    resolved_ephemeral,
                    resolved_packages,
                    cls._is_package_installed,
                )
                if missing_ephemeral:
                    Invoker.invoke_with_transient_retry(
                        f"{pkg_manager} install -y{weak_deps_flag}{retries_flag} "
                        f"{shlex.join(missing_ephemeral)}"
                    )
                    added_ephemeral = missing_ephemeral

            if resolved_packages:
                package_args = shlex.join(resolved_packages)
                Invoker.invoke_with_transient_retry(
                    f"{pkg_manager} install -y{weak_deps_flag}{retries_flag} {package_args}"
                )
        except BaseException as exc:
            install_error = exc
            raise
        finally:
            cleanup_commands: list[str] = []
            if added_ephemeral:
                cleanup_commands.append(
                    f"{pkg_manager} remove -y {shlex.join(added_ephemeral)}"
                )
            if clean_cache:
                cleanup_commands.append(f"{pkg_manager} clean all")

            cleanup_errors: list[Exception] = []
            for cmd in cleanup_commands:
                try:
                    Invoker.invoke(command=cmd)
                except Exception as cleanup_exc:
                    cleanup_errors.append(cleanup_exc)

            if install_error is not None:
                for failure in cleanup_errors:
                    install_error.add_note(f"DNF cleanup also failed: {failure}")
            elif len(cleanup_errors) == 1:
                raise cleanup_errors[0]
            elif cleanup_errors:
                raise ExceptionGroup("DNF cleanup failed", cleanup_errors)
