import json
import shutil
import subprocess
import tomllib
from pathlib import Path
from types import SimpleNamespace

import helpers
import pytest

from nanolayer.utils import version as version_mod
from scripts.relocate_repo import check_repository_lineage
from scripts.relocate_repo import main as relocate_repo_main

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_RELEASE_TARGETS = (
    "x86_64-unknown-linux-gnu",
    "x86_64-unknown-linux-musl",
    "aarch64-unknown-linux-gnu",
    "aarch64-unknown-linux-musl",
)


def test_pyproject_release_metadata_and_typed_marker() -> None:
    pyproject_path = REPO_ROOT / "pyproject.toml"
    with pyproject_path.open("rb") as f:
        data = tomllib.load(f)

    project = data["project"]
    assert project["name"] == "nanolayer"
    assert "version" in project["dynamic"]
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]
    assert project["requires-python"] == ">=3.12"
    assert project["scripts"]["nanolayer"] == "nanolayer.__main__:main"

    classifiers = set(project["classifiers"])
    for minor in ("3.12", "3.13", "3.14"):
        assert f"Programming Language :: Python :: {minor}" in classifiers

    assert (REPO_ROOT / "nanolayer" / "py.typed").is_file()
    pkg_data = data["tool"]["setuptools"]["package-data"]["nanolayer"]
    assert "py.typed" in pkg_data
    assert "setuptools_scm" in data["tool"]
    assert any(req.startswith("setuptools>=77") for req in data["build-system"]["requires"])
    assert any("setuptools-scm" in req for req in data["build-system"]["requires"])


def test_shell_scripts_preserve_lf_and_clean_tag_guards() -> None:
    for rel_path in ("scripts/build_binary.sh", ".devcontainer/setup.sh"):
        script_bytes = (REPO_ROOT / rel_path).read_bytes()
        assert b"\r\n" not in script_bytes, f"{rel_path} must keep LF line endings"

    build_script = (REPO_ROOT / "scripts" / "build_binary.sh").read_text(
        encoding="utf-8"
    )
    assert "--specpath build" in build_script
    assert "--hidden-import compression.zstd" in build_script
    assert 'if [ "$GITHUB_REF_TYPE" = "tag" ]; then' in build_script
    assert "*.dev*|*+*" in build_script


def test_release_binaries_workflow_handles_tags_and_checksums() -> None:
    publish_wf_path = REPO_ROOT / ".github" / "workflows" / "python-publish.yaml"
    assert not publish_wf_path.exists(), (
        "Legacy package publish workflow should not exist; releases are GitHub binaries only"
    )

    binaries_wf = (
        REPO_ROOT / ".github" / "workflows" / "release-binaries.yaml"
    ).read_text(encoding="utf-8")

    assert "push:" in binaries_wf
    assert '"v*"' in binaries_wf
    assert "workflow_dispatch:" in binaries_wf

    for target in EXPECTED_RELEASE_TARGETS:
        assert target in binaries_wf
    assert "SHA256SUMS" in binaries_wf
    assert "sha256sum -c SHA256SUMS" in binaries_wf
    assert "prerelease: ${{ contains(github.ref_name, '-') }}" in binaries_wf
    assert "generate_release_notes: true" in binaries_wf


def test_setuptools_scm_clean_and_prerelease_tag_versions(tmp_path: Path) -> None:
    setuptools_scm = pytest.importorskip("setuptools_scm")
    if shutil.which("git") is None:
        pytest.skip("git executable is required")

    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools>=70", "setuptools-scm>=8"]\n'
        'build-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "nanolayer"\ndynamic = ["version"]\n\n'
        "[tool.setuptools_scm]\n",
        encoding="utf-8",
    )

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init")
    git("config", "user.email", "release-test@example.com")
    git("config", "user.name", "Release Test")
    git("add", "pyproject.toml")
    git("commit", "-m", "initial")
    git("tag", "v0.0.0-rc1")

    rc_version = setuptools_scm.get_version(root=str(tmp_path))
    assert rc_version == "0.0.0rc1"

    (tmp_path / "README.md").write_text("# nanolayer\n", encoding="utf-8")
    git("add", "README.md")
    git("commit", "-m", "docs")
    git("tag", "v0.6.0")

    final_version = setuptools_scm.get_version(root=str(tmp_path))
    assert final_version == "0.6.0"

    (tmp_path / "README.md").write_text("# dirty\n", encoding="utf-8")
    dirty_version = setuptools_scm.get_version(root=str(tmp_path))
    assert "+" in dirty_version


