# Nanolayer `v1.0.0` Release Roadmap & Checklist

Core repository modernization is complete—including full distro parity (`apt`, `apk`/Wolfi, `dnf`, `pacman`, `zypper`), `.zst`/`.xz` archive and SHA-256 digest support, native ARM64 CI with Buildx layer caching, offline wheel packaging tests (with PyPI publishing removed), `NANOLAYER_REPO` override support, `ci-targets.json` + `lifecycle-watch.yaml` EOL automation, grouped Dependabot updates, the Trivy `CRITICAL` runtime-dependency gate, release `SHA256SUMS`, and `AGENTS.md` + `.agents/skills/` playbooks.

The checklist below tracks the remaining work required to ship **`v1.0.0`** and directly enable the downstream `devcontainers-extra-features` modernization roadmap (Wave 0 consolidation, `NL-*` workaround retirement, strict non-EOL enforcement, and agentic `/feature` workflows).

---

## 0. Fork Relocation & Repository Lineage (`OWN_REPO`)

- [x] **Centralize `OWN_REPO` + `UPSTREAM_LINEAGE` and fork preprocessor**:
  - `nanolayer/utils/version.py` (`NANOLAYER_REPO` + `OWN_REPO`) and `scripts/relocate_repo.py` (`--status`, `--dry-run`) relocate metadata, docs, and skills cleanly while preserving the `nanolayer` binary name.
- [ ] **Add `scripts/relocate_repo.py --check` CI drift flag**:
  - Add a zero-mutation `--check` mode (mirroring downstream `--check` gates) that exits non-zero if any active URL, skill, or issue template drifts from `OWN_REPO` / `UPSTREAM_LINEAGE`, and wire it into `tests/test_release_readiness.py`.

## 1. Phase 1: Drift-Proof Installer Ergonomics & Downstream Wave 0 Enablers

Eliminate brittle shell conditionals and `NL-*` workarounds in downstream Dockerfiles and Wave 0 Dev Container Features (`gh-release`, `apt-get-packages`, `npm-package`, `pipx-package`, `asdf-package`, `homebrew-package`):

- [ ] **Support `|` fallback package candidates (`pkgA|pkgB`)**:
  - Parse `|`-delimited candidate tokens across distro installers (`apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`) while preserving leading-`-` flag-injection validation on every alternative.
  - Resolve and install the first available candidate per package manager (for example `netcat-openbsd|netcat` or `gpg|gnupg2`), failing clearly only when none of the candidates exist.
  - Add offline unit tests for candidate probing/quoting and update `.agents/skills/use-nanolayer-cli/SKILL.md` + `README.md` with fallback syntax examples.
- [ ] **Add cross-distro `nanolayer install pkg` auto-dispatch subcommand**:
  - Dispatch automatically via `LinuxInformationDesk` (with `PATH` fallback) to `apt-get`, `apk`, `dnf`, `pacman`, or `zypper` while honoring `|` candidate syntax so downstream Wave 0 scripts can install OS prerequisites in one distro-agnostic call.
- [ ] **Support `--ephemeral` temporary build-dependency cleanup (`NL-BUILD-DEPS`)**:
  - Generalize `AptInstallSession.ensure_temporary_package()` into a first-class `--ephemeral <pkg1,pkg2>` option across distro installers (and `install pkg`) that snapshots pre-existing installation state, installs missing build helpers (such as `gcc,make,python3-dev`), and purges newly added helpers inside the same `RUN` layer.
- [ ] **Add `PATH`-based fallback for unrecognized Linux derivatives**:
  - Keep `/etc/os-release` (`ID` and `ID_LIKE`) primary in `LinuxInformationDesk` and installer guards, and fall back with a logged warning to probing available package manager binaries in `PATH` (`apt-get`, `apk`, `dnf`/`dnf5`/`microdnf`/`tdnf`/`yum`, `pacman`, `zypper`) when `get_release_id(id_like=True)` returns `None`.
  - Add unit coverage in `tests/utils/test_os_parity.py` verifying unknown derivative `/etc/os-release` files degrade gracefully instead of raising `AssertionError`.
