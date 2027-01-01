import shlex
from typing import List, Optional

from nanolayer.installers.apt_common import (
    PPA_SUPPORT_PACKAGES,
    PPA_SUPPORT_PACKAGES_DEBIAN,
    apt_install_session,
    is_debian_like_distro,
)
from nanolayer.installers.pkg_common import parse_package_specs
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


class AptGetInstaller:
    PPA_SUPPORT_PACKAGES = PPA_SUPPORT_PACKAGES
    PPA_SUPPORT_PACKAGES_DEBIAN = PPA_SUPPORT_PACKAGES_DEBIAN

    @staticmethod
    def normalize_ppas(ppas: List[str]) -> List[str]:
        # normalize ppas to have the ppa: initials
        for ppa_idx, ppa in enumerate(ppas):
            if "ppa:" != ppa[:4]:
                ppas[ppa_idx] = f"ppa:{ppa}"
        return ppas

    @classmethod
    def is_ubuntu(cls) -> bool:
        return (
            LinuxInformationDesk.get_release_id()
            == LinuxInformationDesk.LinuxReleaseID.ubuntu
        )

    @classmethod
    def is_debian_like(cls) -> bool:
        return is_debian_like_distro()

    @classmethod
    def install(
        cls,
        packages: List[str],
        ppas: Optional[List[str]] = None,
        force_ppas_on_non_ubuntu: bool = False,
        clean_ppas: bool = True,
        clean_cache: bool = True,
        preserve_apt_list: bool = True,
        ephemeral: Optional[List[str]] = None,
    ) -> None:
        assert (
            cls.is_debian_like()
        ), "apt-get should be used on debian-like linux distribution (debian, ubuntu, raspian  etc)"

        package_specs = parse_package_specs(packages, allow_empty=bool(ephemeral))
        ephemeral_specs = (
            parse_package_specs(ephemeral, allow_empty=True) if ephemeral else []
        )
        if not package_specs and not ephemeral_specs:
            raise ValueError("packages cannot be empty")

        with apt_install_session(
            "apt-get clean",
            clean_ppas=clean_ppas,
            clean_cache=clean_cache,
            preserve_apt_list=preserve_apt_list,
        ) as session:
            Invoker.invoke_with_transient_retry("apt-get update -y")
            if ppas:
                session.add_ppas(
                    ppas,
                    is_ubuntu=cls.is_ubuntu(),
                    force_on_non_ubuntu=force_ppas_on_non_ubuntu,
                )
            resolved_packages = session.resolve_packages(package_specs)
            if ephemeral_specs:
                session.ensure_ephemeral_packages(
                    ephemeral_specs,
                    permanent_packages=resolved_packages,
                    no_install_recommends=True,
                )
            if resolved_packages:
                package_args = shlex.join(resolved_packages)
                Invoker.invoke_with_transient_retry(
                    f"apt-get install -y --no-install-recommends {package_args}"
                )
