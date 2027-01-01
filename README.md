# Nanolayer CLI

`nanolayer` helps keep container layers as small as possible by automatically cleaning up package manager caches, temporary PPA dependencies, and installation leftovers within a single `RUN` layer.

## Installation

### Standalone Binary (Recommended for Dockerfiles & Devcontainer Features)

Prebuilt standalone Linux binaries are published on [GitHub Releases](https://github.com/mamanakis/nanolayer/releases) for both `glibc` (Debian, Ubuntu, RHEL/Fedora, SUSE, Arch, Wolfi, etc.) and `musl` (Alpine) across `x86_64` and `aarch64`:

| Target Triple | Architecture | Libc / Distro |
|:---|:---|:---|
| `nanolayer-x86_64-unknown-linux-gnu.tgz` | `x86_64` (`amd64`) | `glibc` (Debian, Ubuntu, RHEL, SUSE, Arch, Wolfi, etc.) |
| `nanolayer-x86_64-unknown-linux-musl.tgz` | `x86_64` (`amd64`) | `musl` (Alpine) |
| `nanolayer-aarch64-unknown-linux-gnu.tgz` | `aarch64` (`arm64`) | `glibc` (Debian, Ubuntu, RHEL, SUSE, Arch, Wolfi, etc.) |
| `nanolayer-aarch64-unknown-linux-musl.tgz` | `aarch64` (`arm64`) | `musl` (Alpine) |

Each release also publishes a `SHA256SUMS` manifest alongside the archives so Dockerfiles and scripts can verify downloads via `sha256sum -c`.

## Why Nanolayer?

Standard `apt-get` commands leave package index lists in `/var/lib/apt/lists` unless manually cleaned:

```dockerfile
FROM python:3.14-slim-bookworm

RUN apt-get -y update && apt-get install -y --no-install-recommends htop
```
Layer size: **~22 MB**

With `nanolayer`, previous cache states are preserved and restored automatically, and temporary PPA packages (such as `software-properties-common`) are purged once installation finishes:

```dockerfile
FROM python:3.14-slim-bookworm

RUN uname_m="$(uname -m)" && \
    case "$uname_m" in \
      x86_64) arch="x86_64" ;; \
      aarch64|arm64) arch="aarch64" ;; \
      *) echo "Unsupported arch: $uname_m" >&2; exit 1 ;; \
    esac && \
    curl -sfL "https://github.com/mamanakis/nanolayer/releases/latest/download/nanolayer-${arch}-unknown-linux-gnu.tgz" | tar fxvz - -C /tmp && \
    chmod 755 /tmp/nanolayer && \
    /tmp/nanolayer install apt-get htop && \
    rm /tmp/nanolayer
```
Layer size: **~1.6 MB**

## Supported Installers & CLI Usage

### 1. GitHub Releases (`gh-release`)

Automatically resolves the latest (or specified) release tag, selects the matching Linux architecture/libc asset, verifies GitHub `sha256:` asset digests when published, extracts archives or compressed binaries (`.gz`, `.bz2`, `.xz`, `.zst`, `.tar.zst`, `.zip`), and installs executables to `/usr/local/bin` (and multi-file libraries to `/usr/local/lib`):

```shell
# Install a single binary from the latest stable GitHub release
nanolayer install gh-release cli/cli gh

# Install multiple binaries from a single release archive
nanolayer install gh-release bufbuild/buf buf,protoc-gen-buf-lint

# Pin version, allow prereleases, or filter tags/assets via regex
nanolayer install gh-release bitwarden/clients bw \
  --release-tag-regex 'cli\-' \
  --asset-regex '^bw-oss-' \
  --version latest \
  --force

# Rootlessly probe tag and winning asset resolution without downloading or installing
nanolayer install gh-release cli/cli gh --dry-run --json
```

Key options:
- `--version TEXT`: Release version to install (default: `latest`).
- `--prerelease / --no-prerelease`: Allow pre-release versions when resolving `latest` (default: `--no-prerelease`).
- `--release-tag-regex TEXT`: Filter Git tags / release names by regex.
- `--asset-regex TEXT`: Filter release asset filenames by regex.
- `--bin-location TEXT`: Target binary directory (default: `/usr/local/bin`).
- `--lib-location TEXT`: Target library directory for multi-file archives (default: `/usr/local/lib`).
- `--lib-name TEXT`: Subdirectory name under `--lib-location` (defaults to the first binary name).
- `--force`: Overwrite existing target binaries/libraries.
- `--dry-run`: Resolve the tag and winning asset without requiring root privileges, downloading payloads, or writing to `--bin-location`.
- `--json`: Output `--dry-run` resolution metadata (`repo`, `binary_names`, `tag`, `asset_name`, `browser_download_url`, `size`, `digest`) as JSON (requires `--dry-run`).
- `--no-filter-assets-by-architecture` / `--no-filter-assets-by-platform` / `--no-filter-assets-by-misc` / `--no-filter-assets-by-bitness`: Disable specific built-in asset filters.

`latest` looks only in the requested tag family. By default it selects the latest
stable candidate, and only falls back to a prerelease when no stable release has
ever been published in that tag family. `--prerelease` includes prereleases in
the candidates even when stable releases exist; an explicit prerelease version pin
does not require it. Git tags can only be checked by name; GitHub release
metadata is used to exclude drafts and, for stable `latest`, prereleases.

`--asset-regex` narrows filenames; even a unique match must pass enabled checks.
`--no-filter-assets-by-architecture` disables architecture checks and preferences;
`--no-filter-assets-by-bitness` disables explicit bitness checks;
`--no-filter-assets-by-platform` disables OS and ABI checks and platform, ABI, and
distro preferences; `--no-filter-assets-by-misc` disables sidecar and package
exclusions (it does not add support for installing packages). Use these switches
only if you have independently verified the selected asset.

Compact `<os><arch>` tokens (such as `linuxamd64` and `linuxarm64`) and
`manylinux`/`musllinux` wheel-style platform markers are recognized. Bare `arm`
is not treated as ARM64. Bare `x86` is treated as 32-bit `i386` when an explicit
64-bit `x86_64`/`amd64`/`x64` asset exists in the release (or when marked 32-bit),
and as `x86_64` only when no explicit 64-bit x86 sibling asset is published.
Explicit GNU/glibc names (including `manylinux`) are rejected on known musl
targets (detected via `ID=alpine`, `/etc/alpine-release`, or `/lib/ld-musl-*.so*`
for musl distros such as Void musl and Chimera). On glibc, a musl label alone does not prove a dynamic
musl dependency, so such builds remain eligible but rank behind matching glibc or
ABI-neutral names. Unmarked Linux payloads and portable scripts remain eligible
when no marker rules them out; absence of a marker is not proof of compatibility
or static linking. Selection uses filenames, not an ELF or archive-content
compatibility check.

When surviving candidates differ only by a `static` marker (for example
`tool_linux_amd64_static` vs. `tool_linux_amd64`), the `static` build is
preferred. On format-only ties for the same target stem, `.tar.gz`/`.tgz` is
preferred, followed by `.zip`, `.tar.xz`/`.txz`, `.tar.bz2`/`.tbz2`, and
`.tar.zst`/`.tzst`. Other variants (for example baseline, profiling, or FIPS)
are not ranked; if multiple variants survive, use `--asset-regex` to name the
intended asset. Multiple executable names in one command must come from a single
archive; nanolayer checks the archive for those members. If filenames indicate
separate components, install them in separate commands, or use `--asset-regex`
to point to a verified shared archive if one exists.

### 2. Cross-Distro Packages (`pkg`), `|` Fallbacks & `--ephemeral` Build Helpers

`nanolayer install pkg` auto-detects the container's Linux distribution via `/etc/os-release` (falling back with a warning to probing `PATH` on unrecognized derivatives) and dispatches to `apt-get`, `apk`, `dnf`, `pacman`, or `zypper`:

```shell
# Auto-dispatch across Debian/Ubuntu, Alpine/Wolfi, RHEL/Fedora, Arch, or SUSE
nanolayer install pkg ca-certificates,curl

# Resolve the first available candidate across distro/release package renames
nanolayer install pkg 'gpg|gnupg2,netcat-openbsd|netcat'

# Install temporary build helpers and purge newly added ones in the same RUN layer
nanolayer install pkg python3 --ephemeral gcc,make,python3-dev
```

All distro subcommands (`pkg`, `apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`) support:
- **`pkgA|pkgB` fallback candidates**: Probes alternatives in order and installs the first available package (failing clearly only if none exist).
- **`--ephemeral TEXT`**: Comma-separated temporary build helpers; pre-installed packages are left untouched, while newly installed helpers are purged before layer completion.

### 3. Debian / Ubuntu Packages (`apt-get`, `apt`, `aptitude`)

Installs packages with `--no-install-recommends` (for `apt-get` and `apt`), cleans archives, removes temporary PPAs and PPA helper packages, and restores `/var/lib/apt/lists` to its pre-run state by default:

```shell
nanolayer install apt-get 'jq,netcat-openbsd|netcat-traditional'
nanolayer install apt git --ppas ppa:git-core/ppa
nanolayer install aptitude git --ppas ppa:git-core/ppa --force-ppas-on-non-ubuntu
```

Key options:
- `--ppas TEXT`: Comma-separated list of PPAs to add before installing.
- `--force-ppas-on-non-ubuntu / --no-force-ppas-on-non-ubuntu`: Allow PPA installation on non-Ubuntu Debian derivatives (default: `--no-force-ppas-on-non-ubuntu`).
- `--clean-ppas / --no-clean-ppas`: Remove added PPAs after installation completes (default: `--clean-ppas`; temporary PPA helper packages are always purged).
- `--clean-cache / --no-clean-cache`: Clean downloaded package archives during session cleanup (default: `--clean-cache`).
- `--preserve-apt-list / --no-preserve-apt-list`: Snapshot and restore `/var/lib/apt/lists` to its pre-run state (default: `--preserve-apt-list`).
- `--ephemeral TEXT`: Comma-separated temporary packages to purge during cleanup.

### 4. Alpine / Wolfi Packages (`apk`)

Installs packages cleanly with `apk add --no-cache` on Alpine Linux and Wolfi / Chainguard while preserving and restoring `/var/cache/apk` (or removing `/var/cache/apk` if newly created during installation):

```shell
nanolayer install apk bash,jq,ca-certificates
```

Key options:
- `--preserve-apk-cache / --no-preserve-apk-cache`: Snapshot and restore `/var/cache/apk` to its pre-run state (default: `--preserve-apk-cache`).
- `--ephemeral TEXT`: Comma-separated temporary packages to purge during cleanup.

### 5. RHEL / Fedora / RPM Packages (`dnf`)

Installs packages cleanly on RHEL/Fedora-like Linux distributions (RHEL, Fedora, CentOS, Rocky Linux, AlmaLinux, Oracle Linux, Amazon Linux, Azure Linux / Mariner, Photon OS, Universal Blue, etc.). Automatically selects the available package manager (`dnf`, `dnf5`, `microdnf`, `tdnf`, or `yum`), disables weak dependencies (`--setopt=install_weak_deps=0`) and passes native retry flags (`--setopt=retries=<N>`) on `dnf`, `dnf5`, and `microdnf`, and cleans caches via `<pkg_manager> clean all`:

```shell
nanolayer install dnf jq,curl
```

Key options:
- `--clean-cache / --no-clean-cache`: Clean package manager caches after installation (default: `--clean-cache`).
- `--ephemeral TEXT`: Comma-separated temporary packages to purge during cleanup.

### 6. Arch Linux / Manjaro Packages (`pacman`)

Installs packages cleanly on Arch Linux and Manjaro with `pacman -Sy --noconfirm --needed`, cleans downloaded package archives in `/var/cache/pacman/pkg`, and restores `/var/lib/pacman/sync` to its pre-run state:

```shell
nanolayer install pacman jq,curl
```

Key options:
- `--clean-cache / --no-clean-cache`: Remove cached package archives from `/var/cache/pacman/pkg` (default: `--clean-cache`).
- `--preserve-sync-db / --no-preserve-sync-db`: Snapshot and restore `/var/lib/pacman/sync` to its pre-run state (default: `--preserve-sync-db`).
- `--ephemeral TEXT`: Comma-separated temporary packages to purge during cleanup.

### 7. SUSE / openSUSE Packages (`zypper`)

Installs packages cleanly on openSUSE, SLES, and SUSE BCI distributions with `zypper --non-interactive install --no-recommends` and cleans caches via `zypper --non-interactive clean --all`:

```shell
nanolayer install zypper jq,curl
```

Key options:
- `--clean-cache / --no-clean-cache`: Clean Zypper repositories and package caches after installation (default: `--clean-cache`).
- `--ephemeral TEXT`: Comma-separated temporary packages to purge during cleanup.

### 8. Dev Container Features (`devcontainer-feature`)

Downloads, configures, and runs any OCI-published [Dev Container Feature](https://containers.dev/features) directly inside a Dockerfile or container:

```shell
nanolayer install devcontainer-feature ghcr.io/devcontainers-extra/features/bash-command:1.0.0 \
  --option command="echo hello" \
  --remote-user vscode \
  --env CUSTOM_ENV="value" \
  --verbose
```

Key options:
- `--option key=value`: Feature option override (repeatable; defaults from `devcontainer-feature.json` are applied automatically).
- `--env key=value`: Extra environment variable passed to `install.sh` (repeatable).
- `--remote-user TEXT`: Target non-root user (auto-detects `vscode`, `node`, `codespace`, UID `1000`, or `root` if omitted).
- `--invoke-entrypoint`: Execute the feature's `entrypoint` script immediately after installation.
- `--verbose`: Run feature `install.sh` with `bash -x`.

Authoring or migrating a Dev Container Features repository? Copy the ready-to-use POSIX `sh` bootstrap helper (`library_scripts.sh`), the 15 base starter templates and 8 thin-feature examples under [`docs/templates/`](docs/templates/) (`gh-release`, `apt-packages`, `apt-get-packages`, noninteractive `aptitude-packages`, `homebrew-package`, `npm-package`, `pipx-package`, `pipenv-package`, `uv-package`, `asdf-package`, `mise-package`, `sdkman-package`, `cargo-package`, `go-package`, `conda-package`, plus `thin-features/`), the [Thin Features Guide](docs/thin-features.md), the [Features Migration Plan](docs/features-migration-plan.md), and the copy-pasteable [Downstream Migration Guide](docs/downstream-migration-guide.md).

### Version Flags

```shell
nanolayer --version          # Installed package version
nanolayer --release-version  # Corresponding GitHub release tag (e.g. v0.6.0)
```

## Environment Variables

| Variable | Description |
|:---|:---|
| `GITHUB_TOKEN` / `GH_TOKEN` | Optional GitHub token used to authenticate GitHub API, release asset, and `ghcr.io` OCI token requests (also reads Docker secrets at `/run/secrets/{GITHUB_TOKEN,GH_TOKEN,github_token}` and falls back unauthenticated on `HTTP 401`). `GITHUB_TOKEN` takes precedence over `GH_TOKEN`. |
| `NANOLAYER_VERBOSE` | Set to `1` to enable verbose `bash -x` execution during `devcontainer-feature` installations. |
| `NANOLAYER_PROPAGATE_CLI_LOCATION` | Propagate `NANOLAYER_CLI_LOCATION` to child feature scripts so nested features reuse the existing binary (default: `1`). |
| `NANOLAYER_CLI_LOCATION` | Explicit path to a `nanolayer` binary to expose to nested feature scripts. |
| `NANOLAYER_FORCE_CLI_INSTALLATION` | Force nested feature scripts to download a fresh `nanolayer` binary even if one is already present. |
| `NANOLAYER_HTTP_TIMEOUT` | Override socket timeout in seconds for GitHub API, release asset, and OCI registry HTTP requests (default: `30`). |
| `NANOLAYER_HTTP_RETRIES` | Override maximum retry count for transient HTTP `429`/`5xx` and network errors (default: `3`). |
| `NANOLAYER_NETWORK_RETRIES` | Override transient mirror/DNS retry count for distro package manager commands, APT `Acquire::Retries`, and DNF/microdnf `--setopt=retries=<N>` (default: `2`, APT/DNF `3`). |
| `NANOLAYER_REPO` | Override the GitHub `owner/repo` queried by `nanolayer --release-version` (default: `mamanakis/nanolayer`). |

## AI Agent Context & Skills

This repository includes structured context and task-specific playbooks for AI coding agents (Claude Code, Codex, Gemini, Cursor, Aider, etc.):

- **[AGENTS.md](AGENTS.md)**: Root router, repository map, non-negotiable invariants, and fast verification gates.
- **[`.agents/skills/use-nanolayer-cli/SKILL.md`](.agents/skills/use-nanolayer-cli/SKILL.md)**: External guide for authoring Dockerfiles and Dev Container Features with `nanolayer` (single-layer bootstrap + `SHA256SUMS` verification, subcommand flags, and `gh-release` resolution rules).
- **[`.agents/skills/develop-installers-and-resolvers/SKILL.md`](.agents/skills/develop-installers-and-resolvers/SKILL.md)**: Internal engineering playbook for adding/modifying distro installers, `LinuxInformationDesk`, `gh-release` resolvers, and `OCIFeatureInstaller`.
- **[`.agents/skills/verify-and-release/SKILL.md`](.agents/skills/verify-and-release/SKILL.md)**: Running the 4-tier `pytest` suite, building standalone PyInstaller binaries, and cutting `v*` GitHub Releases.
- **[`.agents/skills/maintain-targets-and-ci/SKILL.md`](.agents/skills/maintain-targets-and-ci/SKILL.md)**: Managing OS/Python lifecycles (`ci-targets.json` & `scripts/check_eol.py`), SHA-pinned workflows (`pinact`), Dependabot groups, and `test_release_readiness.py` guards.

## Development & Testing

For an in-depth overview of the package structure, installer internals, test harness, lifecycle policy, and CI/CD automation, see [docs/architecture.md](docs/architecture.md), [MAINTAINING.md](MAINTAINING.md), [SUPPORT.md](SUPPORT.md), [CHANGELOG.md](CHANGELOG.md), and [docs/next-steps.md](docs/next-steps.md).

Use the provided `.devcontainer` or a Python 3.12+ environment. Static checks, offline unit tests, and wheel packaging checks need neither Docker nor network access after dependency installation. Container integration and binary smoke tests require Linux + Docker + Buildx and `@devcontainers/cli`.

```shell
# Install in editable mode with dev dependencies
python3 -m pip install --no-build-isolation -e '.[dev]'

# Run static lint and type checks
python3 -m ruff check .
python3 -m mypy nanolayer tests scripts

# Run the offline unit & release-readiness suite
python3 -m pytest -m 'not (integration or packaging or binary)'

# Run offline wheel build and CLI entry-point validation
python3 -m pytest -m packaging -v tests/test_packaging.py

# Run live registry and Docker-backed installer checks
python3 -m pytest -m integration

# Build & smoke-test the standalone PyInstaller binary in a bare container
python3 -m pytest -m binary -v tests/test_binary_smoke.py

# Check tracked OS/Python targets in ci-targets.json against endoflife.date
python3 scripts/check_eol.py
```

## Rehosting & Upstream Lineage

To rehost this repository under your own GitHub namespace while preserving the `nanolayer` binary name (for Dockerfile and Dev Container Feature compatibility) and recording upstream provenance, run `scripts/relocate_repo.py`:

```shell
# Verify active repository URLs, skills, and lineage metadata have not drifted
python3 scripts/relocate_repo.py --check

# Preview all repository and lineage updates without modifying files
python3 scripts/relocate_repo.py --dry-run newguy/nlayer

# Apply the relocation across version metadata, package URLs, and docs
python3 scripts/relocate_repo.py newguy/nlayer
```

<!-- nanolayer:lineage:start -->
- **Current repository**: [mamanakis/nanolayer](https://github.com/mamanakis/nanolayer)
- **Upstream lineage**: [devcontainers-extra/nanolayer](https://github.com/devcontainers-extra/nanolayer) -> [mamanakis/nanolayer](https://github.com/mamanakis/nanolayer)
<!-- nanolayer:lineage:end -->