- [ ] **Harden target `musl` detection inside frozen PyInstaller binaries (`NL-LIBC-MUSL`)**:
  - Because `platform.libc_ver()` inspects the Python interpreter's own binary rather than the host container, supplement `AssetResolver._target_abi()` with target filesystem loader checks (`/etc/alpine-release` and `/lib/ld-musl-*.so*`) so `musl` containers beyond Alpine (such as Void musl or Chimera) never misclassify as `glibc`.
- [ ] **Add rootless `nanolayer install gh-release --dry-run [--json]` resolution probe**:
  - Resolve the tag (`ReleaseResolver`) and winning asset (`AssetResolver`) without requiring root privileges, downloading payloads, or writing to `/usr/local/bin`, enabling downstream `/feature analyze` and `scripts/audit_conventions.py` to test whether custom `--asset-regex` workarounds can be retired offline/rootlessly.
- [ ] **Pass native retry flags on RPM package managers**:
  - Complement `Invoker.invoke_with_transient_retry` and APT's ephemeral `99nanolayer-retries` by passing `--setopt=retries=<N>` (honoring `NANOLAYER_NETWORK_RETRIES`) on `dnf`, `dnf5`, and `microdnf` commands, and update `tests/installers/dnf/test_dnf_unit.py`.

---

## 2. Phase 2: Supply-Chain Provenance, Strict Non-EOL Policy & Pre-`v1.0.0` Guardrails

Harden release verifiability, enforce active non-EOL targets, and lock down public CLI/metadata contracts before tagging `v1.0.0`:

- [ ] **Add GitHub build provenance attestations to `release-binaries.yaml`**:
  - Add `actions/attest-build-provenance` (SHA-pinned via `pinact`, with `id-token: write` and `attestations: write` job permissions) in `publish-release` over `dist/*.tgz` and `dist/SHA256SUMS` prior to `softprops/action-gh-release`.
  - Update `tests/test_release_readiness.py` to guard the provenance step and permissions.
- [ ] **Author `SUPPORT.md` and add `--fail-on-eol` enforcement to `scripts/check_eol.py`**:
  - Codify the strict non-EOL policy matching downstream governance: EOL Linux distros and EOL Python cycles are never maintained, and CI runs exclusively against active targets in `ci-targets.json`.
  - Add `--fail-on-eol` to `scripts/check_eol.py` (covered in `tests/utils/test_lifecycle_watch.py`) so CI/release preflight can fail hard if an un-upgraded EOL target slips into `ci-targets.json`.
- [ ] **Guarantee `devcontainer-feature` forward-compatibility with downstream `"x-thin"` & `"deprecatedIds"` metadata**:
  - Add explicit unit coverage in `tests/installers/devcontainer_feature/test_oci_feature_installer.py` confirming `Feature` metadata parsing cleanly tolerates `"x-thin"`, `"deprecatedIds"`, `"legacyIds"`, and `"dependsOn"` without failing or emitting noisy warnings during thin-feature redirects.
- [ ] **Add static readiness assertions for `AGENTS.md` and `.agents/skills/`**:
  - Extend `tests/test_release_readiness.py` to verify `AGENTS.md` and all four `.agents/skills/*/SKILL.md` files exist, carry valid frontmatter, and stay synchronized with `nanolayer/cli/install.py` subcommands and workflow names.
- [ ] **Audit dependency bounds and working-tree hygiene**:
  - Confirm `[project.dependencies]` upper bounds in `pyproject.toml` remain at major-version boundaries (`<3.0.0`, `<1.0.0`, `<9.0.0`) so downstream editable/source users do not hit minor-version solver conflicts.
  - Ensure no stale `uv.lock` or build artifacts are tracked in Git (`git status --ignored`).
- [ ] **Freeze CLI subcommand and option names for `v1.0.0` drop-in compatibility**:
  - Lock and test all `nanolayer/cli/install.py` flags (`--clean-ppas`, `--clean-cache`, `--preserve-apt-list`, `--preserve-apk-cache`, `--preserve-sync-db`, `--prerelease`, `--option`, `--env`, `--remote-user`, etc.) in `tests/cli/test_cli_install.py` so `v1.0.0` is a zero-breakage drop-in binary replacement for existing Dev Container Features.

---

## 3. Phase 3: Cohesive Maintainer Docs, `NL-*` Workaround Ledger & Changelog

