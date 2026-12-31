import hashlib
import json
import os
import platform
import re
import site
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Optional

REPO_ROOT = str(Path(__file__).resolve().parent.parent)
_PREPARED_BASE_IMAGES: set[str] = set()


def _host_docker_platform() -> str:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "linux/amd64"
    if machine in ("aarch64", "arm64"):
        return "linux/arm64"
    return f"linux/{machine}"


def _needs_native_deps(image: str, docker_platform: str = "linux/amd64") -> bool:
    host_py = f"python:{sys.version_info.major}.{sys.version_info.minor}"
    return (
        sys.platform != "linux"
        or "alpine" in image.lower()
        or host_py not in image.lower()
        or docker_platform != _host_docker_platform()
    )


def get_container_pythonpath(
    image: str = "", docker_platform: str = "linux/amd64"
) -> str:
    container_repo_dir = get_container_repo_dir()
    paths = [container_repo_dir]

    if image and _needs_native_deps(image, docker_platform):
        return ":".join(paths)

    mount_prefix = f"/mnt/{platform.node()}"
    for site_dir in site.getsitepackages() + [site.getusersitepackages()]:
        if site_dir and os.path.isdir(site_dir):
            mapped = os.path.join(mount_prefix, site_dir.lstrip("/"))
            if mapped not in paths:
                paths.append(mapped)

    return ":".join(paths)


def get_container_repo_dir() -> str:
    target_mounts_location = f"/mnt/{platform.node()}"
    return os.path.join(target_mounts_location, REPO_ROOT.strip("/"))


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _load_runtime_dependencies(repo_root: str) -> list[str]:
    pyproject_path = Path(repo_root, "pyproject.toml")
    with pyproject_path.open("rb") as f:
        data = tomllib.load(f)
    return list(data["project"]["dependencies"])


def _python_bootstrap_lines(requirements_expr: str) -> list[str]:
    py312_check = (
        "python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'"
        " >/dev/null 2>&1"
    )
    return [
        f"if ! {py312_check} || ! python3 -m pip --version >/dev/null 2>&1; then",
        "  if command -v apk >/dev/null 2>&1; then",
        "    apk add --no-cache python3 py3-pip || apk add --no-cache python-3.12 py3.12-pip",
        "  elif command -v apt-get >/dev/null 2>&1; then",
        "    apt-get update && apt-get install -y --no-install-recommends python3 python3-pip",
        "  elif command -v dnf >/dev/null 2>&1; then",
        f"    if {py312_check}; then",
        "      dnf install -y python3-pip",
        "    elif dnf install -y python3.12 python3.12-pip; then",
        '      ln -sf "$(command -v python3.12)" /usr/local/bin/python3',
        "      hash -r",
        "    else",
        "      dnf install -y python3 python3-pip",
        "    fi",
        "    dnf clean all",
        "  elif command -v pacman >/dev/null 2>&1; then",
        "    pacman -Sy --noconfirm --needed python python-pip",
        "    rm -rf /var/cache/pacman/pkg/*",
        "  elif command -v zypper >/dev/null 2>&1; then",
        f"    if {py312_check}; then",
        "      zypper --non-interactive install --no-recommends python3-pip",
        "    elif zypper --non-interactive install --no-recommends python312 python312-pip; then",
        '      ln -sf "$(command -v python3.12)" /usr/local/bin/python3',
        "      hash -r",
        "    else",
        "      zypper --non-interactive install --no-recommends python3 python3-pip",
        "    fi",
        "    zypper --non-interactive clean --all",
        "  else",
        '    echo "No supported package manager found to install Python 3.12+ and pip" >&2',
        "    exit 1",
        "  fi",
        "fi",
        'PIP_BREAK_FLAG=""',
        'if python3 -m pip install --help 2>/dev/null | grep -q -- "--break-system-packages"; then',
        '  PIP_BREAK_FLAG="--break-system-packages"',
        "fi",
        f"python3 -m pip install --no-cache-dir $PIP_BREAK_FLAG -r {requirements_expr}",
    ]


def _cache_scope_slug(scope: str, image: str, docker_platform: str) -> str:
    raw = f"{scope}-{docker_platform}-{image}".lower()
    return re.sub(r"[^a-z0-9._-]+", "-", raw).strip("-")[:120]


