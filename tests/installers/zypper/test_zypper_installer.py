from pathlib import Path

import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

from nanolayer.installers.zypper.zypper_installer import ZypperInstaller
from nanolayer.utils.linux_information_desk import LinuxInformationDesk


@pytest.mark.parametrize(
    ("os_release_content", "expected"),
    [
        ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', True),
        ('ID="opensuse-leap"\nID_LIKE="suse opensuse"\n', True),
        ('ID="sles"\nID_LIKE="suse"\n', True),
        ("ID=debian\n", False),
        ("ID=fedora\n", False),
        ("ID=alpine\n", False),
        ("ID=arch\n", False),
    ],
)
def test_is_suse_like(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    os_release_content: str,
    expected: bool,
) -> None:
    os_release_file = tmp_path / "os-release"
    os_release_file.write_text(os_release_content, encoding="utf-8")
    monkeypatch.setattr(LinuxInformationDesk, "OS_RELEASE_PATH", str(os_release_file))

    assert ZypperInstaller.is_suse_like() is expected


@pytest.mark.integration
@pytest.mark.parametrize(
    ("packages", "extra_flags", "test_command", "image", "expected_result", "docker_platform"),
    [
        pytest.param(
            '"nanolayer-missing-xyz|jq"',
            "--ephemeral patch",
            (
                "jq --version && ! rpm -q patch >/dev/null 2>&1 && "
                'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install pkg which --no-clean-cache && '
                "which jq"
            ),
            "opensuse/leap:15.6",
            0,
            "linux/amd64",
            id="opensuse-leap-15.6-amd64",
        ),
    ],
)
def test_zypper_install_integration(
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
        f"! rpm -q patch >/dev/null 2>&1 && "
        f'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install zypper {packages} {extra_flags} && '
        f"{test_command}"
    )

    assert expected_result == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