def test_run_tests_workflow_uses_native_arm64_and_caching() -> None:
    run_tests_wf = (
        REPO_ROOT / ".github" / "workflows" / "run-tests.yaml"
    ).read_text(encoding="utf-8")

    assert "docker/setup-qemu-action" not in run_tests_wf
    assert 'runner: "ubuntu-24.04-arm"' in run_tests_wf
    assert 'runner: "ubuntu-latest"' in run_tests_wf
    assert 'pytest_filter: "arm64"' in run_tests_wf
    assert 'pytest_filter: "not arm64"' in run_tests_wf
    assert run_tests_wf.count('cache: "pip"') == 7
    assert run_tests_wf.count('cache-dependency-path: "pyproject.toml"') == 7
    assert "--severity CRITICAL --ignore-unfixed --exit-code 1" in run_tests_wf
    assert "uses: ./.gha-cache-export" in run_tests_wf
    assert "use: false" in run_tests_wf
    assert "NANOLAYER_DOCKER_CACHE_SCOPE" in run_tests_wf
    assert (
        "NANOLAYER_BUILDX_BUILDER: ${{ steps.buildx.outputs.name }}" in run_tests_wf
    )
    assert "'ci-targets.json'" in run_tests_wf
    assert "'.github/workflows/release-binaries.yaml'" in run_tests_wf

    # Both ARM64 matrix legs must have matching linux/arm64 integration cases.
    pkg_arm64_sources = [
        p.read_text(encoding="utf-8")
        for sub in ("apk", "apt_get")
        for p in (REPO_ROOT / "tests" / "installers" / sub).glob("test_*.py")
    ]
    gh_arm64_sources = [
        p.read_text(encoding="utf-8")
        for p in (REPO_ROOT / "tests" / "installers" / "gh_release").glob("test_*.py")
    ]
    assert any("linux/arm64" in src for src in pkg_arm64_sources)
    assert any("linux/arm64" in src for src in gh_arm64_sources)


def test_prepare_cached_base_image_uses_gha_cache_and_deduplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(helpers, "_PREPARED_BASE_IMAGES", set())
    monkeypatch.setenv("NANOLAYER_DOCKER_CACHE_SCOPE", "pkg-managers-amd64")
    monkeypatch.setenv("NANOLAYER_BUILDX_BUILDER", "builder-ci")
    monkeypatch.setenv("ACTIONS_RUNTIME_TOKEN", "secret-token")
    monkeypatch.setenv("ACTIONS_CACHE_URL", "https://cache.example.invalid/")

    commands: list[list[str]] = []

    def _fake_run(cmd: list[str], check: bool = False) -> SimpleNamespace:
        commands.append(cmd)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(helpers.subprocess, "run", _fake_run)

    first_tag = helpers._prepare_cached_base_image(
        "debian:bookworm-slim", "linux/amd64", ["pydantic>=2.0"]
    )
    second_tag = helpers._prepare_cached_base_image(
        "debian:bookworm-slim", "linux/amd64", ["pydantic>=2.0"]
    )

    assert first_tag is not None and first_tag.startswith("nanolayer-ci-base:")
    assert second_tag == first_tag
    assert len(commands) == 1
    assert "--builder" in commands[0]
    assert "builder-ci" in commands[0]
    assert "--cache-from" in commands[0]
    assert "--cache-to" in commands[0]
    assert any(arg.startswith("type=gha,scope=") for arg in commands[0])

    # Fallback without GHA cache flags when the cache backend errors once.
    monkeypatch.setattr(helpers, "_PREPARED_BASE_IMAGES", set())
    commands.clear()

    def _flaky_cache_run(cmd: list[str], check: bool = False) -> SimpleNamespace:
        commands.append(cmd)
        return SimpleNamespace(returncode=1 if "--cache-to" in cmd else 0)

    monkeypatch.setattr(helpers.subprocess, "run", _flaky_cache_run)
    recovered_tag = helpers._prepare_cached_base_image(
        "alpine:3.21", "linux/arm64", ["typer>=0.31.0"]
    )
    assert recovered_tag is not None
    assert len(commands) == 2
    assert "--cache-to" in commands[0]
    assert "--cache-to" not in commands[1]
    assert "--builder" not in commands[1]


