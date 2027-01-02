"""Shared state tracking and cleanup for the Debian-family installers."""

import os
import shlex
import subprocess
import tempfile
import warnings
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from nanolayer.installers.pkg_common import (
    parse_package_specs,
    resolve_package_specs,
)
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

APT_LISTS_DIR = "/var/lib/apt/lists"
APT_CONF_D_DIR = "/etc/apt/apt.conf.d"
APT_RETRY_CONF_FILENAME = "99nanolayer-retries"
DEFAULT_APT_ACQUIRE_RETRIES = 3
PPA_SUPPORT_PACKAGES: tuple[str, ...] = ("software-properties-common",)
PPA_SUPPORT_PACKAGES_DEBIAN: tuple[str, ...] = ("python3-launchpadlib",)
DEBIAN_LIKE_RELEASE_IDS = frozenset(
    {
        LinuxInformationDesk.LinuxReleaseID.debian,
        LinuxInformationDesk.LinuxReleaseID.ubuntu,
        LinuxInformationDesk.LinuxReleaseID.raspbian,
    }
)


def is_debian_like_distro() -> bool:
    return LinuxInformationDesk.is_release_or_path_fallback(
        DEBIAN_LIKE_RELEASE_IDS, ("apt-get",)
    )


def clean_apt_packages(packages: list[str]) -> list[str]:
    specs = parse_package_specs(packages)
    return ["|".join(spec) for spec in specs]


def _apt_output(*argv: str) -> str:
    return subprocess.check_output(
        argv, text=True, env={**os.environ, "LC_ALL": "C"}
    )


def _installed_packages() -> set[str]:
    output = _apt_output("dpkg-query", "-W", "-f=${db:Status-Status}\t${binary:Package}\n")
    return {
        line.split("\t", 1)[1]
        for line in output.splitlines()
        if line.startswith("installed\t")
    }


def _planned_removals(output: str) -> set[str]:
    return {
        line.split()[1]
        for line in output.splitlines()
        if line.startswith(("Remv ", "Purg "))
    }


class AptInstallSession:
    def __init__(
        self,
        clean_command: str,
        *,
        clean_ppas: bool = True,
        clean_cache: bool = True,
        preserve_apt_list: bool = True,
    ) -> None:
        self.clean_command = clean_command
        self.clean_ppas = clean_ppas
        self.clean_cache = clean_cache
        self.preserve_apt_list = preserve_apt_list
        self._added_ppas: list[str] = []
        self._temporary_packages: set[str] = set()

    @staticmethod
    def _is_apt_candidate_available(candidate: str) -> bool:
        quoted = shlex.quote(candidate)
        return (
            Invoker.invoke(
                f"apt-get -s install {quoted}", raise_on_failure=False
            )
            == 0
        )

    def resolve_packages(
        self, specs: Sequence[tuple[str, ...]]
    ) -> list[str]:
        return resolve_package_specs(specs, self._is_apt_candidate_available)

    def ensure_temporary_package(
        self, package: str, *, no_install_recommends: bool = False
    ) -> None:
        before = _installed_packages()
        if package.partition("=")[0] in before:
            return
        flags = " --no-install-recommends" if no_install_recommends else ""
        name = shlex.quote(package)
        # Auto-mark newly installed helpers so APT can keep any that the
        # permanent install still needs. The journal also includes new deps.
        try:
            Invoker.invoke_with_transient_retry(
                f"apt-get install -y{flags} --mark-auto {name}"
            )
        except Exception as exc:
            try:
                self._temporary_packages.update(_installed_packages() - before)
            except Exception as probe_error:
                exc.add_note(f"Could not read APT package state: {probe_error}")
            raise
        self._temporary_packages.update(_installed_packages() - before)

    def _purge_temporary_packages(self) -> None:
        if not self._temporary_packages:
            return
        # Autoremove is only a query. Never run it as a mutating command.
        eligible = _planned_removals(_apt_output("apt-get", "-s", "autoremove", "--purge"))
        installed = _installed_packages()
        allowed = self._temporary_packages & installed
        # APT can omit the native arch qualifier that dpkg uses for Multi-Arch
        # packages. Accept an unqualified name only if it maps to one package.
        base_counts = Counter(name.partition(":")[0] for name in installed)
        bare_names = {pkg.partition(":")[0] for pkg in allowed}
        allowed.update(name for name in bare_names if base_counts[name] == 1)
        packages = sorted(eligible & allowed)
        if not packages:
            return
        args = ("-o", "APT::Get::AutomaticRemove=false", "purge", *packages)
        plan = _apt_output("apt-get", "-s", *args)
        if _planned_removals(plan) != set(packages) or any(
            line.startswith(("Inst ", "Conf ")) for line in plan.splitlines()
        ):
            raise RuntimeError("APT refused scoped cleanup: explicit purge plan changed")
        Invoker.invoke(shlex.join(("apt-get", "-y", *args)))

    def ensure_ephemeral_packages(
        self,
        ephemeral_specs: Sequence[tuple[str, ...]],
        *,
        permanent_packages: Sequence[str] = (),
        no_install_recommends: bool = True,
    ) -> None:
        resolved_ephemeral = self.resolve_packages(ephemeral_specs)
        permanent_set = set(permanent_packages)
        seen: set[str] = set()
        for pkg in resolved_ephemeral:
            if pkg in seen or pkg in permanent_set:
                continue
            seen.add(pkg)
            self.ensure_temporary_package(
                pkg, no_install_recommends=no_install_recommends
            )

    def add_ppas(
        self,
        ppas: list[str] | None,
        *,
        is_ubuntu: bool,
        force_on_non_ubuntu: bool,
    ) -> None:
        if not ppas:
            return
        cleaned_ppas: list[str] = []
        for ppa in ppas:
            stripped = ppa.strip()
            if not stripped:
                continue
            if stripped.startswith("-"):
                raise ValueError(f"invalid ppa: {stripped}")
            cleaned_ppas.append(stripped)
        if not cleaned_ppas:
            return

        if not is_ubuntu and not force_on_non_ubuntu:
            warnings.warn(
                "PPAs are ignored on non-Ubuntu distributions; "
                "use --force-ppas-on-non-ubuntu to include them anyway.",
                stacklevel=2,
            )
            return

        packages = PPA_SUPPORT_PACKAGES
        if not is_ubuntu:
            packages += PPA_SUPPORT_PACKAGES_DEBIAN
        for package in packages:
            self.ensure_temporary_package(package)

        for ppa in cleaned_ppas:
            name = shlex.quote(ppa if ppa.startswith("ppa:") else f"ppa:{ppa}")
            # Update separately so a failed index refresh cannot lose additions.
            Invoker.invoke_with_transient_retry(
                f"add-apt-repository -y --no-update {name}"
            )
            self._added_ppas.append(name)
        Invoker.invoke_with_transient_retry("apt-get update -y")

    def cleanup(
        self, backup: Path | None = None, *, lists_existed: bool = True
    ) -> list[Exception]:
        commands: list[str] = []
        if self.clean_ppas:
            commands.extend(
                f"add-apt-repository -y --no-update --remove {ppa}"
                for ppa in reversed(self._added_ppas)
            )
        if self.clean_cache:
            commands.append(self.clean_command)
        failures: list[Exception] = []

        def run_cleanup(command: str) -> None:
            try:
                Invoker.invoke(command)
            except Exception as exc:
                failures.append(exc)

        for command in commands:
            run_cleanup(command)
        try:
            self._purge_temporary_packages()
        except Exception as exc:
            failures.append(exc)

        if self.preserve_apt_list:
            if backup is not None:
                run_cleanup(
                    f"rm -rf -- {APT_LISTS_DIR} && mv -- {shlex.quote(str(backup))} {APT_LISTS_DIR}"
                )
            elif not lists_existed and Path(APT_LISTS_DIR).exists():
                run_cleanup(f"rm -rf -- {APT_LISTS_DIR}")
        return failures


