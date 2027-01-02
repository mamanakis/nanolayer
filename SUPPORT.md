# Support & Lifecycle Policy

## Strict Non-EOL Support Policy

`nanolayer` enforces a **strict non-EOL policy**:

- **Active Targets Only**: Supported Python minor versions and Linux container base images are defined in [`ci-targets.json`](ci-targets.json) and verified monthly against [`endoflife.date`](https://endoflife.date) by [`scripts/check_eol.py`](scripts/check_eol.py) (`.github/workflows/lifecycle-watch.yaml`).
- **No End-of-Life (EOL) Maintenance**: Linux distributions, release cycles, and Python minor versions that have reached upstream End-of-Life are **not supported or maintained**. Issues reproducible only on EOL platforms are closed in favor of upgrading to an active LTS or stable cycle.
- **Lifecycle Review**: The monthly watchdog reports approaching EOL, unknown data, and image-reference drift. Apply a proposed image update locally with `python3 scripts/check_eol.py --apply-upgrades`, verify the image tags, and review the diff. Release preflight is `python3 scripts/check_eol.py --fail-on-eol`.

## Supported Platforms & Architectures

| Dimension | Supported Scope |
|---|---|
| **Operating System** | Linux (`glibc` and `musl` container environments); Alpine 3.23 is the musl build and smoke-test baseline |
| **Release Binary Architectures** | `x86_64` (`amd64`) and `aarch64` (`arm64`) across `unknown-linux-gnu` and `unknown-linux-musl` |
| **Source Python Versions** | Active Python minor cycles listed in [`ci-targets.json`](ci-targets.json) (`>=3.12`) |
| **Package Manager Families** | `pkg` (auto-dispatch), `apt-get` / `apt` / `aptitude` (Debian/Ubuntu), `apk` (Alpine/Wolfi), `dnf` (RHEL/Fedora/Alma/Rocky/Amazon/Azure Linux/Photon), `pacman` (Arch/Manjaro), `zypper` (openSUSE/SLES) |

## Getting Help & Reporting Issues

- **Usage & CLI Reference**: See [`README.md`](README.md) and [`.agents/skills/use-nanolayer-cli/SKILL.md`](.agents/skills/use-nanolayer-cli/SKILL.md).
- **Architecture & Internals**: See [`docs/architecture.md`](docs/architecture.md).
- **Bug Reports**: Open an issue using the repository's GitHub Issues tab and include the target container image, architecture, and `nanolayer --version` output.
- **Security Vulnerabilities**: Do **not** open public issues for security vulnerabilities. See [`SECURITY.md`](SECURITY.md) and report them privately through GitHub Security Advisories as configured in [`.github/ISSUE_TEMPLATE/config.yml`](.github/ISSUE_TEMPLATE/config.yml).
