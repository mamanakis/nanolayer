import shlex
import shutil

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
        return (
            LinuxInformationDesk.get_release_id(id_like=True)
            in cls.SUPPORTED_RELEASE_IDS
        )

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        no_recommends: bool = True,
    ) -> None:
        assert cls.is_suse_like(), (
            "zypper should be used on SUSE/openSUSE-like linux distributions "
            "(openSUSE, SLES, SUSE BCI, etc.)"
        )

        cleaned_packages = [package.strip() for package in packages if package.strip()]
        if not cleaned_packages:
            raise ValueError("packages cannot be empty")
        for package in cleaned_packages:
            if package.startswith("-"):
                raise ValueError(f"invalid package name: {package}")

        if shutil.which("zypper") is None:
            raise FileNotFoundError("'zypper' was not found in PATH")

        recommends_flag = " --no-recommends" if no_recommends else ""
        package_args = shlex.join(cleaned_packages)
        install_error: BaseException | None = None
        try:
            Invoker.invoke_with_transient_retry(
                f"zypper --non-interactive install{recommends_flag} {package_args}"
            )
        except BaseException as exc:
            install_error = exc
            raise
        finally:
            if clean_cache:
                try:
                    Invoker.invoke(command="zypper --non-interactive clean --all")
                except Exception as cleanup_exc:
                    if install_error is not None:
                        install_error.add_note(
                            f"Zypper cleanup also failed: {cleanup_exc}"
                        )
                    else:
                        raise
