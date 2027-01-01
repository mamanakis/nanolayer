import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.binary

# This release publishes static Linux binaries for both smoke-test architectures.
UPX_SMOKE_VERSION = "v5.0.2"


@pytest.fixture(scope="session")
def nanolayer_binary() -> Path:
    if shutil.which("docker") is None:
        pytest.skip("docker is required for binary smoke tests")

    prebuilt = os.environ.get("NANOLAYER_BINARY")
    if prebuilt:
        binary_path = Path(prebuilt).resolve()
        assert binary_path.is_file(), f"NANOLAYER_BINARY not found: {binary_path}"
        return binary_path

    if sys.platform == "win32":
        pytest.skip("Linux host or NANOLAYER_BINARY is required for container binary smoke tests")

    if importlib.util.find_spec("PyInstaller") is None:
        pytest.skip("PyInstaller or NANOLAYER_BINARY is required for binary smoke tests")

    repo_root = Path(__file__).resolve().parent.parent
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onefile",
            "--name",
            "nanolayer",
            "--collect-all",
            "nanolayer",
            "--copy-metadata",
            "nanolayer",
            "--hidden-import",
            "compression.zstd",
            "--specpath",
            str(repo_root / "build"),
            "--clean",
            "nanolayer/__main__.py",
        ],
        cwd=repo_root,
        check=True,
    )
    binary_path = repo_root / "dist" / "nanolayer"
    assert binary_path.is_file(), f"Expected PyInstaller binary at {binary_path}"
    return binary_path


_APK_IMAGE_TOKENS = (
    "alpine",
    "chainguard",
    "wolfi",
)

_DNF_IMAGE_TOKENS = (
    "almalinux",
    "amazonlinux",
    "amzn",
    "azurelinux",
    "centos",
    "fedora",
    "mariner",
    "oraclelinux",
    "photon",
    "rhel",
    "rockylinux",
    "ubi",
)

_PACMAN_IMAGE_TOKENS = (
    "archlinux",
    "manjaro",
)

_ZYPPER_IMAGE_TOKENS = (
    "bci",
    "opensuse",
    "sles",
)


def _get_pkg_install_cmd(smoke_image: str) -> str:
    image_lower = smoke_image.lower()
    if any(token in image_lower for token in _APK_IMAGE_TOKENS):
        return "nanolayer install apk bash,jq,ca-certificates"
    if any(token in image_lower for token in _DNF_IMAGE_TOKENS):
        return "nanolayer install dnf jq,ca-certificates"
    if any(token in image_lower for token in _PACMAN_IMAGE_TOKENS):
        return "nanolayer install pacman jq,ca-certificates"
    if any(token in image_lower for token in _ZYPPER_IMAGE_TOKENS):
        return "nanolayer install zypper jq,ca-certificates"
    return "nanolayer install apt jq,ca-certificates"


def test_binary_in_bare_container(nanolayer_binary: Path) -> None:
    smoke_image = os.environ.get("NANOLAYER_SMOKE_IMAGE", "debian:bookworm-slim")
    pkg_install_cmd = _get_pkg_install_cmd(smoke_image)

    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{nanolayer_binary}:/usr/local/bin/nanolayer:ro",
    ]

    run_env = os.environ.copy()
    github_token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if github_token:
        run_env["GITHUB_TOKEN"] = github_token
        docker_cmd.extend(["-e", "GITHUB_TOKEN"])

    docker_cmd.extend(
        [
            smoke_image,
            "sh",
            "-euxc",
            (
                "nanolayer --version && "
                f"{pkg_install_cmd} && "
                "jq --version && "
                "if command -v patch >/dev/null 2>&1; then HAD_PATCH=1; else HAD_PATCH=0; fi && "
                'nanolayer install pkg "nanolayer-missing-xyz|jq" --ephemeral patch && '
                '( [ "$HAD_PATCH" = "1" ] || ! command -v patch >/dev/null 2>&1 ) && '
                f"nanolayer install gh-release upx/upx upx --version {UPX_SMOKE_VERSION} --dry-run --json "
                '| grep -q \'"asset_name"\' && '
                f"nanolayer install gh-release upx/upx upx --version {UPX_SMOKE_VERSION} && "
                "upx --version && "
                "nanolayer install devcontainer-feature "
                "ghcr.io/devcontainers-extra/features/bash-command:1.0.0 "
                '--option command="echo nanolayer-ok"'
            ),
        ]
    )

    result = subprocess.run(docker_cmd, check=False, env=run_env)
    assert result.returncode == 0
