import logging
import os
import platform
import shutil
import sys
from enum import Enum
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class EnvFile:
    @staticmethod
    def parse(path: str) -> dict[str, str]:
        items: dict[str, str] = {}
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                items[key.strip()] = value.strip().strip('"').strip("'")
        return items


class ProcFile:
    @staticmethod
    def parse(path: str) -> dict[str, str]:
        items: dict[str, str] = {}
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if ":" in line:
                    key, value = line.split(":", 1)
                    items[key.strip()] = value.strip()
        return items


class LinuxInformationDesk:
    OS_RELEASE_PATH = "/etc/os-release"
    FALLBACK_OS_RELEASE_PATH: Optional[str] = "/usr/lib/os-release"
    PACKAGE_MANAGER_FAMILIES: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("apt-get", ("apt-get",)),
        ("apk", ("apk",)),
        ("dnf", ("dnf", "dnf5", "microdnf", "tdnf", "yum")),
        ("pacman", ("pacman",)),
        ("zypper", ("zypper",)),
    )

    class Bitness(Enum):
        B32BIT = "32bit"
        B64BIT = "64bit"

    class Architecture(Enum):
        ARM64 = "arm64"
        x86_64 = "x86_64"
        ARMV5 = "armv5"
        ARMV6 = "armv6"
        ARMV7 = "armv7"
        ARMHF = "armhf"
        ARM32 = "arm32"
        I386 = "i386"
        I686 = "i686"
        PPC64 = "ppc64"
        S390 = "s390"
        RISCV64 = "riscv64"
        LOONGARCH64 = "loongarch64"
        MIPS = "mips"
        SPARC = "sparc"
        OTHER = "other"

    @classmethod
    def get_architecture(cls) -> "LinuxInformationDesk.Architecture":
        architecture = platform.machine().lower()
        if "x86_64" in architecture or "amd64" in architecture:
            return cls.Architecture.x86_64
        if "arm64" in architecture or "aarch64" in architecture:
            return cls.Architecture.ARM64
        if "armv5" in architecture:
            return cls.Architecture.ARMV5
        if "armv6" in architecture:
            return cls.Architecture.ARMV6
        if "armv7" in architecture:
            return cls.Architecture.ARMV7
        if "armhf" in architecture:
            return cls.Architecture.ARMHF
        if "i386" in architecture:
            return cls.Architecture.I386
        if "i686" in architecture:
            return cls.Architecture.I686
        if "ppc" in architecture:
            return cls.Architecture.PPC64
        if "arm32" in architecture:
            return cls.Architecture.ARM32
        if "s390" in architecture:
            return cls.Architecture.S390
        if "riscv64" in architecture:
            return cls.Architecture.RISCV64
        if "loongarch64" in architecture or "loong64" in architecture:
            return cls.Architecture.LOONGARCH64
        if "mips" in architecture:
            return cls.Architecture.MIPS
        if "sparc" in architecture:
            return cls.Architecture.SPARC
        return cls.Architecture.OTHER

    class LinuxReleaseID(Enum):
        ubuntu = "ubuntu"
        debian = "debian"
        alpine = "alpine"
        wolfi = "wolfi"
        rhel = "rhel"
        fedora = "fedora"
        amzn = "amzn"
        azurelinux = "azurelinux"
        mariner = "mariner"
        photon = "photon"
        opensuse = "opensuse"
        sles = "sles"
        raspbian = "raspbian"
        manjaro = "manjaro"
        arch = "arch"

    @classmethod
    def _resolve_os_release_path(cls) -> str:
        if os.path.exists(cls.OS_RELEASE_PATH):
            return cls.OS_RELEASE_PATH
        if cls.FALLBACK_OS_RELEASE_PATH and os.path.exists(
            cls.FALLBACK_OS_RELEASE_PATH
        ):
            return cls.FALLBACK_OS_RELEASE_PATH
        return cls.OS_RELEASE_PATH

    @classmethod
    def _get_release_id_str(cls, id_like: bool = False) -> str:
        # Reading OS metadata does not require elevated privileges.
        parsed_os_release = EnvFile.parse(cls._resolve_os_release_path())

        if id_like:
            os_release_id = parsed_os_release.get("ID_LIKE", "").strip()
            if not os_release_id:
                os_release_id = parsed_os_release.get("ID", "").strip()
        else:
            os_release_id = parsed_os_release.get("ID", "").strip()

        return os_release_id

    @classmethod
    def get_bitness(cls) -> "LinuxInformationDesk.Bitness":
        bitness = platform.architecture()[0]

        if "32" in bitness:
            return cls.Bitness.B32BIT
        if "64" in bitness:
            return cls.Bitness.B64BIT
        raise ValueError(f"could not resolve bitness: {bitness}")

    @classmethod
    def get_release_id(
        cls, id_like: bool = False
    ) -> Optional["LinuxInformationDesk.LinuxReleaseID"]:
        tokens = set(cls._get_release_id_str(id_like=id_like).lower().split())

        if "ubuntu" in tokens:
            return cls.LinuxReleaseID.ubuntu
        if tokens & {"debian", "kali", "devuan"}:
            return cls.LinuxReleaseID.debian
        if "alpine" in tokens:
            return cls.LinuxReleaseID.alpine
        if "wolfi" in tokens or "chainguard" in tokens:
            return cls.LinuxReleaseID.wolfi
        if tokens & {"fedora", "nobara"}:
            return cls.LinuxReleaseID.fedora
        if any(t == "opensuse" or t.startswith("opensuse-") for t in tokens):
            return cls.LinuxReleaseID.opensuse
        if tokens & {"sles", "suse", "sle-micro", "sl-micro"}:
            return cls.LinuxReleaseID.sles
        if tokens & {"rhel", "centos", "almalinux", "rocky", "ol"}:
            return cls.LinuxReleaseID.rhel
        if "amzn" in tokens:
            return cls.LinuxReleaseID.amzn
        if "azurelinux" in tokens:
            return cls.LinuxReleaseID.azurelinux
        if "mariner" in tokens:
            return cls.LinuxReleaseID.mariner
        if "photon" in tokens:
            return cls.LinuxReleaseID.photon
        if "raspbian" in tokens:
            return cls.LinuxReleaseID.raspbian
        if "manjaro" in tokens:
            return cls.LinuxReleaseID.manjaro
        if tokens & {"arch", "archlinux", "cachyos", "endeavouros", "artix"}:
            return cls.LinuxReleaseID.arch
        return None

    @classmethod
    def is_release_or_path_fallback(
        cls,
        supported_ids: frozenset["LinuxInformationDesk.LinuxReleaseID"],
        fallback_binaries: tuple[str, ...],
    ) -> bool:
        try:
            release_id = cls.get_release_id(id_like=True)
        except FileNotFoundError:
            release_id = None

        if release_id is not None:
            return release_id in supported_ids

        for binary in fallback_binaries:
            if shutil.which(binary) is not None:
                logger.warning(
                    "Unrecognized Linux distribution in os-release; "
                    "falling back to detected %r package manager in PATH",
                    binary,
                )
                return True
        return False

    @classmethod
    def detect_package_manager_family_from_path(cls) -> Optional[str]:
        for family, binaries in cls.PACKAGE_MANAGER_FAMILIES:
            for binary in binaries:
                if shutil.which(binary) is not None:
                    logger.warning(
                        "Unrecognized Linux distribution in os-release; "
                        "auto-dispatching to %r via detected %r in PATH",
                        family,
                        binary,
                    )
                    return family
        return None

    @staticmethod
    def has_root_privileges() -> bool:
        # credit: https://stackoverflow.com/a/69134255/5922329
        if os.environ.get("SUDO_UID"):
            return True
        if sys.platform == "win32":
            return False
        return os.geteuid() == 0

    @staticmethod
    def is_writable_target_dir(target_dir: str | os.PathLike[str]) -> bool:
        candidate = Path(target_dir)
        if candidate.exists():
            if not candidate.is_dir():
                return False
            return os.access(candidate, os.W_OK | os.X_OK)

        parent = candidate.parent
        while not parent.exists() and parent != parent.parent:
            parent = parent.parent
        if not parent.exists() or not parent.is_dir():
            return False
        return os.access(parent, os.W_OK | os.X_OK)

    @classmethod
    def is_writable_target_file(cls, target_file: str | os.PathLike[str]) -> bool:
        candidate = Path(target_file)
        if candidate.exists():
            if candidate.is_dir():
                return False
            return os.access(candidate, os.W_OK) and cls.is_writable_target_dir(
                candidate.parent
            )
        return cls.is_writable_target_dir(candidate.parent)
