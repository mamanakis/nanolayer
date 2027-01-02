import pytest
from helpers import execute_current_python_in_container, get_container_pythonpath

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "packages,extra_flags,post_command,image,expected_result,docker_platform",
    [
        pytest.param(
            '"nanolayer-missing-xyz|jq,curl"',
            "--ephemeral patch",
            (
                "jq --version && curl --version && "
                "! apk info -e patch >/dev/null 2>&1 && "
                'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install pkg bash --no-clean-cache && '
                "bash --version"
            ),
            "python:3.14-alpine3.23",
            0,
            "linux/amd64",
            id="alpine-amd64",
        ),
        pytest.param(
            '"nanolayer-missing-xyz|bash"',
            "--ephemeral patch",
            "which bash && ! apk info -e patch >/dev/null 2>&1",
            "python:3.14-alpine3.23",
            0,
            "linux/arm64",
            id="alpine-arm64",
        ),
    ],
)
def test_apk_install(
    packages: str,
    extra_flags: str,
    post_command: str,
    image: str,
    expected_result: int,
    docker_platform: str,
) -> None:
    pythonpath = get_container_pythonpath(image=image, docker_platform=docker_platform)
    full_test_command = (
        f"export NL_PYTHONPATH={pythonpath} && "
        f"! apk info -e patch >/dev/null 2>&1 && "
        f'BEFORE_CACHE="$(ls -A /var/cache/apk 2>/dev/null || true)" && '
        f'PYTHONPATH="$NL_PYTHONPATH" python3 -m nanolayer install apk {packages} {extra_flags} && '
        f'AFTER_CACHE="$(ls -A /var/cache/apk 2>/dev/null || true)" && '
        f'[ "$BEFORE_CACHE" = "$AFTER_CACHE" ] && '
        f"{post_command}"
    )

    assert expected_result == execute_current_python_in_container(
        test_command=full_test_command,
        image=image,
        docker_platform=docker_platform,
    )
