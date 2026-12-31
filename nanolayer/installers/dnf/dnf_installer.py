import shlex
import shutil

from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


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

    @classmethod
    def is_rhel_or_fedora_like(cls) -> bool:
        return (
            LinuxInformationDesk.get_release_id(id_like=True)
            in cls.SUPPORTED_RELEASE_IDS
        )

    @staticmethod
    def _resolve_package_manager() -> str:
        for cmd in ("dnf", "dnf5", "microdnf", "tdnf", "yum"):
            if shutil.which(cmd) is not None:
                return cmd
        raise FileNotFoundError(
            "None of 'dnf', 'dnf5', 'microdnf', 'tdnf', or 'yum' was found in PATH"
        )

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        install_weak_deps: bool = False,
    ) -> None:
        assert cls.is_rhel_or_fedora_like(), (
            "dnf should be used on RHEL/Fedora-like linux distributions "
            "(RHEL, CentOS, Rocky, Alma, Fedora, Amazon Linux, Azure Linux, Photon, etc.)"
        )

        cleaned_packages = [package.strip() for package in packages if package.strip()]
        if not cleaned_packages:
            raise ValueError("packages cannot be empty")
        for package in cleaned_packages:
            if package.startswith("-"):
                raise ValueError(f"invalid package name: {package}")

        pkg_manager = cls._resolve_package_manager()
        weak_deps_flag = (
            " --setopt=install_weak_deps=0"
            if not install_weak_deps and pkg_manager in ("dnf", "dnf5", "microdnf")
            else ""
        )
        package_args = shlex.join(cleaned_packages)
        install_error: BaseException | None = None
        try:
            Invoker.invoke_with_transient_retry(
                f"{pkg_manager} install -y{weak_deps_flag} {package_args}"
            )
        except BaseException as exc:
            install_error = exc
            raise
        finally:
            if clean_cache:
                try:
                    Invoker.invoke(command=f"{pkg_manager} clean all")
                except Exception as cleanup_exc:
                    if install_error is not None:
                        install_error.add_note(
                            f"DNF cleanup also failed: {cleanup_exc}"
                        )
                    else:
                        raise