def _write_apt_retry_config() -> Path | None:
    raw = os.environ.get("NANOLAYER_NETWORK_RETRIES", "").strip()
    retries = DEFAULT_APT_ACQUIRE_RETRIES
    if raw:
        try:
            retries = int(raw)
        except ValueError:
            retries = DEFAULT_APT_ACQUIRE_RETRIES
    if retries <= 0:
        return None

    conf_dir = Path(APT_CONF_D_DIR)
    if not conf_dir.is_dir() or not os.access(conf_dir, os.W_OK):
        return None

    conf_path = conf_dir / APT_RETRY_CONF_FILENAME
    if conf_path.exists():
        return None
    try:
        conf_path.write_text(f'Acquire::Retries "{retries}";\n', encoding="utf-8")
        return conf_path
    except OSError:
        return None


@contextmanager
def apt_install_session(
    clean_command: str,
    *,
    clean_ppas: bool = True,
    clean_cache: bool = True,
    preserve_apt_list: bool = True,
) -> Iterator[AptInstallSession]:
    with tempfile.TemporaryDirectory() as tempdir:
        lists_existed = Path(APT_LISTS_DIR).exists()
        backup: Path | None = None
        if preserve_apt_list and lists_existed:
            # Do not attempt a restore unless the backup completed successfully.
            Invoker.invoke(f"cp -p -R {APT_LISTS_DIR} {shlex.quote(tempdir)}")
            backup = Path(tempdir) / "lists"
        retry_conf = _write_apt_retry_config()
        session = AptInstallSession(
            clean_command,
            clean_ppas=clean_ppas,
            clean_cache=clean_cache,
            preserve_apt_list=preserve_apt_list,
        )
        install_error: BaseException | None = None
        try:
            yield session
        except BaseException as exc:
            install_error = exc
            raise
        finally:
            failures: list[Exception] = []
            if retry_conf is not None:
                try:
                    retry_conf.unlink(missing_ok=True)
                except OSError as exc:
                    failures.append(exc)
            failures.extend(session.cleanup(backup, lists_existed=lists_existed))
            if failures and install_error is None:
                raise ExceptionGroup("APT cleanup failed", failures)
            if install_error is not None:
                for failure in failures:
                    install_error.add_note(f"APT cleanup also failed: {failure}")
