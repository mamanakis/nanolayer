# Nanolayer `v1.0.0` Release Roadmap & Checklist

Core repository modernization is complete—including full distro parity (`apt`, `apk`/Wolfi, `dnf`, `pacman`, `zypper`), `.zst`/`.xz` archive and SHA-256 digest support, native ARM64 CI with Buildx layer caching, offline wheel packaging tests (with PyPI publishing removed), `NANOLAYER_REPO` override support, `ci-targets.json` + `lifecycle-watch.yaml` EOL automation, grouped Dependabot updates, the Trivy `CRITICAL` runtime-dependency gate, release `SHA256SUMS`, and `AGENTS.md` + `.agents/skills/` playbooks.

The checklist below tracks only the remaining work required to ship **`v1.0.0`**.

---

## 0. User of repo name in repo
- [ ] Make use of the repo name in the repo by env variable or other tags with a build release serach replace preprocessor to make the repo clonable.

## 1. Phase 1: Drift-Proof Installer Ergonomics

Eliminate brittle shell conditionals in downstream Dockerfiles and Dev Container Features when Linux distributions rename packages or ship unrecognized derivative IDs:

- [ ] **Support `|` fallback package candidates (`pkgA|pkgB`)**:
  - Parse `|`-delimited candidate tokens across distro installers (`apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`) while preserving leading-`-` flag-injection validation on every alternative.
  - Resolve and install the first available candidate per package manager (for example `netcat-openbsd|netcat` or `gpg|gnupg2`), failing clearly only when none of the candidates exist.
  - Add offline unit tests for candidate probing/quoting and Update `.agents/skills/use-nanolayer-cli/SKILL.md` + `README.md` with fallback syntax examples.
- [ ] **Add `PATH`-based fallback for unrecognized Linux derivatives**:
  - Keep `/etc/os-release` (`ID` and `ID_LIKE`) primary in `LinuxInformationDesk` and installer guards, and fall back with a logged warning to probing available package manager binaries in `PATH` (`apt-get`, `apk`, `dnf`/`dnf5`/`microdnf`/`tdnf`/`yum`, `pacman`, `zypper`) when `get_release_id(id_like=True)` returns `None`.
  - Add unit coverage in `tests/utils/test_os_parity.py` verifying unknown derivative `/etc/os-release` files degrade gracefully instead of raising `AssertionError`.
- [ ] **Pass native retry flags on RPM package managers**:
  - Complement `Invoker.invoke_with_transient_retry` and APT's ephemeral `99nanolayer-retries` by passing `--setopt=retries=<N>` (honoring `NANOLAYER_NETWORK_RETRIES`) on `dnf`, `dnf5`, and `microdnf` commands, and update `tests/installers/dnf/test_dnf_unit.py`.

---

## 2. Phase 2: Supply-Chain Provenance & Pre-`v1.0.0` Guardrails

Harden release verifiability and lock down public CLI/packaging contracts before tagging `v1.0.0`:

- [ ] **Add GitHub build provenance attestations to `release-binaries.yaml`**:
  - Add `actions/attest-build-provenance` (SHA-pinned via `pinact`, with `id-token: write` and `attestations: write` job permissions) in `publish-release` over `dist/*.tgz` and `dist/SHA256SUMS` prior to `softprops/action-gh-release`.
  - Update `tests/test_release_readiness.py` to guard the provenance step and permissions.
- [ ] **Add static readiness assertions for `AGENTS.md` and `.agents/skills/`**:
  - Extend `tests/test_release_readiness.py` to verify `AGENTS.md` and all four `.agents/skills/*/SKILL.md` files exist, carry valid frontmatter, and stay synchronized with `nanolayer/cli/install.py` subcommands and workflow names.
- [ ] **Audit dependency bounds and working-tree hygiene**:
  - Confirm `[project.dependencies]` upper bounds in `pyproject.toml` remain at major-version boundaries (`<3.0.0`, `<1.0.0`, `<9.0.0`) so downstream editable/source users do not hit minor-version solver conflicts.
  - Ensure no stale `uv.lock` or build artifacts are tracked in Git (`git status --ignored`).
