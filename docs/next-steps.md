# Nanolayer Modernization Handoff & Incremental Bring-Up Guide


## 1. Pickup Playbook After Next `run-tests` Runs

### If the Next Test Runs PASS
1. **Verify job coverage & clean logs**:
   - Confirm no expected job in `run-tests.yaml` was skipped by `needs.changes.outputs.*` conditions, and inspect Python `3.14` test logs for any new deprecation warnings.
2. **Tidy repo & merge `ci` into `main`**:
   - Decide whether to keep the committed `uv.lock` (standardizing on `uv` lockfile management) or remove it (`git rm uv.lock`) if staying on `pip` / `pyproject.toml` bounds only.
   - Merge `ci` into `main` (now the default branch, with all prior branches already consolidated) and continue into **Milestone 2** (live `devcontainer-feature` integration test + installer resilience).

### If the Next Test Runs FAIL
1. **Jobs unexpectedly skipped in `run-tests.yaml`**:
   - Inspect `changes` job logs. Remember `dorny/paths-filter` compares against the PR base on `pull_request`, against the previous push on `push`, and is bypassed on `workflow_dispatch`. Note that `.md` files are intentionally excluded from `relevant_files` in `run-tests.yaml`.
2. **Docker / GitHub API / distro mirror failures in `run-tests`**:
   - **GitHub `403`/`429` rate limit**: Verify `GITHUB_TOKEN` is populated and forwarded into the container environment.
   - **Transient `apt-get` / `apk` mirror `5xx` or connection reset**: Re-run just the integration stage via `gh workflow run run-tests.yaml -f stage=integration`; if recurring, add `Acquire::Retries "3"` / `--retries` in the installer layer.
   - **ARM64 vs AMD64 isolation**: `linux/arm64` integration cases (`-k "arm64"`) run natively on `ubuntu-24.04-arm` runners, while `linux/amd64` cases (`-k "not arm64"`) run on `ubuntu-latest`.
3. **Packaging or binary smoke failure (`packaging-test` / `binary-smoke-test`)**:
   - Check the resolved versions of `setuptools`, `wheel`, `pyinstaller`, `pydantic`, and `typer` in the workflow's `pip install` output against `pyproject.toml` bounds; reproduce fast via `gh workflow run run-tests.yaml -f stage=binary` or `stage=packaging-registry`.

---

## 2. Rough Development Path Forward

### Milestone 1: CI Sign-Off & Fork Baseline Merge (In Progress)
- [x] Consolidate and merge all prior feature/modernization branches into `main` and set `main` as the repository default branch.
- [x] Create the active `ci` development branch for ongoing CI and test iteration.
- [x] Commit `uv.lock` (keep if adopting `uv`, or remove with `git rm uv.lock` if not needed).
- [x] Open PR `ci` → `main` to trigger `run-tests.yaml` via `on: pull_request`, apply Section 1 triage if anything fails, merge once green, and run `run-tests.yaml` (`stage=all`) via `workflow_dispatch` from `main`.

### Milestone 2: Coverage Completion, OS Parity & Installer Resilience (Completed)
- [x] Add offline unit tests for `devcontainer-feature` (`tests/installers/devcontainer_feature/test_oci_feature_installer.py`).
- [x] Add Python `"3.13"` to `unit-tests` in `.github/workflows/run-tests.yaml` for full `3.12`–`3.14` parity.
- [x] Implement full OS-level parity across `LinuxInformationDesk`, `apk` (Alpine + Wolfi/Chainguard), `dnf` (RHEL/Fedora/Amazon/Azure/Mariner/Photon + `microdnf`/`tdnf`/`yum` + weak-deps disabled), `pacman` (Arch/Manjaro), `zypper` (openSUSE/SLES/BCI), `.xz` decompression, and HTTP/archive/OCI hardening.
- [x] Add live GitHub API `401` fallback integration check (`tests/utils/test_github_fallback.py`).
- [x] Add live container integration tests for `devcontainer-feature`, `pacman`, and `zypper`, and wire them into `tests/helpers.py` and `.github/workflows/run-tests.yaml`.
- [x] Add ephemeral APT `Acquire::Retries` config and cross-distro transient mirror/network retry (`Invoker.invoke_with_transient_retry`).