Provide cohesive handoff documentation aligned with downstream `docs/nanolayer-reference.md` and `MAINTAINING.md`:

- [ ] **Author `MAINTAINING.md` ("How This Repo Runs Itself") with Mermaid CI/CD Topology**:
  - Include an end-to-end Mermaid workflow/script diagram and script-to-workflow decision table covering `ci-targets.json` + `scripts/check_eol.py` (`lifecycle-watch.yaml`), `scripts/relocate_repo.py`, SHA-pinning (`pinact.yaml` + `PINACT_TOKEN`), fork-friendly schedule toggling (`ENABLE_SCHEDULED_MAINTENANCE`), grouped Dependabot PRs, the Trivy `CRITICAL` runtime-dependency gate, and `v*` tag releases.
- [ ] **Publish the Downstream `NL-*` Workaround Retirement & CLI Reference Matrix**:
  - Update `.agents/skills/use-nanolayer-cli/SKILL.md` and `CHANGELOG.md` with an explicit `fixed_in_nanolayer` table mapping downstream workaround IDs (`NL-ARCH-X86` bare `x86` fallback, `NL-LIBC-MUSL` target musl loader + `64bit` alias, `NL-COMPACT-ARCH` compact `<os><arch>` + `_static` preference, `NL-BUILD-DEPS` `--ephemeral` build helpers) and reconciling the exact `v1.0.0` subcommands/flags (clarifying that `--clean-ppas` and `--preserve-apt-list` remain supported while `npm`/`pipx` belong in Wave 0 features rather than `nanolayer` CLI subcommands).
- [ ] **Author `CHANGELOG.md` for `v1.0.0`**:
  - Summarize multi-distro & `pkg` auto-dispatch support (`apt`/`apt-get`/`aptitude`, `apk`/Wolfi, `dnf`, `pacman`, `zypper`, `|` fallbacks, `--ephemeral`), `gh-release` (`--dry-run`, `sha256:` digest verification, `.zst`/`.xz` decompression, strict `musl`/arch filtering), `devcontainer-feature` (`"x-thin"`/`"deprecatedIds"` compatibility, multi-arch OCI indexes, attestation-layer filtering, secret-safe token forwarding), standalone GNU/musl binaries + `SHA256SUMS` + provenance attestations, removal of PyPI publishing, and `.agents/skills/` playbooks.

---

## 4. Phase 4: Smart Integration Test Packing, `v1.0.0` Rehearsal & Final Release Cut

- [ ] **Compact container integration scenarios via orthogonal flag packing**:
  - Audit `tests/installers/**` to pack independent non-default flags and single-layer hygiene assertions into minimal container builds on active non-EOL images, keeping native `amd64` and `ubuntu-24.04-arm` CI runtime low while preserving 100% option and rollback coverage.
- [ ] **Verify full cloud CI suite on `main`**:
  - Trigger `.github/workflows/run-tests.yaml` (`stage=all`) on `main` and confirm `lint-and-typecheck`, `security-scan`, `unit-tests` (`3.12`–`3.14`), `packaging-test`, native `amd64`/`arm64` `run-tests`, `registry-integration`, and `binary-smoke-test` all pass cleanly.
- [ ] **Run `v1.0.0-rc1` release rehearsal + downstream Wave 0 canary check**:
  - Tag and push `v1.0.0-rc1`, verify `release-binaries.yaml` builds all 4 GNU/musl `.tgz` archives with clean `1.0.0rc1` version output, passes all 4 bare-container smoke tests, generates `SHA256SUMS` + provenance attestations, and publishes a GitHub **Pre-release**.
  - Smoke-test the rehearsal binary against representative downstream Wave 0 patterns (`gh-release`, `apt-get-packages`, `install pkg --ephemeral`, and `devcontainer-feature` with `"x-thin"` metadata), then clean up: `gh release delete v1.0.0-rc1 --yes --cleanup-tag && git tag -d v1.0.0-rc1`.
- [ ] **Cut and verify `v1.0.0`**:
  - Tag `v1.0.0` on clean `main` (`git tag v1.0.0 && git push origin v1.0.0`), confirm the **Latest** GitHub Release publishes all 4 `.tgz` binaries + `SHA256SUMS` + provenance attestations, and smoke-test the live release download + `sha256sum -c` snippet from `README.md`.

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
