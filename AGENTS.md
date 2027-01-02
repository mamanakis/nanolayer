# AGENTS.md — Nanolayer Agent Guide

`nanolayer` is a Linux-focused Python 3.12+ CLI (`nanolayer install ...`, plus top-level `download`, `exec`, and `env-export` helpers) that keeps container image layers minimal by snapshotting/restoring package manager caches, purging temporary helper packages, and installing GitHub Release binaries or Dev Container Features within a single `RUN` layer.

## Skill Routing Table

Load the matching skill under `.agents/skills/` before starting specialized work:

| Task Domain | Skill Path | When to Use |
|---|---|---|
| **External Usage & Dockerfiles** | `.agents/skills/use-nanolayer-cli/SKILL.md` | Writing Dockerfiles or Dev Container Features that download/invoke `nanolayer`, copying starter templates under `docs/templates/`, selecting flags across the 10 `install` subcommands or `download`/`exec`/`env-export` helpers, or debugging `gh-release` resolution. |
| **Installer & Resolver Code** | `.agents/skills/develop-installers-and-resolvers/SKILL.md` | Modifying `nanolayer/installers/**`, `nanolayer/cli/{install,helpers}.py`, `LinuxInformationDesk`, `Invoker`, `OCIRegistry`, `user.py`, `shell_rc.py`, or `gh_release` resolvers/archives. |
| **Testing, Versioning & Releases** | `.agents/skills/verify-and-release/SKILL.md` | Running the 4-tier pytest suite, fixing `ruff`/`mypy` issues, building standalone PyInstaller binaries, or cutting `v*` prerelease/stable GitHub Releases. |
| **Upkeep, EOL & CI Maintenance** | `.agents/skills/maintain-targets-and-ci/SKILL.md` | Updating `ci-targets.json`, running `scripts/check_eol.py`, bumping dependencies in `pyproject.toml`, editing `.github/workflows/*.yaml`, or updating SHA-pinned GitHub Actions (`pinact`). |

---

## Repository Map

