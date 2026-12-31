import shlex
import tempfile
from pathlib import Path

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
        cleaned_packages = [package.strip() for package in packages if package.strip()]
        if not cleaned_packages:
            raise ValueError("packages cannot be empty")
        for package in cleaned_packages:
            if package.startswith("-"):
                raise ValueError(f"invalid package name: {package}")
        return cleaned_packages

    @classmethod
    def is_alpine(cls) -> bool:
        return (
            LinuxInformationDesk.get_release_id()
            == LinuxInformationDesk.LinuxReleaseID.alpine
        )

    @classmethod
    def is_apk_based(cls) -> bool:
        return (
            LinuxInformationDesk.get_release_id(id_like=True)
            in cls.SUPPORTED_RELEASE_IDS
        )

    @classmethod
    def delete(cls, packages: list[str]) -> None:
        assert (
            cls.is_apk_based()
        ), "apk should be used on alpine or wolfi linux distributions"
        cleaned_packages = cls._clean_packages(packages)
        Invoker.invoke(command=f"apk del {shlex.join(cleaned_packages)}")

    @classmethod
    def install(
        cls,
        packages: list[str],
        preserve_apk_cache: bool = True,
    ) -> None:
        assert (
            cls.is_apk_based()
        ), "apk should be used on alpine or wolfi linux distributions"

        cleaned_packages = cls._clean_packages(packages)

        package_args = shlex.join(cleaned_packages)
        with tempfile.TemporaryDirectory() as tempdir:
            cache_existed = Path(APK_CACHE_DIR).exists()
            backup: Path | None = None
            if preserve_apk_cache and cache_existed:
                Invoker.invoke(
                    command=f"cp -p -R {shlex.quote(APK_CACHE_DIR)} {shlex.quote(tempdir)}"
                )
                backup = Path(tempdir) / Path(APK_CACHE_DIR).name

            install_error: BaseException | None = None
            try:
                Invoker.invoke_with_transient_retry(
                    f"apk add --no-cache {package_args}"
                )
            except BaseException as exc:
                install_error = exc
                raise
            finally:
                cleanup_cmd: str | None = None
                if preserve_apk_cache:
                    if backup is not None:
                        # Note: not using dir/* syntax as that doesnt work on 'sh' shell (alpine)
                        cleanup_cmd = (
                            f"rm -rf -- {shlex.quote(APK_CACHE_DIR)} "
                            f"&& mv -- {shlex.quote(str(backup))} {shlex.quote(APK_CACHE_DIR)}"
                        )
                    elif not cache_existed and Path(APK_CACHE_DIR).exists():
                        cleanup_cmd = f"rm -rf -- {shlex.quote(APK_CACHE_DIR)}"

                if cleanup_cmd is not None:
                    try:
                        Invoker.invoke(command=cleanup_cmd)
                    except Exception as cleanup_exc:
                        if install_error is not None:
                            install_error.add_note(
                                f"APK cache restore also failed: {cleanup_exc}"
                            )
                        else:
                            raise
