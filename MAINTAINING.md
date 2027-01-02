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
        Filter -->|PR / manual| Reg["registry-integration (live OCI & GitHub 401)"]
        Filter -->|PR / manual| Int["run-tests (native amd64 & ubuntu-24.04-arm + GHA Buildx cache)"]
        Filter -->|PR / manual| Smoke["binary-smoke-test (scripts/build_binary.sh + bare container)"]
        Unit --> PinCheck["Offline Action SHA pin check"]
    end

    subgraph REL ["Tag-Driven Releases (v* tags)"]
        Tag["git push origin vX.Y.Z"] --> Build4["release-binaries.yaml: 4 native PyInstaller builds\n(x86_64 & aarch64 x gnu & musl)"]
        Rehearse["Manual rehearsal (no publish)"] --> Build4
        Build4 --> BareSmoke["4 bare-container smoke tests\n(ubuntu, debian, alpine x2)"]
        BareSmoke -->|Tag push only| Attest["SHA256SUMS + actions/attest-build-provenance"]
        Attest --> GHRel["softprops/action-gh-release\n(Pre-release if '-' in tag, else Latest)"]
    end

    subgraph AUTO ["Monthly Maintenance"]
        CronEOL["1st of month / manual"] --> CheckEOL["lifecycle-watch.yaml:\nscripts/check_eol.py"]
        CheckEOL --> Targets["ci-targets.json + sync_files"]
        Targets --> EOLOut["Report + one issue if action is needed"]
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
| **Check or bump OS & Python lifecycles** | `ci-targets.json` + `scripts/check_eol.py` | `lifecycle-watch.yaml` (report only) | Local flags: `--apply-upgrades`, `--upgrade-newer`, `--check-sync` (offline), `--fail-on-eol` (release preflight). The workflow uses `GITHUB_TOKEN` for issues. |
| **Verify or update SHA-pinned Actions** | `.github/workflows/*.yaml` | `test_release_readiness.py` + grouped Dependabot Action PRs | No personal token; unit tests check pin format offline. |
| **Pause the scheduled watchdog** | Repository Variables | `lifecycle-watch.yaml` | Set `ENABLE_SCHEDULED_MAINTENANCE=false`; manual runs stay available. Dependabot is configured separately. |
| **Rehost / fork under a new `owner/repo`** | `nanolayer/utils/version.py` + `scripts/relocate_repo.py` | `tests/test_release_readiness.py` (`--check`) | Preview via `python3 scripts/relocate_repo.py --dry-run <owner>/<repo>`, apply without `--dry-run`, verify zero drift via `--check`. |
| **Update runtime or dev dependencies** | `pyproject.toml` + `.github/dependabot.yml` | `run-tests.yaml` (`security-scan` + `unit-tests`) | Keep `[project.optional-dependencies].dev` and `[dependency-groups].dev` identical; retain major-version upper caps (`<3.0.0`, `<1.0.0`, `<9.0.0`) on runtime dependencies. |
| **Respond to a runtime CVE** | `pyproject.toml` (`[project].dependencies`) | `run-tests.yaml` (`security-scan`) | Trivy scans an isolated `pip install .` venv with `--severity CRITICAL --ignore-unfixed --exit-code 1`. Bump the affected lower bound in `pyproject.toml`. |
| **Build standalone PyInstaller binary** | `scripts/build_binary.sh` | `run-tests.yaml` (`binary-smoke-test`), `release-binaries.yaml` | Must retain LF (`\n`) line endings; builds `--onefile` inside `manylinux_2_28_*` (`gnu`) or the Alpine Python tag in `ci-targets.json` (`musl`) and rejects `.dev`/`+` versions on tags. |
| **Cut a prerelease or stable release** | Git tag (`v*` via `setuptools-scm`) | `.github/workflows/release-binaries.yaml` | Push `vX.Y.Z-rc1` (auto-marked GitHub **Pre-release**) or `vX.Y.Z` (**Latest**). Signs SLSA build provenance (`id-token: write`, `attestations: write`) and uploads 4 `.tgz` archives + `SHA256SUMS`. |

---

## 3. Lifecycle & Strict Non-EOL Governance (`ci-targets.json`)

Per [`SUPPORT.md`](SUPPORT.md), `nanolayer` never maintains EOL Linux distributions or EOL Python cycles:

1. **Monthly review:** The watchdog reports approaching EOL, missing lifecycle data, and image-reference drift. It opens or updates one issue when issues are enabled. It never edits branches or opens PRs.
2. **Apply upgrades locally:** Run `python3 scripts/check_eol.py --apply-upgrades` or edit `ci-targets.json` and its `sync_files` together. Verify proposed image tags are published for both architectures before merging. An existing sync mismatch blocks automatic edits.
3. **Preflight:** Run `python3 scripts/check_eol.py --check-sync` for an offline drift check, or `python3 scripts/check_eol.py --fail-on-eol` before release to also reject EOL targets and unknown lifecycle data.

---

## 4. Fork Configuration & Schedule Controls

- `ENABLE_SCHEDULED_MAINTENANCE=false` pauses the scheduled lifecycle report, not manual runs or Dependabot. This repository does not need a personal access token for Actions update PRs or lifecycle reporting.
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

Run **Release Binaries** from the Actions tab on the candidate branch or an existing tag for a build-only rehearsal. Verify all four smoke jobs; a manual run never publishes. Docker integrations, the live registry check, and PR binary smoke do not rerun automatically on `main`; use **Tests** with the appropriate stage to validate a direct push.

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