def _local_docker_builder() -> str:
    context = os.environ.get("DOCKER_CONTEXT", "").strip()
    if context:
        return context
    try:
        res = subprocess.run(
            ["docker", "context", "show"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return "default"
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    return "default"


def _prepare_cached_base_image(
    image: str,
    docker_platform: str,
    dependencies: list[str],
) -> Optional[str]:
    cache_scope = os.environ.get("NANOLAYER_DOCKER_CACHE_SCOPE", "").strip()
    if not cache_scope:
        return None

    bootstrap_lines = [
        "#!/bin/sh",
        "set -e",
        *_python_bootstrap_lines('"/tmp/nanolayer-bootstrap/requirements.txt"'),
    ]
    bootstrap_script = "\n".join(bootstrap_lines) + "\n"
    reqs_content = "\n".join(dependencies) + "\n"
    digest_payload = json.dumps(
        {
            "image": image,
            "platform": docker_platform,
            "deps": dependencies,
            "bootstrap": bootstrap_script,
        },
        sort_keys=True,
    ).encode("utf-8")
    tag_hash = hashlib.sha256(digest_payload).hexdigest()[:12]
    local_tag = f"nanolayer-ci-base:{tag_hash}"

    if local_tag in _PREPARED_BASE_IMAGES:
        return local_tag

    has_gha_cache = bool(os.environ.get("ACTIONS_RUNTIME_TOKEN")) and bool(
        os.environ.get("ACTIONS_CACHE_URL") or os.environ.get("ACTIONS_RESULTS_URL")
    )
    buildx_builder = os.environ.get("NANOLAYER_BUILDX_BUILDER", "").strip()
    slug = _cache_scope_slug(cache_scope, image, docker_platform)

    with tempfile.TemporaryDirectory() as ctx_dir:
        ctx_path = Path(ctx_dir)
        (ctx_path / "requirements.txt").write_bytes(reqs_content.encode("utf-8"))
        (ctx_path / "bootstrap.sh").write_bytes(bootstrap_script.encode("utf-8"))
        dockerfile = (
            f"FROM {image}\n"
            "COPY requirements.txt bootstrap.sh /tmp/nanolayer-bootstrap/\n"
            "RUN sh /tmp/nanolayer-bootstrap/bootstrap.sh && rm -rf /tmp/nanolayer-bootstrap\n"
        )
        (ctx_path / "Dockerfile").write_bytes(dockerfile.encode("utf-8"))

        cmd = [
            "docker",
            "buildx",
            "build",
        ]
        if buildx_builder:
            cmd.extend(["--builder", buildx_builder])
        cmd.extend(
            [
                "--platform",
                docker_platform,
                "--load",
                "-t",
                local_tag,
            ]
        )
        if has_gha_cache:
            cmd.extend(
                [
                    "--cache-from",
                    f"type=gha,scope={slug}",
                    "--cache-to",
                    f"type=gha,mode=max,scope={slug}",
                ]
            )
        cmd.append(str(ctx_path))

        print(" ".join(cmd), flush=True)
        res = subprocess.run(cmd, check=False)
        if res.returncode != 0 and has_gha_cache:
            fallback_cmd = [
                "docker",
                "buildx",
                "build",
                "--platform",
                docker_platform,
                "--load",
                "-t",
                local_tag,
                str(ctx_path),
            ]
            print(" ".join(fallback_cmd), flush=True)
            res = subprocess.run(fallback_cmd, check=False)

        if res.returncode != 0:
            return None

    _PREPARED_BASE_IMAGES.add(local_tag)
    return local_tag


def _generate_test_feature(
    output_dir: Path,
    feature_id: str,
    mounts: list[dict[str, str]],
    container_env: dict[str, str],
    setup_command: str,
    image: str,
    test_command: str,
    dependencies: Optional[list[str]] = None,
    feature_name: Optional[str] = None,
    feature_description: str = "",
) -> None:
    src_dir = output_dir / "src" / feature_id
    test_dir = output_dir / "test" / feature_id
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    feature_json = {
        "id": feature_id,
        "version": "0.0.0",
        "name": feature_name or feature_id,
        "description": feature_description,
        "mounts": mounts,
        "containerEnv": container_env,
    }
    (src_dir / "devcontainer-feature.json").write_text(
        json.dumps(feature_json, indent=4), encoding="utf-8"
    )

    install_lines = ["#!/bin/sh", "set -e"]
    if dependencies:
        (src_dir / "requirements.txt").write_text(
            "\n".join(dependencies) + "\n", encoding="utf-8"
        )
        install_lines.extend(_python_bootstrap_lines('"$(dirname "$0")/requirements.txt"'))
    if setup_command:
        install_lines.append(setup_command)
    _write_executable(src_dir / "install.sh", "\n".join(install_lines) + "\n")

    scenarios_json = {
        "test_": {
            "image": image,
            "updateRemoteUserUID": False,
            "features": {
                feature_id: {},
            },
        }
    }
    (test_dir / "scenarios.json").write_text(
        json.dumps(scenarios_json, indent=4), encoding="utf-8"
    )

    cleaned_cmd = test_command.replace("\r", "")
    test_sh = f"#!/bin/sh\nset -e\n{cleaned_cmd}\n"
    (test_dir / "test_.sh").write_bytes(test_sh.encode("utf-8"))


def execute_current_python_in_container(
    test_command: str,
    image: str,
    setup_command: str = "",
    remote_user: Optional[str] = None,
    docker_platform: str = "linux/amd64",
    nanolayer_version: Optional[str] = None,  # kept for call-site compatibility
) -> int:
    del nanolayer_version
    feature_id = "nanolayer-test-harness"
    current_test = os.environ.get("PYTEST_CURRENT_TEST", "")
    if current_test:
        current_test = current_test.rsplit(" (", 1)[0]
    feature_name = f"Nanolayer Integration Test ({image}, {docker_platform})"
    feature_description = (
        f"Runs {current_test}"
        if current_test
        else f"Integration test harness for {image} ({docker_platform})"
    )
    mounts: list[dict[str, str]] = []
    target_mounts_location = f"/mnt/{platform.node()}"

    needs_native_deps = _needs_native_deps(image, docker_platform)

    if not needs_native_deps:
        for global_site_package in site.getsitepackages():
            if os.path.exists(global_site_package):
                mounts.append(
                    {
                        "source": global_site_package,
                        "target": os.path.join(
                            target_mounts_location, global_site_package.strip("/")
                        ),
                        "type": "bind",
                    }
                )

        user_site_packages = site.getusersitepackages()
        if os.path.exists(user_site_packages):
            mounts.append(
                {
                    "source": user_site_packages,
                    "target": os.path.join(
                        target_mounts_location, user_site_packages.strip("/")
                    ),
                    "type": "bind",
                }
            )

    working_tree_dir = REPO_ROOT
    container_repo_dir = get_container_repo_dir()
    mounts.append(
        {
            "source": working_tree_dir,
            "target": container_repo_dir,
            "type": "bind",
        }
    )

    pythonpath_entries = [mount["target"] for mount in mounts]
    container_env = {
        "PYTHONPATH": ":".join(pythonpath_entries),
    }

    run_env = os.environ.copy()
    github_token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    host_token_file = Path(working_tree_dir, ".github_token")
    container_token_file = f"{container_repo_dir}/.github_token"
    if github_token:
        run_env["GITHUB_TOKEN"] = github_token
        host_token_file.write_text(github_token, encoding="utf-8")
        test_command = (
            f'if [ -f {container_token_file} ]; then export GITHUB_TOKEN="$(cat {container_token_file})"; fi && '
            f"{test_command}"
        )

    dependencies = (
        _load_runtime_dependencies(working_tree_dir) if needs_native_deps else None
    )
    effective_image = image
    if dependencies is not None:
        cached_image = _prepare_cached_base_image(
            image=image,
            docker_platform=docker_platform,
            dependencies=dependencies,
        )
        if cached_image is not None:
            effective_image = cached_image
            dependencies = None
            run_env["BUILDX_BUILDER"] = _local_docker_builder()

    try:
        with tempfile.TemporaryDirectory() as tempdir:
            generated_dir = Path(tempdir, "generated_feature")
            _generate_test_feature(
                output_dir=generated_dir,
                feature_id=feature_id,
                mounts=mounts,
                container_env=container_env,
                setup_command=setup_command,
                image=effective_image,
                test_command=test_command,
                dependencies=dependencies,
                feature_name=feature_name,
                feature_description=feature_description,
            )

            remote_user_cmd = (
                "" if remote_user is None else f"--remote-user {remote_user}"
            )

            full_run_cmd = (
                f"BUILDKIT_PROGRESS=plain DOCKER_DEFAULT_PLATFORM={docker_platform} "
                f"devcontainer features test -p {generated_dir.as_posix()} -f {feature_id} "
                f"--skip-autogenerated {remote_user_cmd}"
            )

            print(full_run_cmd, flush=True)

            response = subprocess.run(
                full_run_cmd,
                shell=True,
                env=run_env,
                check=False,
            )

            return response.returncode
    finally:
        host_token_file.unlink(missing_ok=True)


RESOURCE_DIR = os.path.join(os.path.dirname(__file__), "resources")
