# Maintaining Nanolayer — How This Repo Runs Itself

`nanolayer` is engineered for **low-touch, self-maintaining operation** across both the canonical repository (`mamanakis/nanolayer`) and downstream forks. Target lifecycles, GitHub Action SHA pins, dependency updates, supply-chain scans, and multi-arch binary releases are automated and guarded by offline static tests in `tests/test_release_readiness.py`.

---

## 1. End-to-End CI/CD & Maintenance Topology

```mermaid
flowchart TB
    subgraph DEV ["Pull Requests & Pushes to main"]
        PR["PR / push main / workflow_dispatch"] --> Filter["run-tests.yaml: dorny/paths-filter"]
        Filter --> Lint["lint-and-typecheck (ruff + mypy)"]
        Filter --> Trivy["security-scan (Trivy CRITICAL runtime venv)"]
        Filter --> Unit["unit-tests (Python 3.12, 3.13, 3.14 + readiness)"]
        Filter --> Pack["packaging-test (offline wheel + CLI)"]
        Filter --> Reg["registry-integration (live OCI & GitHub 401)"]
        Filter --> Int["run-tests (native amd64 & ubuntu-24.04-arm + GHA Buildx cache)"]
        Filter --> Smoke["binary-smoke-test (scripts/build_binary.sh + bare container)"]
        PRWorkflow[".github/workflows/** PR"] --> PinCheck["pinact.yaml: pinact run --check"]
    end

    subgraph REL ["Tag-Driven Releases (v* tags)"]
        Tag["git push origin vX.Y.Z"] --> Build4["release-binaries.yaml: 4 native PyInstaller builds\n(x86_64 & aarch64 x gnu & musl)"]
        Build4 --> BareSmoke["4 bare-container smoke tests\n(ubuntu, debian, alpine x2)"]
        BareSmoke --> Attest["SHA256SUMS + actions/attest-build-provenance"]
        Attest --> GHRel["softprops/action-gh-release\n(Pre-release if '-' in tag, else Latest)"]
    end

    subgraph AUTO ["Monthly Self-Maintenance (ENABLE_SCHEDULED_MAINTENANCE != 'false')"]
        CronEOL["1st of month / manual"] --> CheckEOL["lifecycle-watch.yaml:\nscripts/check_eol.py --apply-upgrades"]
        CheckEOL --> Targets["ci-targets.json + sync_files"]
        Targets --> EOLOut["PR (chore/lifecycle-target-update)\nor deduplicated EOL tracking issue"]

        CronPin["Monthly / manual"] --> PinUpd["pinact.yaml: pinact run -u\n-> PR (chore/pinact-update)"]
        CronDep["Monthly Dependabot"] --> DepPRs["dependabot.yml grouped PRs:\nruntime-dependencies | dev-dependencies | github-actions"]
    end

    subgraph FORK ["Fork Relocation & Lineage Provenance"]
        Reloc["scripts/relocate_repo.py <owner>/<repo>"] --> VerPy["nanolayer/utils/version.py\n(OWN_REPO + UPSTREAM_LINEAGE)"]
        VerPy --> RelocCheck["scripts/relocate_repo.py --check\n(enforced in test_release_readiness.py)"]
    end
```

---

## 2. Script-to-Workflow Decision Matrix

| Task / Operational Goal | Source of Truth / Script | Workflow / CI Gate | Required Secrets, Variables & Flags |
|---|---|---|---|
| **Check or bump OS & Python lifecycles** | `ci-targets.json` + `scripts/check_eol.py` | `.github/workflows/lifecycle-watch.yaml` | `--apply-upgrades` (monthly auto-bump), `--upgrade-newer` (proactive LTS/stable bump), `--fail-on-eol` (strict preflight per `SUPPORT.md`). Uses `PINACT_TOKEN` (falls back to `GITHUB_TOKEN`). |
| **Verify or update SHA-pinned Actions** | `.github/workflows/*.yaml` | `.github/workflows/pinact.yaml` + `test_release_readiness.py` | `pinact run --check` on PRs; `pinact run -u` monthly using `PINACT_TOKEN` (needed so automated PRs touching workflows re-trigger CI). |
| **Pause scheduled bots in a fork** | Repository Variables | `lifecycle-watch.yaml`, `pinact.yaml` | Set repository variable `ENABLE_SCHEDULED_MAINTENANCE` to `false` to skip scheduled cron runs while keeping `workflow_dispatch` active. |
| **Rehost / fork under a new `owner/repo`** | `nanolayer/utils/version.py` + `scripts/relocate_repo.py` | `tests/test_release_readiness.py` (`--check`) | Preview via `python3 scripts/relocate_repo.py --dry-run <owner>/<repo>`, apply without `--dry-run`, verify zero drift via `--check`. |
| **Update runtime or dev dependencies** | `pyproject.toml` + `.github/dependabot.yml` | `run-tests.yaml` (`security-scan` + `unit-tests`) | Keep `[project.optional-dependencies].dev` and `[dependency-groups].dev` identical; retain major-version upper caps (`<3.0.0`, `<1.0.0`, `<9.0.0`) on runtime dependencies. |
| **Respond to a runtime CVE** | `pyproject.toml` (`[project].dependencies`) | `run-tests.yaml` (`security-scan`) | Trivy scans an isolated `pip install .` venv with `--severity CRITICAL --ignore-unfixed --exit-code 1`. Bump the affected lower bound in `pyproject.toml`. |
| **Build standalone PyInstaller binary** | `scripts/build_binary.sh` | `run-tests.yaml` (`binary-smoke-test`), `release-binaries.yaml` | Must retain LF (`\n`) line endings; builds `--onefile` inside `manylinux_2_28_*` (`gnu`) or `python:3.14-alpine` (`musl`) and rejects `.dev`/`+` versions on tags. |
| **Cut a prerelease or stable release** | Git tag (`v*` via `setuptools-scm`) | `.github/workflows/release-binaries.yaml` | Push `vX.Y.Z-rc1` (auto-marked GitHub **Pre-release**) or `vX.Y.Z` (**Latest**). Signs SLSA build provenance (`id-token: write`, `attestations: write`) and uploads 4 `.tgz` archives + `SHA256SUMS`. |

