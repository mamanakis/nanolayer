import ast
import json
import logging
import re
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
from scripts.sync_templates import main as sync_templates_main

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

    deps = project["dependencies"]
    expected_major_caps = {
        "pydantic": "<3.0.0",
        "pydantic-settings": "<3.0.0",
        "typer": "<1.0.0",
        "natsort": "<9.0.0",
    }
    for pkg_name, upper_cap in expected_major_caps.items():
        matching = [
            d
            for d in deps
            if d.startswith(f"{pkg_name}>=")
        ]
        assert len(matching) == 1 and upper_cap in matching[0], (
            f"{pkg_name} must retain major-version upper bound {upper_cap!r}: {deps}"
        )

    assert project["optional-dependencies"]["dev"] == data["dependency-groups"]["dev"]
    assert (REPO_ROOT / "SUPPORT.md").is_file()
    if shutil.which("git") is not None and (REPO_ROOT / ".git").exists():
        tracked_lock = subprocess.run(
            ["git", "ls-files", "uv.lock"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        assert tracked_lock == "", "uv.lock must not be tracked in Git"

    assert (REPO_ROOT / "nanolayer" / "py.typed").is_file()
    pkg_data = data["tool"]["setuptools"]["package-data"]["nanolayer"]
    assert "py.typed" in pkg_data
    assert "setuptools_scm" in data["tool"]
    assert any(req.startswith("setuptools>=77") for req in data["build-system"]["requires"])
    assert any("setuptools-scm" in req for req in data["build-system"]["requires"])


def test_shell_scripts_preserve_lf_and_clean_tag_guards() -> None:
    template_scripts = sorted(
        (REPO_ROOT / "docs" / "templates").glob("devcontainer-feature-*/*.sh")
    )
    thin_scripts = sorted(
        (REPO_ROOT / "docs" / "templates" / "thin-features").glob("*/*.sh")
    )
    assert len(template_scripts) >= 30
    assert len(thin_scripts) >= 16
    for script_path in (
        REPO_ROOT / "scripts" / "build_binary.sh",
        REPO_ROOT / ".devcontainer" / "setup.sh",
        *template_scripts,
        *thin_scripts,
    ):
        rel_path = script_path.relative_to(REPO_ROOT).as_posix()
        script_bytes = script_path.read_bytes()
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
    assert "id-token: write" in binaries_wf
    assert "attestations: write" in binaries_wf
    assert "actions/attest-build-provenance@" in binaries_wf
    assert binaries_wf.index(
        "actions/attest-build-provenance@"
    ) < binaries_wf.index("softprops/action-gh-release@")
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


def test_agents_md_and_skills_frontmatter_and_workflow_sync() -> None:
    agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    core_skills = (
        "use-nanolayer-cli",
        "develop-installers-and-resolvers",
        "verify-and-release",
        "maintain-targets-and-ci",
    )
    for skill_name in core_skills:
        rel_skill = f".agents/skills/{skill_name}/SKILL.md"
        assert rel_skill in agents_md
        assert (REPO_ROOT / rel_skill).is_file()

    skill_files = sorted((REPO_ROOT / ".agents" / "skills").glob("*/SKILL.md"))
    assert len(skill_files) >= 4
    frontmatter_re = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
    combined_skills_text = ""
    for skill_path in skill_files:
        text = skill_path.read_text(encoding="utf-8")
        combined_skills_text += "\n" + text
        match = frontmatter_re.match(text)
        assert match is not None, f"{skill_path} missing YAML frontmatter"
        fm_lines = {
            line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip()
            for line in match.group(1).splitlines()
            if ":" in line
        }
        assert fm_lines.get("name") == skill_path.parent.name
        assert fm_lines.get("description")

    # Verify CLI subcommands in nanolayer/cli/install.py stay synced with skills & architecture docs.
    install_tree = ast.parse(
        (REPO_ROOT / "nanolayer" / "cli" / "install.py").read_text(encoding="utf-8")
    )
    subcommands: set[str] = set()
    for node in ast.walk(install_tree):
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr == "command"
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                    and isinstance(dec.args[0].value, str)
                ):
                    subcommands.add(dec.args[0].value)

    assert len(subcommands) == 10
    cli_skill_text = (
        REPO_ROOT / ".agents" / "skills" / "use-nanolayer-cli" / "SKILL.md"
    ).read_text(encoding="utf-8")
    arch_text = (REPO_ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    for subcmd in subcommands:
        assert f"`{subcmd}`" in cli_skill_text, f"{subcmd} missing from use-nanolayer-cli"
        assert f"`{subcmd}`" in arch_text, f"{subcmd} missing from docs/architecture.md"

    # Verify all workflows are documented and SHA-pinned.
    pinned_uses_re = re.compile(
        r"^\s*-?\s*uses:\s*(?!\./)([^\s@]+)@([0-9a-f]{40})\s+#\s+\S+",
    )
    for wf_path in sorted((REPO_ROOT / ".github" / "workflows").glob("*.yaml")):
        wf_name = wf_path.name
        assert wf_name in combined_skills_text, f"{wf_name} missing from .agents/skills/"
        assert wf_name in arch_text, f"{wf_name} missing from docs/architecture.md"
        for line in wf_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("uses:") or stripped.startswith("- uses:"):
                target = stripped.split("uses:", 1)[1].strip()
                if target.startswith("./"):
                    continue
                assert pinned_uses_re.match(line) is not None, (
                    f"Unpinned GitHub Action in {wf_name}: {line!r}"
                )


def test_maintaining_changelog_and_nl_workaround_ledger() -> None:
    maintaining = (REPO_ROOT / "MAINTAINING.md").read_text(encoding="utf-8")
    assert "```mermaid" in maintaining
    for token in (
        "ci-targets.json",
        "scripts/check_eol.py",
        "scripts/relocate_repo.py",
        "PINACT_TOKEN",
        "ENABLE_SCHEDULED_MAINTENANCE",
        "run-tests.yaml",
        "release-binaries.yaml",
        "lifecycle-watch.yaml",
        "pinact.yaml",
    ):
        assert token in maintaining, f"{token} missing from MAINTAINING.md"

    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    cli_skill = (
        REPO_ROOT / ".agents" / "skills" / "use-nanolayer-cli" / "SKILL.md"
    ).read_text(encoding="utf-8")
    for doc_name, doc_text in (
        ("CHANGELOG.md", changelog),
        ("use-nanolayer-cli/SKILL.md", cli_skill),
    ):
        assert "fixed_in_nanolayer" in doc_text, (
            f"fixed_in_nanolayer missing from {doc_name}"
        )
        for workaround_id in (
            "NL-ARCH-X86",
            "NL-LIBC-MUSL",
            "NL-COMPACT-ARCH",
            "NL-BUILD-DEPS",
        ):
            assert workaround_id in doc_text, (
                f"{workaround_id} missing from {doc_name}"
            )
        assert "--clean-ppas" in doc_text
        assert "--preserve-apt-list" in doc_text


def test_devcontainer_feature_template_is_valid_and_synced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pytest.importorskip("pydantic")
    from nanolayer.installers.devcontainer_feature.models.devcontainer_feature import (
        Feature,
    )

    templates_root = REPO_ROOT / "docs" / "templates"
    canonical_lib_bytes = (
        templates_root / "devcontainer-feature-gh-release" / "library_scripts.sh"
    ).read_bytes()

    assert sync_templates_main(["--check", "--root", str(REPO_ROOT)]) == 0

    expected_templates = (
        ("devcontainer-feature-gh-release", "gh-release", "repo", "install gh-release"),
        ("devcontainer-feature-apt-packages", "apt-packages", "packages", "install apt"),
        (
            "devcontainer-feature-apt-get-packages",
            "apt-get-packages",
            "packages",
            "install apt-get",
        ),
        (
            "devcontainer-feature-aptitude-packages",
            "aptitude-packages",
            "packages",
            "install aptitude",
        ),
        (
            "devcontainer-feature-homebrew-package",
            "homebrew-package",
            "package",
            "brew cleanup --prune=all",
        ),
        ("devcontainer-feature-npm-package", "npm-package", "package", "npm install -g"),
        ("devcontainer-feature-pipx-package", "pipx-package", "package", "PIPX_HOME"),
        (
            "devcontainer-feature-pipenv-package",
            "pipenv-package",
            "package",
            "PIP_NO_CACHE_DIR",
        ),
        ("devcontainer-feature-asdf-package", "asdf-package", "plugin", "asdf-vm/asdf"),
        (
            "devcontainer-feature-sdkman-package",
            "sdkman-package",
            "candidate",
            "sdkman-init.sh",
        ),
        ("devcontainer-feature-uv-package", "uv-package", "package", "astral-sh/uv"),
        ("devcontainer-feature-mise-package", "mise-package", "tool", "jdx/mise"),
        (
            "devcontainer-feature-cargo-package",
            "cargo-package",
            "package",
            "cargo install",
        ),
        ("devcontainer-feature-go-package", "go-package", "package", "go install"),
        (
            "devcontainer-feature-conda-package",
            "conda-package",
            "package",
            "conda-forge/miniforge",
        ),
    )

    for folder_name, expected_id, required_opt, install_marker in expected_templates:
        template_dir = templates_root / folder_name
        feature_json_path = template_dir / "devcontainer-feature.json"
        install_sh_path = template_dir / "install.sh"
        lib_sh_path = template_dir / "library_scripts.sh"
        readme_path = template_dir / "README.md"

        for path in (feature_json_path, install_sh_path, lib_sh_path, readme_path):
            assert path.is_file(), f"Missing starter template file: {path}"

        payload = json.loads(feature_json_path.read_text(encoding="utf-8"))
        with caplog.at_level(logging.WARNING):
            feature_meta = Feature.model_validate(payload)
        assert caplog.records == []
        assert feature_meta.id == expected_id
        assert feature_meta.options is not None and required_opt in feature_meta.options

        assert lib_sh_path.read_bytes() == canonical_lib_bytes, (
            f"{lib_sh_path} drifted from canonical library_scripts.sh"
        )
        lib_text = lib_sh_path.read_text(encoding="utf-8")
        assert f"NANOLAYER_REPO:-{version_mod.OWN_REPO}" in lib_text
        assert "ensure_nanolayer()" in lib_text

        install_text = install_sh_path.read_text(encoding="utf-8")
        assert "ensure_nanolayer" in install_text
        assert install_marker in install_text

    brew_install_text = (
        templates_root / "devcontainer-feature-homebrew-package" / "install.sh"
    ).read_text(encoding="utf-8")
    assert "nanolayer_exec" in brew_install_text
    assert "nanolayer_env_export" in brew_install_text
    assert "HOMEBREW_NO_AUTO_UPDATE=1" in brew_install_text

    sdkman_json = json.loads(
        (
            templates_root
            / "devcontainer-feature-sdkman-package"
            / "devcontainer-feature.json"
        ).read_text(encoding="utf-8")
    )
    assert "jdkVersion" in sdkman_json["options"]
    sdkman_install_text = (
        templates_root / "devcontainer-feature-sdkman-package" / "install.sh"
    ).read_text(encoding="utf-8")
    assert "JDK_VERSION" in sdkman_install_text

    assert (REPO_ROOT / "docs" / "thin-features.md").is_file()
    assert (REPO_ROOT / "docs" / "features-migration-plan.md").is_file()
    expected_thin_templates = (
        ("grype", "version", "nanolayer_gh_release"),
        ("worktrunk", "version", "nanolayer_gh_release"),
        ("xmrig", "version", "nanolayer_gh_release"),
        ("yamllint", "injections", "nanolayer_devcontainer_feature"),
        ("renovate-cli", "ignoreScripts", "nanolayer_devcontainer_feature"),
        ("maven", "jdkVersion", "sdkman-package:1"),
        ("elixir", "extraPackages", "asdf-package:1"),
        ("netcat", "version", "nanolayer_install_pkg"),
    )
    for thin_id, required_opt, install_marker in expected_thin_templates:
        thin_dir = templates_root / "thin-features" / thin_id
        feature_json_path = thin_dir / "devcontainer-feature.json"
        install_sh_path = thin_dir / "install.sh"
        lib_sh_path = thin_dir / "library_scripts.sh"
        readme_path = thin_dir / "README.md"

        for path in (feature_json_path, install_sh_path, lib_sh_path, readme_path):
            assert path.is_file(), f"Missing thin template file: {path}"

        payload = json.loads(feature_json_path.read_text(encoding="utf-8"))
        with caplog.at_level(logging.WARNING):
            feature_meta = Feature.model_validate(payload)
        assert caplog.records == []
        assert feature_meta.id == thin_id
        assert feature_meta.options is not None and required_opt in feature_meta.options
        assert lib_sh_path.read_bytes() == canonical_lib_bytes

        install_text = install_sh_path.read_text(encoding="utf-8")
        assert "ensure_nanolayer" in install_text
        assert install_marker in install_text
