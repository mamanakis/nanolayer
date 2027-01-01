---
name: verify-and-release
description: Procedures for running nanolayer's 4-tier test suite, static analysis, standalone PyInstaller binary builds, and tag-driven GitHub Release versioning.
---

# Verification, Testing & Release Workflow

Use this skill when validating code changes, debugging test failures, building standalone binaries, or preparing a `v*` release tag.

## 1. Static Analysis & Formatting Gates

Always run `ruff` and `mypy` before running tests:

```bash
# Linux / Devcontainer
python3 -m ruff check .
python3 -m mypy nanolayer tests scripts

# Windows (.venv)
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy nanolayer tests scripts
```

- **Ruff config (`pyproject.toml`)**: `target-version = "py312"`, `line-length = 100`, rules `["E", "F", "I", "B"]` (ignoring `E501`, `B008`, `B905`).
- **Mypy config (`pyproject.toml`)**: `python_version = "3.12"`, `platform = "linux"`, `check_untyped_defs = true`, `warn_unused_ignores = true`. Always annotate new functions and test helpers.

---

## 2. Four-Tier Pytest Strategy

Pytest markers in `pyproject.toml` partition tests by runtime requirements:

| Tier | Command | Requires Docker? | Requires Network? | What It Validates |
|---|---|---|---|---|
| **Tier 1: Offline Unit & Readiness** | `pytest -m "not (integration or packaging or binary)"` | No | No | All CLI, resolver, OS-detection, HTTP/OCI, rollback unit tests, plus `tests/test_release_readiness.py` repo/workflow invariants. |
| **Tier 2: Offline Wheel & CLI Packaging** | `pytest -m packaging -v tests/test_packaging.py` | No | No | `python -m build --wheel --no-isolation`, `LICENSE` & `nanolayer/py.typed` bundling, offline `venv` install (`--no-index --no-deps`), `nanolayer --version`, and `0.0.0rc1` prerelease wheel versioning. |
| **Tier 3: Live & Container Integration** | `pytest -m integration -v <target>` | Yes (for `tests/installers/**`) | Yes | Live OCI/GitHub checks (`tests/utils`) and real container installs via `@devcontainers/cli` (`tests/helpers.py`) across `linux/amd64` and `linux/arm64`. |
| **Tier 4: Standalone Binary Smoke** | `pytest -m binary -s -v tests/test_binary_smoke.py` | Yes | Yes | Mounts the frozen PyInstaller binary read-only into a bare container (`debian`, `ubuntu`, `alpine`, etc.) and exercises `--version`, distro package install, `gh-release` (`upx/upx`), and `devcontainer-feature`. |

### Running Targeted Integration Checks (Linux + Docker + `@devcontainers/cli`)
Export `GITHUB_TOKEN` when running Tier 3/4 locally to avoid GitHub API rate limits:
```bash
python3 -m pytest -m integration -v tests/utils
python3 -m pytest -m integration -v tests/installers/apk -k "amd64"
python3 -m pytest -m integration -v tests/installers/gh_release -k "not arm64"
```

---

## 3. Building & Smoke-Testing Standalone Binaries Locally

`scripts/build_binary.sh` builds a `--onefile` PyInstaller binary inside Docker:

```bash
CONTAINER_IMAGE=python:3.14-slim-bookworm BINARY_NAME=nanolayer bash scripts/build_binary.sh
NANOLAYER_BINARY="$PWD/dist/nanolayer" python3 -m pytest -m binary -s -v tests/test_binary_smoke.py
```

Key build details in `scripts/build_binary.sh` (guarded by `tests/test_release_readiness.py`):
- Uses `quay.io/pypa/manylinux_2_28_{x86_64,aarch64}` (with `uv`-managed Python 3.14) in CI for broad `glibc` compatibility, and `python:3.14-alpine` for `musl`.
- Installs `"${whl}[binary]"` so dev-only packages never bloat the binary, and passes `--hidden-import compression.zstd` and `--specpath build`.
- Enforces LF (`\n`) line endings—never save `scripts/build_binary.sh` or `.devcontainer/setup.sh` with `CRLF` (`\r\n`).

---

## 4. Versioning & Cutting Releases (GitHub Releases Only)

`nanolayer` uses **dynamic Git tag versioning** via `setuptools-scm` (`[tool.setuptools_scm]` in `pyproject.toml`)—there is **no hardcoded version string** to bump in source files, and **no PyPI upload step**.

| Release Type | Git Tag Format | Resolved PEP 440 Version | GitHub Release Behavior |
|---|---|---|---|
| **Release Candidate / Prerelease** | `v0.6.0-rc1` (contains `-`) | `0.6.0rc1` | Published automatically as a GitHub **Pre-release** (`prerelease: true`). |
| **Stable Release** | `v0.6.0` (no `-`) | `0.6.0` | Published automatically as the **Latest** GitHub Release (`prerelease: false`). |

### Release Checklist
1. Confirm `main` is green across `.github/workflows/run-tests.yaml` (`lint-and-typecheck`, `security-scan`, `unit-tests`, `packaging-test`, `run-tests`, `registry-integration`, `binary-smoke-test`) and working tree is clean (`git status`).
2. Tag the clean commit on `main` and push the tag:
   ```bash
   git checkout main && git pull --ff-only
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
3. `.github/workflows/release-binaries.yaml` automatically:
   - Builds all 4 native targets (`x86_64-unknown-linux-gnu`, `x86_64-unknown-linux-musl`, `aarch64-unknown-linux-gnu`, `aarch64-unknown-linux-musl`) and aborts if `--version` contains `.dev` or `+`.
   - Runs bare-container smoke tests on all 4 archives (`ubuntu:24.04`, `debian:bookworm-slim`, `alpine:3.21` x2).
   - Generates and verifies `SHA256SUMS`, signs build provenance attestations (`actions/attest-build-provenance`) over `dist/*.tgz` and `dist/SHA256SUMS`, and publishes the 4 `.tgz` archives + `SHA256SUMS` via `softprops/action-gh-release`.
4. If rehearsing with a temporary RC tag (e.g., `v0.0.0-rc1`), clean it up afterward with:
   ```bash
   gh release delete v0.0.0-rc1 --yes --cleanup-tag && git tag -d v0.0.0-rc1
   ```
