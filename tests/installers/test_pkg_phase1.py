from pathlib import Path

import pytest
from apt_test_state import FakeAptState

import nanolayer.installers.apt_common as apt_common_mod
import nanolayer.installers.dnf.dnf_installer as dnf_mod
import nanolayer.installers.pacman.pacman_installer as pacman_mod
import nanolayer.installers.zypper.zypper_installer as zypper_mod
from nanolayer.installers.apk.apk_installer import ApkInstaller
from nanolayer.installers.apt_get.apt_get_installer import AptGetInstaller
from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.installers.pkg.pkg_installer import PkgInstaller
from nanolayer.installers.pkg_common import (
    PackageCandidateNotFoundError,
    parse_package_specs,
)
from nanolayer.installers.zypper.zypper_installer import ZypperInstaller
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


@pytest.mark.parametrize(
    "bad_input",
    [
        ["-f"],
        ["netcat-openbsd|-f"],
        ["-o|netcat"],
        ["netcat|"],
        ["|netcat"],
        ["   "],
    ],
)
def test_parse_package_specs_rejects_empty_and_flag_injection(
    bad_input: list[str],
) -> None:
    with pytest.raises(ValueError):
        parse_package_specs(bad_input)


def test_apt_get_resolves_fallback_candidates_and_purges_ephemeral(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.debian
        ),
    )
    lists_dir = tmp_path / "lists"
    monkeypatch.setattr(apt_common_mod, "APT_LISTS_DIR", str(lists_dir))
    monkeypatch.setattr(
        apt_common_mod, "APT_CONF_D_DIR", str(tmp_path / "no-apt-conf")
    )

    invoked: list[str] = []
    state = FakeAptState()
    state.installed.update({"make", "old-orphan"})
    state.auto_removable.add("old-orphan")
    monkeypatch.setattr(apt_common_mod, "_apt_output", state.output)

    def _fake_invoke(
        command: str, raise_on_failure: bool = True, **kwargs: object
    ) -> int:
        invoked.append(command)
        if command == "apt-get -s install netcat-traditional":
            return 100
        if command == "apt-get -s install netcat-openbsd":
            return 0
        state.observe_success(command)
        if command.endswith("--mark-auto gcc"):
            state.installed.update({"lib-temp", "lib-needed"})
            state.auto_removable.add("lib-temp")
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    AptGetInstaller.install(
        packages=["netcat-traditional|netcat-openbsd"],
        ephemeral=["gcc", "make"],
    )

    assert "apt-get install -y --no-install-recommends --mark-auto gcc" in invoked
    assert "apt-get install -y --no-install-recommends netcat-openbsd" in invoked
    assert "apt-get -y -o APT::Get::AutomaticRemove=false purge gcc lib-temp" in invoked
    assert state.installed == {"make", "old-orphan", "lib-needed"}
    assert not any("autoremove" in cmd or "--auto-remove" in cmd for cmd in invoked)


def test_apk_fallback_candidate_failure_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import nanolayer.installers.apk.apk_installer as apk_mod

    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.alpine
        ),
    )
    monkeypatch.setattr(apk_mod, "APK_CACHE_DIR", str(tmp_path / "apk-cache"))
    monkeypatch.setattr(
        Invoker,
        "invoke",
        staticmethod(lambda command, raise_on_failure=True, **kw: 1),
    )

    with pytest.raises(PackageCandidateNotFoundError, match="gpg\\|gnupg2"):
        ApkInstaller.install(["gpg|gnupg2"])


def test_pkg_installer_dispatches_to_dnf_with_ephemeral_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NANOLAYER_NETWORK_RETRIES", raising=False)
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.fedora
        ),
    )
    monkeypatch.setattr(
        dnf_mod.shutil, "which", lambda cmd: "/usr/bin/dnf" if cmd == "dnf" else None
    )

    invoked: list[str] = []

    def _fake_invoke(
        command: str, raise_on_failure: bool = True, **kwargs: object
    ) -> int:
        invoked.append(command)
        if "missingpkg" in command:
            return 1
        if command == "rpm -q gcc":
            return 1
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    assert PkgInstaller.resolve_backend() == "dnf"
    PkgInstaller.install(
        packages=["missingpkg|gnupg2"],
        ephemeral=["gcc"],
    )

    assert (
        "dnf install -y --setopt=install_weak_deps=0 --setopt=retries=3 gcc"
        in invoked
    )
    assert (
        "dnf install -y --setopt=install_weak_deps=0 --setopt=retries=3 gnupg2"
        in invoked
    )
    assert "dnf remove -y gcc" in invoked
    assert invoked[-1] == "dnf clean all"
    assert DnfInstaller.is_rhel_or_fedora_like() is True


