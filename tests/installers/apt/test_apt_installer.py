import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "packages,additional_flags,test_command,image,expected_result,docker_platform",
    [
        pytest.param(
            '"nanolayer-missing-xyz|tmux"',
            "--ephemeral dos2unix",
            (
                "tmux -V && ! dpkg -s dos2unix >/dev/null 2>&1 && "
                '$SUDO env PATH="$PATH" PYTHONPATH="$NL_PYTHONPATH" '
                '"$PYTHON_BIN" -m nanolayer install apt htop --no-clean-cache --no-preserve-apt-list && '
                'htop --version && test -n "$(ls -A /var/lib/apt/lists 2>/dev/null)"'
            ),
            "mcr.microsoft.com/devcontainers/python:3.14-bookworm",
            0,
            "linux/amd64",
            id="bookworm-amd64",
        ),
    ],
)
def test_apt_install(
    packages: str,
    additional_flags: str,
    test_command: str,
    image: str,
    expected_result: int,
    docker_platform: str,
) -> None:
    pythonpath = get_container_pythonpath(image=image, docker_platform=docker_platform)
    full_test_command = (
        f"export NL_PYTHONPATH={pythonpath} && "
        f'PYTHON_BIN="$(command -v python3)" && '
        f"if command -v sudo >/dev/null 2>&1; then SUDO=sudo; else SUDO=; fi && "
        f"! dpkg -s dos2unix >/dev/null 2>&1 && "
        f'BEFORE_LISTS="$(ls -A /var/lib/apt/lists 2>/dev/null || true)" && '
        f'$SUDO env PATH="$PATH" GITHUB_TOKEN="${{GITHUB_TOKEN:-}}" PYTHONPATH="$NL_PYTHONPATH" '
        f'"$PYTHON_BIN" -m nanolayer install apt {packages} {additional_flags} && '
        f'AFTER_LISTS="$(ls -A /var/lib/apt/lists 2>/dev/null || true)" && '
        f'[ "$BEFORE_LISTS" = "$AFTER_LISTS" ] && {test_command}'
    )

    assert expected_result == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
