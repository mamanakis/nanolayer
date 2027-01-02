---
name: maintain-targets-and-ci
description: Maintenance playbook for updating OS/Python targets (ci-targets.json & scripts/check_eol.py), GitHub Actions workflows, offline SHA-pin checks, Dependabot groups, and pyproject.toml dependencies without breaking static readiness guards.
---

# Repository Upkeep, Lifecycle Targets & CI Maintenance

Use this skill when updating Python versions, container base images, dependencies in `pyproject.toml`, or workflows under `.github/workflows/`.

## 1. OS & Python Lifecycle Management (`ci-targets.json` & `scripts/check_eol.py`)

`ci-targets.json` is the single source of truth for supported Python minor cycles and container base images used across CI and integration/smoke tests.

- **Monthly review**: `.github/workflows/lifecycle-watch.yaml` reports approaching EOL, unknown cycles, and declared image drift. It opens or updates one issue when needed and never writes branches. Verify available tags and review upgrades locally.
- **Manual dry-run or proactive upgrade**:
  ```bash
  # Dry-run report only
  python3 scripts/check_eol.py

  # Apply EOL-window upgrades (or add --upgrade-newer for newer active LTS/stable cycles)
  python3 scripts/check_eol.py --apply-upgrades

  # Offline drift check, then release preflight (also rejects unresolved EOL or unknown data)
  python3 scripts/check_eol.py --check-sync
  python3 scripts/check_eol.py --fail-on-eol
  ```
- **Adding or changing a container image manually**:
  - Update **both** `ci-targets.json` and every file listed in `sync_files`! `test_ci_targets_manifest_maintenance_guards_and_repo_override` in `tests/test_release_readiness.py` fails immediately if any `image` in `ci-targets.json` is missing from any of its `sync_files`, or if any Python cycle in `ci-targets.json` is missing from `.github/workflows/run-tests.yaml`.

---

## 2. Editing `.github/workflows/` Safely (`test_release_readiness.py` Guards)

`tests/test_release_readiness.py` statically inspects workflow files. Keep these invariants intact whenever modifying workflows:

1. **SHA-Pin All Third-Party Actions**:
   - Use a full 40-character SHA with a version comment. Grouped Dependabot owns Action updates; `test_release_readiness.py` verifies pins offline. No personal access token is required.
2. **Native CI coverage**:
   - Keep amd64 and arm64 integration coverage on PRs and manual runs; don't rerun the live matrix by default after merge. Keep one native GNU release-builder smoke on relevant PRs.
   - Keep at least one `linux/arm64` case in each of the two integration shards so neither collects zero tests.
3. **`release-binaries.yaml` Release Contract**:
   - Manual runs build and smoke-test but never publish; publishing requires a release-tag push.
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