- [ ] **Freeze CLI subcommand and option names for `v1.0.0` compatibility**:
  - Audit `nanolayer/cli/install.py` flags (`--clean-ppas`, `--clean-cache`, `--preserve-apt-list`, `--preserve-apk-cache`, `--preserve-sync-db`, `--prerelease`, `--option`, `--env`, `--remote-user`, etc.) so `v1.0.0` acts as a drop-in binary replacement for existing Dev Container Features.

---

## 3. Phase 3: Maintainer Guide & Release Changelog

Provide concise handoff documentation for long-term repository operation and release history:

- [ ] **Author `MAINTAINING.md` ("How This Repo Runs Itself")**:
  - Document automated monthly EOL checks (`ci-targets.json` + `scripts/check_eol.py` + `lifecycle-watch.yaml`), SHA-pinning (`pinact.yaml` + `PINACT_TOKEN`), fork-friendly schedule toggling (`ENABLE_SCHEDULED_MAINTENANCE`), grouped Dependabot PRs, the Trivy `CRITICAL` runtime-dependency gate, and `v*` tag releases.
- [ ] **Author `CHANGELOG.md` for `v1.0.0`**:
  - Summarize multi-distro support (`apt`/`apt-get`/`aptitude`, `apk`/Wolfi, `dnf`, `pacman`, `zypper`), `gh-release` (`sha256:` digest verification, `.zst`/`.xz` decompression, strict `musl`/arch filtering), `devcontainer-feature` (multi-arch OCI indexes, attestation-layer filtering, secret-safe token forwarding), standalone GNU/musl binaries + `SHA256SUMS`, removal of PyPI publishing, and portable `.agents/skills/` playbooks.

---

## 4. Phase 4: `v1.0.0` Rehearsal & Final Release Cut

- [ ] **Verify full cloud CI suite on `main`**:
  - Trigger `.github/workflows/run-tests.yaml` (`stage=all`) on `main` and confirm `lint-and-typecheck`, `security-scan`, `unit-tests` (`3.12`–`3.14`), `packaging-test`, native `amd64`/`arm64` `run-tests`, `registry-integration`, and `binary-smoke-test` all pass cleanly.
- [ ] **Run `v1.0.0-rc1` release rehearsal**:
  - Tag and push `v1.0.0-rc1`, verify `release-binaries.yaml` builds all 4 GNU/musl `.tgz` archives with clean `1.0.0rc1` version output, passes all 4 bare-container smoke tests, generates `SHA256SUMS` + provenance attestations, and publishes a GitHub **Pre-release**.
  - Delete the rehearsal release and tag once verified: `gh release delete v1.0.0-rc1 --yes --cleanup-tag && git tag -d v1.0.0-rc1`.
- [ ] **Cut and verify `v1.0.0`**:
  - Tag `v1.0.0` on clean `main` (`git tag v1.0.0 && git push origin v1.0.0`), confirm the **Latest** GitHub Release publishes all 4 `.tgz` binaries + `SHA256SUMS`, and smoke-test the live release download + `sha256sum -c` snippet from `README.md`.

---

## 5. Quick CI Triage Notes

- **Skipped jobs on PRs**: `dorny/paths-filter` in `run-tests.yaml` skips heavy jobs when only `.md` documentation files change; use `gh workflow run run-tests.yaml -f stage=all` to force a full run.
- **GitHub API `403`/`429` rate limits**: Ensure `GITHUB_TOKEN` (or `GH_TOKEN`) is exported when running `-m integration` or `-m binary` locally.
- **Transient distro mirror `5xx` errors**: `Invoker.invoke_with_transient_retry` and APT's `99nanolayer-retries` retry automatically; re-run isolated CI stages via `gh workflow run run-tests.yaml -f stage=integration`.

---

## 6. Local / Devcontainer Verification Reference

### Stage 0: Fast Setup, Static Gates & EOL Dry-Run (Seconds, No Docker)
1. In a Python 3.12+ environment (or `.devcontainer`), install editable dev dependencies:
   ```bash
   python -m pip install -e ".[dev]"
   ```