def test_pacman_and_zypper_quote_candidates_and_purge_ephemeral(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.arch
        ),
    )
    monkeypatch.setattr(pacman_mod, "PACMAN_SYNC_DIR", str(tmp_path / "sync"))
    monkeypatch.setattr(pacman_mod, "PACMAN_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(pacman_mod.shutil, "which", lambda cmd: "/usr/bin/pacman")

    pacman_cmds: list[str] = []

    def _pacman_invoke(
        command: str, raise_on_failure: bool = True, **kwargs: object
    ) -> int:
        pacman_cmds.append(command)
        if "gnu-netcat" in command:
            return 1
        if command == "pacman -Qi base-devel":
            return 1
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_pacman_invoke))
    PacmanInstaller.install(
        packages=["gnu-netcat|openbsd-netcat", "pkg with space"],
        ephemeral=["base-devel"],
    )
    assert "pacman -Sy --noconfirm" in pacman_cmds
    assert "pacman -S --noconfirm --needed base-devel" in pacman_cmds
    assert (
        "pacman -S --noconfirm --needed openbsd-netcat 'pkg with space'"
        in pacman_cmds
    )
    assert "pacman -Rns --noconfirm base-devel" in pacman_cmds

    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_release_id",
        classmethod(
            lambda cls, id_like=False: LinuxInformationDesk.LinuxReleaseID.opensuse
        ),
    )
    monkeypatch.setattr(zypper_mod.shutil, "which", lambda cmd: "/usr/bin/zypper")

    zypper_cmds: list[str] = []

    def _zypper_invoke(
        command: str, raise_on_failure: bool = True, **kwargs: object
    ) -> int:
        zypper_cmds.append(command)
        if "missing-nc" in command:
            return 1
        if command == "rpm -q gcc":
            return 1
        return 0

    monkeypatch.setattr(Invoker, "invoke", staticmethod(_zypper_invoke))
    ZypperInstaller.install(
        packages=["missing-nc|netcat-openbsd"],
        ephemeral=["gcc"],
    )
    assert "zypper --non-interactive install --no-recommends gcc" in zypper_cmds
    assert (
        "zypper --non-interactive install --no-recommends netcat-openbsd"
        in zypper_cmds
    )
    assert "zypper --non-interactive remove --clean-deps gcc" in zypper_cmds
    assert zypper_cmds[-1] == "zypper --non-interactive clean --all"


def test_target_abi_detects_musl_loader_on_non_alpine_containers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("pydantic")
    from nanolayer.installers.gh_release.resolvers.asset_resolver import AssetResolver

    fake_lib = tmp_path / "lib"
    fake_lib.mkdir()
    (fake_lib / "ld-musl-x86_64.so.1").write_bytes(b"")

    monkeypatch.setattr(
        AssetResolver, "ALPINE_RELEASE_PATH", str(tmp_path / "no-alpine-release")
    )
    monkeypatch.setattr(
        AssetResolver, "MUSL_LOADER_GLOBS", (str(fake_lib / "ld-musl-*.so*"),)
    )
    # Simulate a frozen glibc/manylinux Python binary running inside Void musl or Chimera
    monkeypatch.setattr(
        "nanolayer.installers.gh_release.resolvers.asset_resolver.platform.libc_ver",
        lambda: ("glibc", "2.28"),
    )

    assert AssetResolver._target_abi(None, None) == "musl"
    # Known glibc distros must still classify as glibc even if musl-tools is installed
    assert (
        AssetResolver._target_abi(
            LinuxInformationDesk.LinuxReleaseID.ubuntu,
            LinuxInformationDesk.LinuxReleaseID.debian,
        )
        == "glibc"
    )

    # Without musl loader files, fall back to platform.libc_ver()
    (fake_lib / "ld-musl-x86_64.so.1").unlink()
    assert AssetResolver._target_abi(None, None) == "glibc"


def test_gh_release_resolve_and_dry_run_skip_root_and_downloads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("pydantic")
    from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller
    from nanolayer.installers.gh_release.resolvers.asset_resolver import AssetResolver
    from nanolayer.installers.gh_release.resolvers.release_resolver import (
        ReleaseResolver,
    )

    existing_bin = tmp_path / "gh"
    existing_bin.write_text("already-here", encoding="utf-8")

    monkeypatch.setattr(
        ReleaseResolver,
        "resolve",
        classmethod(lambda cls, **kwargs: "v2.65.0"),
    )
    monkeypatch.setattr(
        AssetResolver,
        "resolve",
        classmethod(
            lambda cls, **kwargs: AssetResolver.ReleaseAsset(
                name="gh_2.65.0_linux_amd64.tar.gz",
                browser_download_url="https://github.com/cli/cli/releases/download/v2.65.0/gh_2.65.0_linux_amd64.tar.gz",
                size=1024,
                digest="sha256:deadbeef",
            )
        ),
    )

    def _forbid_download(cls: object, url: str, target: Path) -> None:
        raise AssertionError("dry-run must never download assets")

    monkeypatch.setattr(
        GHReleaseInstaller, "_download_asset", classmethod(_forbid_download)
    )

    result = GHReleaseInstaller.resolve(repo="cli/cli", binary_names=["gh"])
    assert result.to_dict() == {
        "repo": "cli/cli",
        "binary_names": ["gh"],
        "tag": "v2.65.0",
        "asset_name": "gh_2.65.0_linux_amd64.tar.gz",
        "browser_download_url": "https://github.com/cli/cli/releases/download/v2.65.0/gh_2.65.0_linux_amd64.tar.gz",
        "size": 1024,
        "digest": "sha256:deadbeef",
    }

    # dry_run=True must not fail even when target binary already exists and force=False
    GHReleaseInstaller.install(
        repo="cli/cli",
        binary_names=["gh"],
        bin_location=tmp_path,
        force=False,
        dry_run=True,
    )
    assert existing_bin.read_text(encoding="utf-8") == "already-here"
