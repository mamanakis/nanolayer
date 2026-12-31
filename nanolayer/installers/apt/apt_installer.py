import shlex

from nanolayer.installers.apt_common import (
    apt_install_session,
    clean_apt_packages,
    is_debian_like_distro,
)
from nanolayer.installers.apt_get.apt_get_installer import AptGetInstaller
from nanolayer.utils.invoker import Invoker


class AptInstaller:
    @staticmethod
    def _parse_env_file(path: str) -> dict[str, str]:
        items: dict[str, str] = {}
        with open(path, encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.rstrip("\n")
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                items[key] = value
        return items

    @classmethod
    def is_debian_like(cls) -> bool:
        return is_debian_like_distro()

    @classmethod
    def install(
        cls,
        packages: list[str],
        ppas: list[str] | None = None,
        force_ppas_on_non_ubuntu: bool = False,
        clean_ppas: bool = True,
        clean_cache: bool = True,
        preserve_apt_list: bool = True,
    ) -> None:
        assert (
            cls.is_debian_like()
        ), "apt should be used on debian-like linux distribution (debian, ubuntu, raspian  etc)"

        package_args = shlex.join(clean_apt_packages(packages))
        with apt_install_session(
            "apt clean",
            clean_ppas=clean_ppas,
            clean_cache=clean_cache,
            preserve_apt_list=preserve_apt_list,
        ) as session:
            Invoker.invoke_with_transient_retry("apt update -y")
            if ppas:
                session.add_ppas(
                    ppas,
                    is_ubuntu=AptGetInstaller.is_ubuntu(),
                    force_on_non_ubuntu=force_ppas_on_non_ubuntu,
                )
            Invoker.invoke_with_transient_retry(
                f"apt install -y --no-install-recommends {package_args}"
            )
