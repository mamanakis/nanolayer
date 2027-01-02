import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

pytestmark = pytest.mark.integration

DEBIAN_IMAGE = "mcr.microsoft.com/devcontainers/python:3.14-bookworm"
ALPINE_IMAGE = "python:3.14-alpine3.23"


@pytest.mark.parametrize(
    "image,docker_platform,scenario_commands",
    [
        pytest.param(
            DEBIAN_IMAGE,
            "linux/amd64",
            (
                # 1. Rootless --dry-run --json probe
                'env GITHUB_TOKEN="${GITHUB_TOKEN:-}" PYTHONPATH="$NL_PYTHONPATH" '
                '"$PYTHON_BIN" -m nanolayer install gh-release cli/cli gh --dry-run --json '
                '| grep -q \'"asset_name"\' && '
                # 2. .tar.gz + custom --bin-location + --force overwrite
                '$NL_RUN cli/cli gh --bin-location /usr/local/nl-bin && '
                '/usr/local/nl-bin/gh --version && '
                '$NL_RUN cli/cli gh --bin-location /usr/local/nl-bin --force && '
                # 3. Single .gz compressed binary
                '$NL_RUN jpillora/chisel chisel && chisel --version && '
                # 4. Monorepo --release-tag-regex + --asset-regex (.zip)
                r"$NL_RUN bitwarden/clients bw --release-tag-regex 'cli\-' --asset-regex '^bw-oss-' && "
                "bw --version"
            ),
            id="debian-amd64",
        ),
        pytest.param(
            ALPINE_IMAGE,
            "linux/amd64",
            # Alpine musl ABI filtering + .tar.xz extraction
            "$NL_RUN upx/upx upx --version v5.0.2 && upx --version",
            id="alpine-musl-amd64",
        ),
        pytest.param(
            DEBIAN_IMAGE,
            "linux/arm64",
            # Native linux/arm64 dry-run + .tar.gz installation
            (
                'env GITHUB_TOKEN="${GITHUB_TOKEN:-}" PYTHONPATH="$NL_PYTHONPATH" '
                '"$PYTHON_BIN" -m nanolayer install gh-release cli/cli gh --dry-run --json '
                '| grep -q \'"asset_name"\' && '
                "$NL_RUN cli/cli gh && gh --version"
            ),
            id="debian-arm64",
        ),
    ],
)
def test_gh_release_install(
    image: str,
    docker_platform: str,
    scenario_commands: str,
) -> None:
    pythonpath = get_container_pythonpath(image=image, docker_platform=docker_platform)
    full_test_command = (
        f"export NL_PYTHONPATH={pythonpath} && "
        f'PYTHON_BIN="$(command -v python3)" && '
        f"if command -v sudo >/dev/null 2>&1; then SUDO=sudo; else SUDO=; fi && "
        f'NL_RUN="$SUDO env PATH=$PATH GITHUB_TOKEN=${{GITHUB_TOKEN:-}} '
        f'PYTHONPATH=$NL_PYTHONPATH $PYTHON_BIN -m nanolayer install gh-release" && '
        f"{scenario_commands}"
    )

    assert 0 == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