def test_execute_current_python_in_container_uses_local_builder_for_cached_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setenv("BUILDX_BUILDER", "builder-container")
    monkeypatch.setattr(
        helpers,
        "_prepare_cached_base_image",
        lambda image, docker_platform, dependencies: "nanolayer-ci-base:deadbeefcafe",
    )
    monkeypatch.setattr(helpers, "_local_docker_builder", lambda: "default")

    captured_envs: list[dict[str, str]] = []

    def _fake_devcontainer_run(
        cmd: str,
        shell: bool = False,
        env: dict[str, str] | None = None,
        check: bool = False,
    ) -> SimpleNamespace:
        del cmd, shell, check
        if env is not None:
            captured_envs.append(env)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(helpers.subprocess, "run", _fake_devcontainer_run)

    rc = helpers.execute_current_python_in_container(
        test_command="which bash",
        image="python:3.14-alpine",
        docker_platform="linux/arm64",
    )
    assert rc == 0
    assert len(captured_envs) == 1
    assert captured_envs[0]["BUILDX_BUILDER"] == "default"


def test_ci_targets_manifest_maintenance_guards_and_repo_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest_path = REPO_ROOT / "ci-targets.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    run_tests_wf = (
        REPO_ROOT / ".github" / "workflows" / "run-tests.yaml"
    ).read_text(encoding="utf-8")
    for py_minor in manifest["python"]["cycles"]:
        assert f'"{py_minor}"' in run_tests_wf

    for name, cfg in manifest["containers"].items():
        image = cfg["image"]
        for rel_file in cfg["sync_files"]:
            content = (REPO_ROOT / rel_file).read_text(encoding="utf-8")
            assert image in content, f"{name} image {image!r} missing from {rel_file}"

    dependabot_cfg = (REPO_ROOT / ".github" / "dependabot.yml").read_text(
        encoding="utf-8"
    )
    assert "groups:" in dependabot_cfg
    assert "runtime-dependencies:" in dependabot_cfg
    assert "dev-dependencies:" in dependabot_cfg

    pinact_wf = (REPO_ROOT / ".github" / "workflows" / "pinact.yaml").read_text(
        encoding="utf-8"
    )
    lifecycle_wf = (
        REPO_ROOT / ".github" / "workflows" / "lifecycle-watch.yaml"
    ).read_text(encoding="utf-8")
    assert "ENABLE_SCHEDULED_MAINTENANCE" in pinact_wf
    assert "ENABLE_SCHEDULED_MAINTENANCE" in lifecycle_wf

    monkeypatch.delenv("NANOLAYER_REPO", raising=False)
    assert version_mod.resolve_own_repo() == version_mod.OWN_REPO

    seen_repos: list[str] = []

    def _fake_tags(repo: str) -> list[str]:
        seen_repos.append(repo)
        return ["v1.0.0"]

    monkeypatch.setenv("NANOLAYER_REPO", "devcontainers-extra/nanolayer")
    monkeypatch.setattr(version_mod, "_resolve_package_version", lambda pkg: "1.0.0")
    monkeypatch.setattr(version_mod, "_get_github_tags", _fake_tags)
    assert version_mod.resolve_own_repo() == "devcontainers-extra/nanolayer"
    assert version_mod.resolve_own_release_version() == "v1.0.0"
    assert seen_repos == ["devcontainers-extra/nanolayer"]


def test_own_repo_and_upstream_lineage_consistency() -> None:
    assert "/" in version_mod.OWN_REPO
    assert version_mod.OWN_REPO not in version_mod.UPSTREAM_LINEAGE
    assert len(version_mod.UPSTREAM_LINEAGE) >= 1

    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        urls = tomllib.load(f)["project"]["urls"]

    assert urls["Homepage"] == f"https://github.com/{version_mod.OWN_REPO}"
    assert urls["Repository"] == f"https://github.com/{version_mod.OWN_REPO}"
    assert urls["Issues"] == f"https://github.com/{version_mod.OWN_REPO}/issues"
    assert (
        urls["Upstream"]
        == f"https://github.com/{version_mod.UPSTREAM_LINEAGE[-1]}"
    )

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"https://github.com/{version_mod.OWN_REPO}/releases" in readme
    for upstream_slug in version_mod.UPSTREAM_LINEAGE:
        assert f"https://github.com/{upstream_slug}" in readme

    issue_config = (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(
        encoding="utf-8"
    )
    assert (
        f"https://github.com/{version_mod.OWN_REPO}/security/advisories/new"
        in issue_config
    )

    assert check_repository_lineage(repo_root=REPO_ROOT) == ()
    assert relocate_repo_main(["--check", "--root", str(REPO_ROOT)]) == 0