### Milestone 3: Standalone Fork Binary Release Rehearsal (Pre-Release)
- [x] **Step 1 — Configure direct GitHub binary tag releases**: `.github/workflows/release-binaries.yaml` triggers directly on `v*` tags across all 4 GNU/musl targets, and `tests/test_release_readiness.py` guards this configuration.
- [x] **Step 2 — Cut & push `v0.0.0-rc1` rehearsal tag**: Run `git tag v0.0.0-rc1` and `git push origin v0.0.0-rc1`, and verify `release-binaries.yaml` builds all 4 GNU/musl `.tgz` binaries with clean `0.0.0rc1` version output, passes all 4 bare-container smoke tests, and publishes a GitHub **Pre-release**.
- [x] **Step 3 — Clean up rehearsal tag & cut fork releases directly**: Run `gh release delete v0.0.0-rc1 --yes --cleanup-tag && git tag -d v0.0.0-rc1` after verifying `v0.0.0-rc1`. Because upstream is unmaintained, maintain this fork directly as the canonical source and cut versioned `v*` tags straight from the fork for GitHub Release distribution.

### Milestone 4: Native ARM64 CI & Caching Optimization (Completed)
- [x] Split `linux/arm64` integration test cases onto native `ubuntu-24.04-arm` GitHub runners instead of QEMU on `ubuntu-latest` to eliminate cross-arch emulation overhead.
- [x] Add `actions/setup-python` pip caching and Docker Buildx GitHub Actions layer caching (`type=gha`) in `run-tests.yaml` and `tests/helpers.py` to shave setup time off every run.

---

### 📌 Key Takeaway & Recommended `v1.0.0` Strategy

Lock down `v1.0.0` around **four low-maintenance pillars**: make package and distro resolution **self-healing** so minor upstream OS/package renames don't require `nanolayer` code changes; add a **zero-token `endoflife.date` workflow** plus grouped Dependabot PRs to automate LTS bumps; scope **Trivy/`pip-audit` strictly to shipped Python dependencies at `CRITICAL` (`--ignore-unfixed`)** so OS base-image noise never blocks you; and bundle **portable Agent Skills** so authoring Dev Container Features stays fast and cheap.

---

### 🛠️ Pillar 1: Drift-Proof Installers & Feature-Authoring Ergonomics

As you finish testing your Dev Container Features, feed those lessons into `nanolayer` where a tiny feature in Python eliminates dozens of lines of fragile shell scripting across every feature repo:

| Area | Recommended `v1.0.0` Change | Decision Rule & Multi-Year Benefit |
|---|---|---|
| **Fallback Package Candidates** | Support `\|` fallback syntax inside package tokens (for example `netcat-openbsd\|netcat` or `gpg\|gnupg2`), resolving the first installable candidate per manager. | **If a distro renames a package between LTS releases**, feature authors declare both names once instead of writing `apt-cache` shell conditionals or patching `nanolayer`. |
| **Unknown Distro Fallback** | In `LinuxInformationDesk` and package installers, keep `/etc/os-release` as primary, and fall back to probing `PATH` (`apt-get`, `apk`, `dnf`, `pacman`, `zypper`) when a new derivative `ID` is unrecognized. | **If a new Linux derivative launches in 2028** without a standard `ID_LIKE`, `nanolayer` keeps working instead of crashing with an `AssertionError`. |
| **Built-In Mirror Retries** | Pass native retry flags by default (`-o Acquire::Retries=3` on `apt`/`apt-get`, `--setopt=retries=3` on `dnf`/`microdnf`) and `apk` network retry flags where supported. | Eliminates the #1 cause of flaky feature builds (transient distro mirror `502`/`503` resets) with zero extra CLI flags. |
| **Fork-Agnostic Repo Identity** | Replace hardcoded `mamanakis/nanolayer` references in `nanolayer\utils\version.py` with a `NANOLAYER_REPO` env override and a single constant. | Allows your upstream PRs—or any future maintainer's fork—to adopt the repo cleanly without hunting down hardcoded URLs. |

