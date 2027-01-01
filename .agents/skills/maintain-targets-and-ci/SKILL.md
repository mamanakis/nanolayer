---
name: maintain-targets-and-ci
description: Maintenance playbook for updating OS/Python targets (ci-targets.json & scripts/check_eol.py), GitHub Actions workflows, SHA-pinning via pinact, Dependabot groups, and pyproject.toml dependencies without breaking static readiness guards.
---

# Repository Upkeep, Lifecycle Targets & CI Maintenance

Use this skill when updating Python versions, container base images, dependencies in `pyproject.toml`, or workflows under `.github/workflows/`.

## 1. OS & Python Lifecycle Management (`ci-targets.json` & `scripts/check_eol.py`)

`ci-targets.json` is the single source of truth for supported Python minor cycles and container base images used across CI and integration/smoke tests.

- **Automated monthly check**: `.github/workflows/lifecycle-watch.yaml` runs `scripts/check_eol.py --apply-upgrades` on the 1st of each month against the `endoflife.date` API.
  - Container targets within `warn_days_before_eol` (90 days) are bumped automatically in `ci-targets.json` and across every file listed in each target's `sync_files` array (preserving LF line endings).
  - Ubuntu upgrades honor `"lts_only": true`; Debian upgrades render `{codename_lower}` (e.g., `debian:bookworm-slim` -> `debian:trixie-slim`).
  - Python EOL warnings open/update a tracking issue rather than silently dropping a Python minor version.
- **Manual dry-run or proactive upgrade**:
  ```bash
  # Dry-run report only
  python3 scripts/check_eol.py

  # Apply EOL-window upgrades (or add --upgrade-newer for newer active LTS/stable cycles)
  python3 scripts/check_eol.py --apply-upgrades

  # Release/CI preflight gate: fail non-zero if any un-upgraded EOL target remains (per SUPPORT.md)
  python3 scripts/check_eol.py --fail-on-eol
  ```
- **Adding or changing a container image manually**:
  - Update **both** `ci-targets.json` and every file listed in `sync_files`! `test_ci_targets_manifest_maintenance_guards_and_repo_override` in `tests/test_release_readiness.py` fails immediately if any `image` in `ci-targets.json` is missing from any of its `sync_files`, or if any Python cycle in `ci-targets.json` is missing from `.github/workflows/run-tests.yaml`.

---

## 2. Editing `.github/workflows/` Safely (`test_release_readiness.py` Guards)

`tests/test_release_readiness.py` statically inspects workflow files. Keep these invariants intact whenever modifying workflows:

1. **SHA-Pin All Third-Party Actions (`pinact.yaml`)**:
   - Every external `uses:` step in `.github/workflows/*.yaml` must use a full 40-char commit SHA (e.g., `uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`).
   - Run `pinact run --check` (or `pinact run -u` to update) when editing workflows; PRs touching `.github/workflows/**` trigger the `check-pinned` job.
   - Pushing automated PRs that touch `.github/workflows/**` from scheduled jobs (`pinact.yaml`, `lifecycle-watch.yaml`) requires the `PINACT_TOKEN` repository secret. Both scheduled jobs honor the `ENABLE_SCHEDULED_MAINTENANCE` repository variable (`!= 'false'`).
2. **`run-tests.yaml` Exact Assertions**:
   - Never add `docker/setup-qemu-action`; ARM64 tests run natively on `ubuntu-24.04-arm` (`pytest_filter: "arm64"`) and AMD64 tests run on `ubuntu-latest` (`pytest_filter: "not arm64"`).
   - `test_run_tests_workflow_uses_native_arm64_and_caching` asserts the **exact count** of pip-cached `actions/setup-python` steps (`cache: "pip"` == `7` and `cache-dependency-path: "pyproject.toml"` == `7`). If you add or remove a Python job in `run-tests.yaml`, enable pip caching on it **and** update the count assertion in `tests/test_release_readiness.py` in the same commit.
   - Keep `tests/installers/{apk,apt_get}` and `tests/installers/gh_release` containing at least one `linux/arm64` test case so neither ARM64 matrix leg exits with 0 collected tests (pytest exit code 5).
3. **`release-binaries.yaml` Exact Assertions**:
   - Must trigger on `push.tags: ["v*"]` and `workflow_dispatch`, build all 4 `EXPECTED_RELEASE_TARGETS`, generate and verify `SHA256SUMS` (`sha256sum -c SHA256SUMS`), attest build provenance via `actions/attest-build-provenance` (`id-token: write`, `attestations: write`) before `softprops/action-gh-release`, and set `prerelease: ${{ contains(github.ref_name, '-') }}` and `generate_release_notes: true`.
   - Never create `.github/workflows/python-publish.yaml`.

---

## 3. Dependency & Security Gate Upkeep (`pyproject.toml` & `.github/dependabot.yml`)

1. **Keep Dev Dependency Lists Mirrored**:
   - `pyproject.toml` defines dev tooling in **both** `[project.optional-dependencies].dev` (for `pip install -e '.[dev]'`) and `[dependency-groups].dev` (PEP 735). Update version bounds in **both** tables together.
   - Keep `[project.optional-dependencies].binary` minimal (`pyinstaller` only) so `scripts/build_binary.sh` only bundles runtime dependencies into shipped binaries.
2. **Runtime Dependencies & Dependabot Grouping**:
   - Shipped runtime dependencies live in `[project].dependencies` (`pydantic`, `pydantic-settings`, `typer`, `natsort`).
   - If you add or remove a runtime package, update `.github/dependabot.yml` (`runtime-dependencies.patterns` and `dev-dependencies.exclude-patterns`) so Dependabot continues separating runtime PRs from dev-tooling PRs.
3. **Trivy Critical Vulnerability Gate**:
   - The `security-scan` job in `run-tests.yaml` installs `.` into a clean venv and fails CI (`--exit-code 1`) on any **CRITICAL** fixable advisory (`--severity CRITICAL --ignore-unfixed`) in shipped runtime dependencies. Bump the affected upper/lower bound in `[project].dependencies` promptly if Trivy flags a CVE.
4. **Always Re-run Readiness Tests After Maintenance Edits**:
   ```bash
   python3 -m pytest -v tests/test_release_readiness.py tests/utils/test_lifecycle_watch.py
   ```
