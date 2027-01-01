from pathlib import Path

import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


@pytest.mark.parametrize(
    ("os_release_content", "expected"),
    [
        ("ID=arch\n", True),
        ("ID=archlinux\n", True),
        ("ID=manjaro\nID_LIKE=arch\n", True),
        ('ID="endeavouros"\nID_LIKE="arch"\n', True),
        ("ID=debian\n", False),
        ("ID=fedora\n", False),
        ("ID=alpine\n", False),
        ("ID=loongarch\n", False),
    ],
)
def test_is_arch_like(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    os_release_content: str,
    expected: bool,
) -> None:
    os_release_file = tmp_path / "os-release"
    os_release_file.write_text(os_release_content, encoding="utf-8")
    monkeypatch.setattr(LinuxInformationDesk, "OS_RELEASE_PATH", str(os_release_file))

    assert PacmanInstaller.is_arch_like() is expected


@pytest.mark.integration
@pytest.mark.parametrize(
    ("packages", "extra_flags", "test_command", "image", "expected_result", "docker_platform"),
    [
        pytest.param(
            '"nanolayer-missing-xyz|jq"',
            "--ephemeral patch",
            (
                "jq --version && "
                "! pacman -Qi patch >/dev/null 2>&1 && "
                'test -z "$(ls -A /var/cache/pacman/pkg 2>/dev/null)" && '
                'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install pacman jq --no-clean-cache --no-preserve-sync-db && '
                'test -n "$(ls -A /var/lib/pacman/sync 2>/dev/null)"'
            ),
            "archlinux:latest",
            0,
            "linux/amd64",
            id="archlinux-amd64",
        ),
    ],
)
def test_pacman_install_integration(
    packages: str,
    extra_flags: str,
    test_command: str,
    image: str,
    expected_result: int,
    docker_platform: str,
) -> None:
    pythonpath = get_container_pythonpath(image=image, docker_platform=docker_platform)
    full_test_command = (
        f"export NL_PYTHONPATH={pythonpath} && "
        f"! pacman -Qi patch >/dev/null 2>&1 && "
        f'BEFORE_SYNC="$(ls -A /var/lib/pacman/sync 2>/dev/null || true)" && '
        f'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install pacman {packages} {extra_flags} && '
        f'AFTER_SYNC="$(ls -A /var/lib/pacman/sync 2>/dev/null || true)" && '
        f'[ "$BEFORE_SYNC" = "$AFTER_SYNC" ] && '
        f"{test_command}"
    )

    assert expected_result == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