2. Run lint, type-checking, and an optional EOL manifest dry-run:
   ```bash
   python -m ruff check .
   python -m mypy nanolayer tests scripts
   python scripts/check_eol.py
   ```

### Stage 1: Full Offline Unit Test Suite (Seconds, No Docker)
Verify all mocked/offline logic (`cli`, `apt` rollback, `gh_release` resolvers, `oci_registry`, `http`, `archive`):
```bash
python -m pytest -m "not (integration or packaging or binary)" -v
```

### Stage 2: Offline Wheel & CLI Sanity Check (Seconds, No Docker)
Verify offline wheel build, bundled metadata, and CLI entry point installation:
```bash
python -m pytest -m packaging -v tests/test_packaging.py
```

### Stage 3: Incremental Live Integration Bring-Up (One Package at a Time)
Requires Docker + `@devcontainers/cli` (and `GITHUB_TOKEN` recommended to avoid GitHub API rate limits). Start with the smallest `amd64` container and add one installer at a time:

1. **`apk` (fastest — Alpine `amd64` first, then `arm64`)**:
   ```bash
   python -m pytest -m integration -v tests/installers/apk -k "amd64"
   python -m pytest -m integration -v tests/installers/apk -k "arm64"
   ```
2. **`apt` (single Debian `amd64` container)**:
   ```bash
   python -m pytest -m integration -v tests/installers/apt
   ```
3. **`apt_get` (Debian `amd64` → Ubuntu PPA → Debian `arm64` → rollback)**:
   ```bash
   python -m pytest -m integration -v tests/installers/apt_get -k "bookworm and amd64"
   python -m pytest -m integration -v tests/installers/apt_get -k "ubuntu"
   python -m pytest -m integration -v tests/installers/apt_get -k "arm64"
   python -m pytest -m integration -v tests/installers/apt_get -k "rollback"
   ```
4. **`aptitude` (single Debian `amd64` container)**:
   ```bash
   python -m pytest -m integration -v tests/installers/aptitude
   ```
5. **`dnf`, `pacman`, & `zypper` (Alma/Rocky, Arch, and openSUSE `amd64` containers)**:
   ```bash
   python -m pytest -m integration -v tests/installers/dnf
   python -m pytest -m integration -v tests/installers/pacman
   python -m pytest -m integration -v tests/installers/zypper
   ```
6. **`gh_release` (one release pattern at a time)**:
   ```bash
   python -m pytest -m integration -v tests/installers/gh_release -k "cli/cli"
   python -m pytest -m integration -v tests/installers/gh_release -k "chisel"
   python -m pytest -m integration -v tests/installers/gh_release -k "bitwarden"
   python -m pytest -m integration -v tests/installers/gh_release -k "alpine"
   python -m pytest -m integration -v tests/installers/gh_release -k "arm64"
   ```
7. **`devcontainer_feature` (Debian `amd64` OCI feature & cleanup)**:
   ```bash
   python -m pytest -m integration -v tests/installers/devcontainer_feature
   ```
8. **Live OCI Registry & GitHub `401` fallback check**:
   ```bash
   python -m pytest -m integration -v tests/utils
   ```

### Stage 4: Standalone Binary Build & Smoke Test
Once installers pass, verify the unified PyInstaller build script and bare-container smoke test:
```bash
CONTAINER_IMAGE=python:3.14-slim-bookworm BINARY_NAME=nanolayer bash scripts/build_binary.sh
NANOLAYER_BINARY="$PWD/dist/nanolayer" python -m pytest -m binary -s -v tests/test_binary_smoke.py
```

### Stage 5: Cloud CI Verification
- Review `git status` and `git diff` (ensuring `scripts/build_binary.sh` and `.devcontainer/setup.sh` keep LF line endings).
- Open a pull request to `main` (or run `gh workflow run run-tests.yaml -f stage=all` on `main`) to execute the full Python 3.12–3.14, Trivy `security-scan`, and native `amd64` / `ubuntu-24.04-arm` test matrices.