---

## 3. Lifecycle & Strict Non-EOL Governance (`ci-targets.json`)

Per [`SUPPORT.md`](SUPPORT.md), `nanolayer` never maintains EOL Linux distributions or EOL Python cycles:

1. **Automated Container Bumps**: On the 1st of every month, `lifecycle-watch.yaml` runs `python3 scripts/check_eol.py --apply-upgrades`. Any container target within `warn_days_before_eol` (90 days) of upstream EOL on `endoflife.date` is upgraded in `ci-targets.json` and rewritten across every file listed in its `sync_files` array (preserving LF line endings).
2. **Python Cycle Transitions**: When a tracked Python minor cycle approaches EOL, `check_eol.py` opens or updates a single deduplicated tracking issue rather than silently dropping a supported Python version without maintainer review.
3. **Preflight Gate**: Before cutting major/minor releases, run `python3 scripts/check_eol.py --fail-on-eol` to assert zero un-upgraded EOL targets remain in `ci-targets.json`.
4. **Manual Edits**: Whenever changing an image tag in `ci-targets.json`, update every path in its `sync_files` list (`test_ci_targets_manifest_maintenance_guards_and_repo_override` fails offline if any file drifts).

---

## 4. Fork Configuration, Secrets & Schedule Controls

- **`ENABLE_SCHEDULED_MAINTENANCE` (Repository Variable)**:
  - Defaults to enabled when unset (`vars.ENABLE_SCHEDULED_MAINTENANCE != 'false'`).
  - Forks that do not want monthly `pinact` or `lifecycle-watch` PRs can set `ENABLE_SCHEDULED_MAINTENANCE=false` in **Settings -> Secrets and variables -> Actions -> Variables**. Manual `workflow_dispatch` runs remain available at any time.
- **`PINACT_TOKEN` (Optional Repository Secret)**:
  - GitHub prevents `GITHUB_TOKEN` from pushing branches that modify `.github/workflows/*.yaml` or triggering downstream `pull_request` checks.
  - Configure `PINACT_TOKEN` as a fine-grained Personal Access Token scoped to the repository with `Contents: Read and write`, `Pull requests: Read and write`, and `Workflows: Read and write` so `pinact.yaml` and `lifecycle-watch.yaml` can open CI-tested PRs touching workflow files.
- **One-Command Fork Relocation (`scripts/relocate_repo.py`)**:
  ```bash
  python3 scripts/relocate_repo.py --dry-run your-org/nanolayer
  python3 scripts/relocate_repo.py your-org/nanolayer
  python3 scripts/relocate_repo.py --check
  ```
  Relocation updates `OWN_REPO` (`nanolayer/utils/version.py`), `DEFAULT_REPO` (`nanolayer/utils/settings.py`), `pyproject.toml`, `README.md` (appending the prior `OWN_REPO` to `UPSTREAM_LINEAGE`), `.github/ISSUE_TEMPLATE/config.yml`, `.agents/skills/`, and docs while keeping the `nanolayer` binary name unchanged for Dockerfile compatibility.

---

## 5. Release & Provenance Verification Runbook

`nanolayer` distributes standalone Linux binaries **exclusively via GitHub Releases** (PyPI publishing is intentionally absent and guarded against re-introduction).

### Cutting a Release
```bash
# 1. Run fast local static, readiness, and packaging gates
python3 -m ruff check .
python3 -m mypy nanolayer tests scripts
python3 -m pytest -q -m "packaging or (not integration and not binary)" --tb=short

# 2. Optional RC rehearsal (publishes as a GitHub Pre-release)
git tag v1.0.0-rc1 && git push origin v1.0.0-rc1

# 3. Cut stable release on clean main (publishes as Latest Release)
git tag v1.0.0 && git push origin v1.0.0
```

### Verifying Published Artifacts & Build Provenance
Consumers and maintainers can verify both SHA-256 checksums and GitHub SLSA build provenance attestations for any release archive:
```bash
sha256sum -c SHA256SUMS --ignore-missing
gh attestation verify nanolayer-x86_64-unknown-linux-gnu.tgz --repo mamanakis/nanolayer
```
