# Changelog

All notable changes to `nanolayer` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Top-Level Privilege-Drop, Download & Shell Profile Helpers (`nanolayer exec`, `download`, `env-export`)**:
  - Added `nanolayer exec` (`Invoker.invoke_argv` + `nanolayer/utils/user.py`) for clean non-root `UID`/`GID` and supplementary-group demotion, sanitized `HOME`/`USER`/`LOGNAME` environment setup, `SUDO_*` variable scrubbing, and `--provision-user <name>` creation on root-only base images.
  - Added `nanolayer download` (`nanolayer/cli/helpers.py`) for atomic HTTPS streaming with built-in transient retries, `sha256` digest verification, and octal `--mode` permissions without leaving `curl` or `wget` in the final layer.
  - Added `nanolayer env-export` (`nanolayer/utils/shell_rc.py`) to persist idempotent environment exports and deduplicated `PATH` prepends across `/etc/profile.d/nanolayer-<name>.sh` and non-login interactive shell RC files (`/etc/bash.bashrc`, `/etc/zsh/zshrc`, with rootless `~/.profile` fallback).
- **Dev Container Feature Starter Templates (`docs/templates/`)**:
  - Added `docs/templates/devcontainer-feature-gh-release/` with the canonical POSIX `sh` `library_scripts.sh` bootstrap library (`ensure_nanolayer` + `SHA256SUMS` verification, `NANOLAYER_CLI_LOCATION` propagation, and `nanolayer_*` wrappers) and reference `gh-release` feature manifest.
  - Added Debian/Ubuntu package starter templates (`devcontainer-feature-apt-packages`, `devcontainer-feature-apt-get-packages`, and noninteractive `devcontainer-feature-aptitude-packages` with `Dpkg`/`Aptitude` conffile & resolver guards).
  - Added ecosystem starter templates (`devcontainer-feature-homebrew-package`, `devcontainer-feature-npm-package`, `devcontainer-feature-pipx-package`, `devcontainer-feature-pipenv-package`, `devcontainer-feature-uv-package`, `devcontainer-feature-asdf-package`, `devcontainer-feature-mise-package`, `devcontainer-feature-sdkman-package`, `devcontainer-feature-cargo-package`, `devcontainer-feature-go-package`, and `devcontainer-feature-conda-package`) plus `scripts/sync_templates.py` to enforce byte-identical `library_scripts.sh` copies and LF line endings.

### Changed

- **Smart-Privilege `gh-release` & Automatic `bash` Bootstrap for `devcontainer-feature`**:
  - Updated `GHReleaseInstaller` to check target directory writeability via `LinuxInformationDesk.is_writable_target_dir()`, enabling rootless binary installations into user-writable `--bin-location` paths.
  - Updated `OCIFeatureInstaller` to auto-bootstrap `bash` via `PkgInstaller` when missing on minimal Linux containers and register system RC profile hooks when persisting `containerEnv` exports.

## [1.0.0] - 2027-01-01

### Added

- **Cross-Distro `nanolayer install pkg` Auto-Dispatch & Multi-Distro Parity**:
  - Added `nanolayer install pkg` to auto-detect the container OS via `/etc/os-release` (`LinuxInformationDesk`, with logged `PATH` fallback for unrecognized derivatives) and dispatch to `apt-get`, `apk`, `dnf`, `pacman`, or `zypper`.
  - Added full distro installers for RHEL/Fedora/Alma/Rocky/Amazon/Azure Linux/Photon (`dnf` / `dnf5` / `microdnf` / `tdnf` / `yum`), Arch/Manjaro (`pacman`), SUSE/openSUSE (`zypper`), and Wolfi/Chainguard (`apk`) alongside `apt-get`, `apt`, and `aptitude`.
  - Added `pkgA|pkgB` fallback candidate resolution (`pkg_common.py`) and `--ephemeral <pkg1,pkg2>` temporary build-dependency tracking and single-layer purging across all distro package installers.
  - Added transient mirror/network retry wrappers (`Invoker.invoke_with_transient_retry`), ephemeral APT `Acquire::Retries` (`99nanolayer-retries`), and native `--setopt=retries=<N>` flags on `dnf`, `dnf5`, and `microdnf` (`NANOLAYER_NETWORK_RETRIES`).
- **`gh-release` Resolution, Integrity & Archive Enhancements**:
  - Added rootless `nanolayer install gh-release ... --dry-run [--json]` (`GHReleaseInstaller.resolve()`) to inspect resolved tags, assets, URLs, and digests without root privileges or payload downloads.
  - Added `--prerelease / --no-prerelease` channel control, automatic GitHub Releases API fallback when `git` is absent or `git ls-remote` fails, and GitHub `sha256:` asset digest verification (`hmac.compare_digest`).
  - Added `.zst`, `.tar.zst` / `.tzst`, and `.xz` / `.txz` decompression support (bundled with Python 3.14 `compression.zstd` in standalone binaries) plus path-traversal / zip-slip extraction guards.
  - Hardened `AssetResolver` with target filesystem `musl` loader detection (`/etc/alpine-release`, `/lib/ld-musl-*.so*`, `/usr/lib/ld-musl-*.so*`), compact `<os><arch>` token normalization (`linuxamd64`, `linuxarm64`), conditional bare `x86` -> `x86_64` fallback, `64bit` x86_64 mapping, `_static` build preference, and deterministic archive format tie-breaking.
