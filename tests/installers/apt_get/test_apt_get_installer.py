import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "packages,additional_flags,check_rollback,test_command,image,expected_result,docker_platform",
    [
        pytest.param(
            "neovim",
            "--ppas ppa:neovim-ppa/stable",
            False,
            "nvim --version",
            "mcr.microsoft.com/devcontainers/base:ubuntu-24.04",
            0,
            "linux/amd64",
            id="ubuntu-24.04-ppa-amd64",
        ),
        pytest.param(
            '"nanolayer-missing-xyz|tmux"',
            "--ephemeral dos2unix",
            True,
            (
                "tmux -V && ! dpkg -s dos2unix >/dev/null 2>&1 && "
                "dpkg-query -W -f='${db:Status-Status}\\n' sl | grep -qx installed && "
                '$SUDO env PATH="$PATH" PYTHONPATH="$NL_PYTHONPATH" '
                '"$PYTHON_BIN" -m nanolayer install pkg htop && '
                'PKG_LISTS="$(ls -A /var/lib/apt/lists 2>/dev/null || true)" && '
                '[ "$BEFORE_LISTS" = "$PKG_LISTS" ] && htop --version'
            ),
            "mcr.microsoft.com/devcontainers/python:3.14-bookworm",
            0,
            "linux/amd64",
            id="bookworm-amd64-rollback",
        ),
        pytest.param(
            '"nanolayer-missing-xyz|tmux"',
            "--ephemeral dos2unix",
            False,
            "tmux -V && ! dpkg -s dos2unix >/dev/null 2>&1",
            "mcr.microsoft.com/devcontainers/python:3.14-bookworm",
            0,
            "linux/arm64",
            id="bookworm-arm64",
        ),
    ],
)
def test_apt_get_install(
    packages: str,
    additional_flags: str,
    check_rollback: bool,
    test_command: str,
    image: str,
    expected_result: int,
    docker_platform: str,
) -> None:
    ppa_purge_assert = (
        '( [ "$HAD_SPC" = "1" ] || ! dpkg -s software-properties-common >/dev/null 2>&1 ) && '
        if "--ppas" in additional_flags
        else ""
    )
    ephemeral_pre_assert = (
        "! dpkg -s dos2unix >/dev/null 2>&1 && "
        if "dos2unix" in additional_flags
        else ""
    )
    orphan_setup = (
        "$SUDO apt-get update -y && "
        "$SUDO apt-get install -y --no-install-recommends sl && "
        "$SUDO apt-mark auto sl && "
        "$SUDO apt-get -s autoremove | grep '^Remv sl ' >/dev/null && "
        if check_rollback
        else ""
    )
    rollback_pre_check = (
        'if $SUDO env PATH="$PATH" PYTHONPATH="$NL_PYTHONPATH" '
        '"$PYTHON_BIN" -m nanolayer install apt-get nanolayer-nonexistent-pkg-xyz987; then exit 1; fi && '
        'RB_LISTS="$(ls -A /var/lib/apt/lists 2>/dev/null || true)" && '
        'RB_SOURCES="$(ls -A /etc/apt/sources.list.d 2>/dev/null || true)" && '
        '[ "$BEFORE_LISTS" = "$RB_LISTS" ] && '
        '[ "$BEFORE_SOURCES" = "$RB_SOURCES" ] && '
        "! test -e /etc/apt/apt.conf.d/99nanolayer-retries && "
        if check_rollback
        else ""
    )
    pythonpath = get_container_pythonpath(image=image, docker_platform=docker_platform)
    full_test_command = (
        f"export NL_PYTHONPATH={pythonpath} && "
        f'PYTHON_BIN="$(command -v python3)" && '
        f"if command -v sudo >/dev/null 2>&1; then SUDO=sudo; else SUDO=; fi && "
        f'if dpkg -s software-properties-common >/dev/null 2>&1; then HAD_SPC=1; else HAD_SPC=0; fi && '
        f"{ephemeral_pre_assert}{orphan_setup}"
        f'BEFORE_LISTS="$(ls -A /var/lib/apt/lists 2>/dev/null || true)" && '
        f'BEFORE_SOURCES="$(ls -A /etc/apt/sources.list.d 2>/dev/null || true)" && '
        f"{rollback_pre_check}"
        f'$SUDO env PATH="$PATH" GITHUB_TOKEN="${{GITHUB_TOKEN:-}}" PYTHONPATH="$NL_PYTHONPATH" '
        f'"$PYTHON_BIN" -m nanolayer install apt-get {packages} {additional_flags} && '
        f'AFTER_LISTS="$(ls -A /var/lib/apt/lists 2>/dev/null || true)" && '
        f'AFTER_SOURCES="$(ls -A /etc/apt/sources.list.d 2>/dev/null || true)" && '
        f'[ "$BEFORE_LISTS" = "$AFTER_LISTS" ] && '
        f'[ "$BEFORE_SOURCES" = "$AFTER_SOURCES" ] && '
        f"{ppa_purge_assert}{test_command}"
    )

    assert expected_result == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
