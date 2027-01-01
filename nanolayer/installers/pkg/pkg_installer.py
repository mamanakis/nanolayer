"""Cross-distro package installer dispatcher (`nanolayer install pkg`)."""

from nanolayer.installers.apk.apk_installer import ApkInstaller
from nanolayer.installers.apt_common import DEBIAN_LIKE_RELEASE_IDS
from nanolayer.installers.apt_get.apt_get_installer import AptGetInstaller
from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.installers.zypper.zypper_installer import ZypperInstaller
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


class PkgInstaller:
    @classmethod
    def resolve_backend(cls) -> str:
        try:
            release_id = LinuxInformationDesk.get_release_id(id_like=True)
        except FileNotFoundError:
            release_id = None

        if release_id is not None:
            if release_id in DEBIAN_LIKE_RELEASE_IDS:
                return "apt-get"
            if release_id in ApkInstaller.SUPPORTED_RELEASE_IDS:
                return "apk"
            if release_id in DnfInstaller.SUPPORTED_RELEASE_IDS:
                return "dnf"
            if release_id in PacmanInstaller.SUPPORTED_RELEASE_IDS:
                return "pacman"
            if release_id in ZypperInstaller.SUPPORTED_RELEASE_IDS:
                return "zypper"
            raise ValueError(
                f"Unsupported Linux distribution release ID: {release_id.value!r}"
            )

        family = LinuxInformationDesk.detect_package_manager_family_from_path()
        if family is not None:
            return family

        raise FileNotFoundError(
            "Could not detect a supported Linux package manager "
            "('apt-get', 'apk', 'dnf', 'pacman', or 'zypper')"
        )

    @classmethod
    def install(
        cls,
        packages: list[str],
        clean_cache: bool = True,
        ephemeral: list[str] | None = None,
    ) -> None:
        backend = cls.resolve_backend()
        if backend == "apt-get":
            AptGetInstaller.install(
                packages=packages,
                clean_cache=clean_cache,
                preserve_apt_list=clean_cache,
                ephemeral=ephemeral,
            )
        elif backend == "apk":
            ApkInstaller.install(
                packages=packages,
                preserve_apk_cache=clean_cache,
                ephemeral=ephemeral,
            )
        elif backend == "dnf":
            DnfInstaller.install(
                packages=packages,
                clean_cache=clean_cache,
                ephemeral=ephemeral,
            )
        elif backend == "pacman":
            PacmanInstaller.install(
                packages=packages,
                clean_cache=clean_cache,
                preserve_sync_db=clean_cache,
                ephemeral=ephemeral,
            )
        elif backend == "zypper":
            ZypperInstaller.install(
                packages=packages,
                clean_cache=clean_cache,
                ephemeral=ephemeral,
            )
        else:
            raise ValueError(f"Unknown package manager backend: {backend!r}")