| Path | Purpose |
|---|---|
| `nanolayer/__main__.py` | Root Typer app (`install`, top-level helpers, `--version`, `--release-version`, PyInstaller traceback guard). |
| `nanolayer/cli/install.py` | CLI definitions for `pkg`, `apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`, `gh-release` (including rootless `--dry-run [--json]`), and `devcontainer-feature`. |
| `nanolayer/cli/helpers.py` | Top-level CLI helpers: `download` (verified atomic HTTPS download), `exec` (clean `UID`/`GID` privilege demotion + `--provision-user`), and `env-export` (idempotent shell profile & RC persistence). |
| `nanolayer/installers/` | Distro package installers (`pkg/`, `pkg_common.py`, `apt_common.py`, `apt`, `apt_get`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`), `gh_release/`, and `devcontainer_feature/`. |
| `nanolayer/utils/` | `invoker.py` (root-checked shell execution, `invoke_argv` privilege drop, retries), `linux_information_desk.py` (`/etc/os-release`, arch & target writeability probing), `user.py`, `shell_rc.py`, `http.py`, `github.py`, `oci_registry.py`, `settings.py`, `version.py`. |
| `docs/templates/` | Copy-ready Dev Container Feature starter templates (`gh-release`, `apt-packages`, `apt-get-packages`, `aptitude-packages`, `homebrew-package`, `npm-package`, `pipx-package`, `pipenv-package`, `uv-package`, `asdf-package`, `mise-package`, `sdkman-package`, `cargo-package`, `go-package`, `conda-package`) with canonical `library_scripts.sh`. |
| `scripts/build_binary.sh` | Containerized PyInstaller `--onefile` builder for `glibc` (`manylinux_2_28`) and `musl` (`alpine`) targets. |
| `scripts/check_eol.py` | Checks `ci-targets.json` against `endoflife.date` and syncs container image tags across workflows and tests. |
| `scripts/relocate_repo.py` | Relocates `OWN_REPO` and `UPSTREAM_LINEAGE` across metadata, docs, templates, and skills (`--status`, `--dry-run`, `--check`). |
| `scripts/sync_templates.py` | Syncs canonical `library_scripts.sh` byte-for-byte across all starter templates and enforces LF (`\n`) line endings (`--check`). |
| `ci-targets.json` | Canonical manifest of supported Python minor cycles (`3.12`–`3.14`) and container base images + `sync_files`. |
| `tests/` | 4-tier pytest suite (`helpers.py` `@devcontainers/cli` harness, `test_release_readiness.py`, `test_packaging.py`, `test_binary_smoke.py`, unit & integration tests). |
| `docs/architecture.md` | Deep-dive reference on internal architecture, resolver pipelines, and CI workflows. |
| `docs/downstream-migration-guide.md` | Copy-ready migration playbook and agent prompt for refactoring downstream Dev Container Feature repositories. |
| `docs/features-migration-plan.md` | Downstream `ghcr.io/` inventory analysis and Wave 0–3 plan migrating thin features to native `gh-release`/`pkg` and in-repo `:1` base features. |
| `docs/thin-features.md` | Playbook for updating single-tool thin features (`nanolayer_gh_release`, `nanolayer_install_pkg`, & `:1` ecosystem passthrough), paired with `docs/templates/thin-features/`. |

---

## Non-Negotiable Repository Invariants

`tests/test_release_readiness.py` and CI enforce strict guardrails—never violate these when proposing edits:

1. **GitHub Releases Only (No PyPI)**: `nanolayer` ships standalone Linux binaries (`x86_64` & `aarch64` across `gnu` & `musl`) + `SHA256SUMS` + SLSA build provenance attestations exclusively via `.github/workflows/release-binaries.yaml` (`mamanakis/nanolayer`). Never re-introduce `.github/workflows/python-publish.yaml`, `twine`, or `pypiserver`.
2. **LF Line Endings on Shell Scripts**: `scripts/build_binary.sh`, `.devcontainer/setup.sh`, and `docs/templates/*/*.sh` **must** retain LF (`\n`) line endings—even when edited on Windows. `scripts/check_eol.py` and `scripts/relocate_repo.py` write LF-normalized text for the same reason.
3. **SHA-Pinned GitHub Actions**: Every `uses:` reference in `.github/workflows/*.yaml` (except local `./` actions) must be pinned to a full 40-character commit SHA with a `# vX.Y.Z` trailing comment (the offline readiness tests enforce this on PRs).
4. **Target & Dependency Synchronization**:
   - Container tags in `ci-targets.json` must match every file listed in their `sync_files` array.
   - `[project.optional-dependencies].dev` and `[dependency-groups].dev` in `pyproject.toml` must stay aligned.
   - `mypy` type-checks against `python_version = "3.12"` and `platform = "linux"` (configured in `pyproject.toml`), even when invoked from Windows or macOS.
5. **Single-Layer Hygiene & Security**:
   - Reject empty package/PPA tokens and any package/PPA name starting with `-` (flag injection guard).
   - Always quote shell arguments with `shlex.quote` / `shlex.join`.
   - Never mask primary install exceptions with cleanup failures: attach secondary cleanup errors via `install_error.add_note(...)` when installation failed, or raise `ExceptionGroup` / cleanup error only when installation succeeded.
   - Never pass `GITHUB_TOKEN` or `GH_TOKEN` inline in logged shell command strings; pass secrets through `Invoker.invoke(..., envs=...)` or temporary unlinked files.

---

## Fast Verification Commands

Run these offline gates after any code, test, workflow, or config change:

### Linux / Devcontainer / macOS
```bash
python3 -m ruff check .
python3 -m mypy nanolayer tests scripts
python3 -m pytest -q -m "packaging or (not integration and not binary)" --tb=short
```

### Windows (`.venv`)
```cmd
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy nanolayer tests scripts
.venv\Scripts\python.exe -m pytest -q -m "packaging or (not integration and not binary)" --tb=short
```