- **`devcontainer-feature` & OCI Registry Hardening**:
  - Added forward-compatible `devcontainer-feature.json` support for `"x-thin"`, `"deprecatedIds"`, `"legacyIds"`, `"dependsOn"`, and `x-*` vendor extension fields without spurious warnings.
  - Added multi-arch OCI Image Index resolution, `in-toto` / attestation layer filtering, incremental SHA-256 layer stream verification, idempotent `/etc/profile.d/nanolayer-<id>.sh` environment persistence, and secret-safe `GITHUB_TOKEN` / `GH_TOKEN` forwarding (`/run/secrets/*` support and HTTP `401` anonymous fallback).
- **Supply-Chain Provenance, Lifecycle Governance & Agent Playbooks**:
  - Published 4 standalone PyInstaller `--onefile` Linux binaries (`x86_64` & `aarch64` across `unknown-linux-gnu` and `unknown-linux-musl`) with `SHA256SUMS` and SLSA build provenance attestations (`actions/attest-build-provenance`).
  - Added `ci-targets.json`, `scripts/check_eol.py` (`--apply-upgrades`, `--upgrade-newer`, `--fail-on-eol`), `.github/workflows/lifecycle-watch.yaml`, `SUPPORT.md` (strict non-EOL policy), `MAINTAINING.md`, and `scripts/relocate_repo.py` (`--status`, `--dry-run`, `--check`).
  - Added SHA-pinned GitHub Actions enforcement (`pinact.yaml`), grouped Dependabot updates, a Trivy `CRITICAL` runtime-dependency CI gate, native `ubuntu-24.04-arm` CI runners with Buildx GHA layer caching, and modular AI agent playbooks (`AGENTS.md` + `.agents/skills/*/SKILL.md`).

### Changed

- **Minimum Python Version**: Raised `requires-python` to `>=3.12` (tested across Python `3.12`, `3.13`, and `3.14`) with `nanolayer/py.typed` PEP 561 typing and major-version upper bounds on runtime dependencies.
- **Error Preservation During Cleanup**: Cleanup failures in `finally` blocks attach notes via `install_error.add_note(...)` when installation fails instead of masking the primary install failure, and raise `ExceptionGroup` when installation succeeds but cleanup fails.

### Removed

- **PyPI Package Publishing Retired**: Removed `.github/workflows/python-publish.yaml` and PyPI release steps; `nanolayer` ships standalone Linux binaries and `SHA256SUMS` exclusively via GitHub Releases (`mamanakis/nanolayer`).

---

### Downstream `NL-*` Workaround Retirement Matrix (`fixed_in_nanolayer`)

| Workaround ID | Retired Downstream Workaround | Native Resolution in `nanolayer` | `fixed_in_nanolayer` |
|---|---|---|---|
| `NL-ARCH-X86` | Custom `--asset-regex` for 64-bit Linux releases using bare `x86` asset names | Conditional bare `x86` -> `x86_64` fallback when no explicit 64-bit x86 sibling asset exists in the release. | `v1.0.0` |
| `NL-LIBC-MUSL` | Custom Alpine/musl asset regexes and GoReleaser `64bit` regex overrides | Target `/etc/alpine-release` + `/lib/ld-musl-*.so*` loader detection (working inside frozen PyInstaller binaries across Alpine, Void musl, and Chimera) and standalone `64bit` -> `x86_64` mapping. | `v1.0.0` |
| `NL-COMPACT-ARCH` | Custom `--asset-regex` for compact `<os><arch>` tokens (`linuxamd64`, `linuxarm64`) or `_static` builds | Automatic `<os><arch>` token normalization and `static` build preference on stem-identical candidates. | `v1.0.0` |
| `NL-BUILD-DEPS` | Manual shell `install` + `purge` wrappers for temporary compilers and distro package-rename `if` blocks | Built-in `--ephemeral` helper lifecycle, `pkgA|pkgB` candidate probing, and `nanolayer install pkg` cross-distro dispatch. | `v1.0.0` |

### `v1.0.0` CLI Contract & Scope Notes

- **Frozen Subcommands**: `nanolayer install` locks all 10 subcommands (`pkg`, `apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`, `gh-release`, `devcontainer-feature`).
- **Preserved Drop-In Flags**: `--clean-ppas / --no-clean-ppas`, `--clean-cache / --no-clean-cache`, and `--preserve-apt-list / --no-preserve-apt-list` on `apt-get` / `apt` / `aptitude` (plus `--preserve-apk-cache` and `--preserve-sync-db`) remain supported for backwards-compatible Dev Container Feature execution.
- **Wave 0 Feature Boundary**: Language/ecosystem package managers (`npm`, `pipx`, `asdf`, `homebrew`) are intentionally scoped to downstream Wave 0 Dev Container Features rather than `nanolayer` CLI subcommands.