---

### 🤖 Pillar 2: Zero-Token Anti-Bit-Rot & Automated LTS Upgrades

You do not need LLM tokens to keep OS images and Python versions current. The public `https://endoflife.date/api/v1/` JSON API is free, unauthenticated, and callable with Python's standard `urllib`:

| Automation Mechanism | How to Implement It | Admin Overhead |
|---|---|---|
| **Single Target Manifest (`ci-targets.json`)** | Store the tested Python versions (`3.12`–`3.14`), `manylinux` build image, and distro smoke/integration tags (`ubuntu:24.04`, `debian:bookworm-slim`, `alpine:3.21`, etc.) in one JSON file read by `tests\` and workflows. | **Near zero** — future LTS bumps touch **1 data file** instead of 6 workflow and test files. |
| **Quarterly `endoflife.date` Watchdog** | Add a scheduled workflow (`cron` once a month or quarter) running a ~70-line stdlib Python script `scripts\check_eol.py` against `endoflife.date`. **If any target is `< 90 days` from EOL or a newer LTS exists**, auto-update `ci-targets.json` and open a PR (reusing the `pinact.yaml` PR pattern) so CI tests the new LTS automatically; if the PR fails CI, open/update a single tracking issue. | **Zero tokens** — healthy LTS transitions become a 1-click green PR merge once a year. |
| **Grouped Dependabot Config** | Update `.github\dependabot.yml` with `groups` so all `dev` tools (`ruff`, `mypy`, `pytest`, `black`) arrive in **1 combined monthly PR**, separate from runtime `dependencies` (`pydantic`, `typer`, `natsort`). | Cuts monthly PR volume from **~10 PRs down to 1–2 PRs**. |

---

### 🛡️ Pillar 3: Landmine-Free Security & Release Trust

Your instinct on Trivy is spot on: scanning full Linux container images (`ubuntu`, `manylinux`, `archlinux`) is a maintenance trap because upstream base images always carry unfixed low/medium CVEs that `nanolayer` does not even ship in its wheel or source code.

| Security Layer | Exact Threshold / Configuration | Why It Won't Become a Landmine |
|---|---|---|
| **Filesystem / Dependency Scan (`trivy fs`)** | Run `aquasecurity/trivy-action` in `fs` mode against `pyproject.toml` / built wheel: **fail CI (`exit-code: 1`) ONLY on `--severity CRITICAL --ignore-unfixed`**, and run a second non-blocking step (`exit-code: 0`) writing `HIGH` findings to `$GITHUB_STEP_SUMMARY`. | Alerts you **only** when a shipped Python dependency has a critical CVE *with an actual fix version available* to upgrade to. |
| **Release `SHA256SUMS` & Provenance** | In `.github\workflows\release-binaries.yaml`, generate `SHA256SUMS` for all 4 `.tgz` archives and add `actions/attest-build-provenance` before `softprops/action-gh-release`. | Gives `v1.0.0` cryptographic verification for Dockerfile `sha256sum -c` users with zero ongoing maintenance. |

---

### 🧠 Pillar 4: Milestone 5 — Agent Skills & Upstream Handoff Pack

Adding portable Agent Skills is one of the highest-leverage things you can include for `v1.0.0`, both for your own low-token future use and for upstream reviewers:

| Deliverable | What to Include | Value for Handoff & Upstream PRs |
|---|---|---|
| **`.agents\skills\nanolayer-usage\SKILL.md`** | Concise decision tables for choosing `gh-release` vs distro installers, `amd64`/`arm64` bootstrap snippets, `--asset-regex` / `--release-tag-regex` recipes, and `pkgA\|pkgB` cross-distro patterns. | Any AI coding agent (Claude, Codex, Gemini, Cursor) can author reliable Dev Container Features immediately without reading `nanolayer` internals. |
| **`.agents\skills\nanolayer-maintenance\SKILL.md`** | How the 4-tier pytest suite works, how `ci-targets.json` and `build_binary.sh` operate, and how to add a new OS release or installer safely. | Lets a new maintainer (or future you) make targeted updates in one prompt without burning context tokens exploring 80 files. |
| **`MAINTAINING.md` + `CHANGELOG.md`** | A 1-page "How This Repo Runs Itself" guide documenting `pinact`, grouped Dependabot, `endoflife.date` PRs, and the `v*` tag release pipeline. | Makes your upstream PR pitch compelling: *"Here is a fully modernized, native-ARM64, self-maintaining v1.0.0 ready to adopt."* |

---

### ⚠️ Common Pitfalls to Watch Out For Before Tagging `v1.0.0`

| Pitfall | How to Avoid It |
|---|---|
| **Overly tight upper version bounds in `pyproject.toml`** | Keep `[project.dependencies]` upper bounds at major-version boundaries (`<3.0.0`, `<1.0.0`), **not** minor versions; tight bounds break `pip` users when `pydantic` or `typer` ships backward-compatible minor releases, whereas `[project.optional-dependencies]` / `[dependency-groups]` only affect CI. |
| **Scheduled workflows failing noisily on forks** | Guard scheduled jobs (`pinact.yaml` and any new `lifecycle-watch.yaml`) with `if: github.event_name != 'schedule' \|\| vars.ENABLE_SCHEDULED_MAINTENANCE != 'false'` and graceful handling when `PINACT_TOKEN` is unset, so fork owners don't get monthly failure emails. |
| **Breaking CLI flag compatibility right after `v1.0.0`** | Freeze CLI option names (`--clean-ppas`, `--preserve-apt-list`, `--prerelease`, etc.) before tagging `v1.0.0` so existing `devcontainers-extra` features work as a drop-in binary swap. |

---

### 🗺️ Suggested Sequence to Reach `v1.0.0`

| Milestone | Scope | Effort |
|---|---|---|
| **Milestone 5: Feature Lessons & Drift-Proofing** | Apply findings from your feature builds (e.g., `pkgA\|pkgB` fallback, mirror retries, PATH-based distro fallback, `NANOLAYER_REPO`), plus `.agents\skills\` files. | Small–Medium |
| **Milestone 6: Self-Maintenance & `SHA256SUMS`** | Add grouped `dependabot.yml`, non-noisy `trivy fs` (`CRITICAL` + `--ignore-unfixed`), `SHA256SUMS` in `release-binaries.yaml`, and the zero-token `endoflife.date` check. | Small |
| **`v1.0.0` Cut & Upstream Handoff** | Add `MAINTAINING.md` + `CHANGELOG.md`, tag `v1.0.0`, verify the 4 release tarballs + checksums, and open upstream PRs / handoff notes. | Minimal |

---

### Local / Devcontainer Commands Reference (Online Linux Environment)

### Stage 0: Fast Local/Devcontainer Setup & Static Gates (Seconds, No Docker)
1. In an online Python 3.12+ environment (or GitHub Codespace / devcontainer), install dev dependencies:
   ```bash
   python -m pip install -e ".[dev]"
   ```
2. Run lint and static type checks:
   ```bash
   ruff check nanolayer tests
   mypy nanolayer tests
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

### Stage 5: Push & Cloud CI Verification
- Review `git diff` / `git status`, stage workflow and documentation updates, commit on `ci`, and push to GitHub.
- Open a PR `ci` → `main` (or dispatch `.github/workflows/run-tests.yaml` from `main`) so it runs the path-filtered Python 3.12–3.14 + native `amd64`/`ubuntu-24.04-arm` cached suite in the cloud.
