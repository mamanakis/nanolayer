---
name: use-nanolayer-cli
description: Guide for external users and agents consuming nanolayer in Dockerfiles, container builds, and Dev Container Features, including binary bootstrap, SHA-256 verification, subcommand flags, gh-release resolution rules, and environment variables.
---

# Using the `nanolayer` CLI (External Consumption)

Use this skill when authoring Dockerfiles, `install.sh` scripts for Dev Container Features, or container build pipelines that invoke `nanolayer`, or when troubleshooting `gh-release` / `devcontainer-feature` behavior.

## 1. Bootstrapping the Standalone Binary in Dockerfiles

`nanolayer` publishes 4 zero-dependency Linux binaries on GitHub Releases (`https://github.com/mamanakis/nanolayer/releases`):

| Archive | Arch (`uname -m`) | Libc / Distro Family |
|---|---|---|
| `nanolayer-x86_64-unknown-linux-gnu.tgz` | `x86_64` | `glibc` (Debian, Ubuntu, RHEL/Fedora/Alma/Rocky, SUSE, Arch, Wolfi) |
| `nanolayer-x86_64-unknown-linux-musl.tgz` | `x86_64` | `musl` (Alpine) |
| `nanolayer-aarch64-unknown-linux-gnu.tgz` | `aarch64` / `arm64` | `glibc` |
| `nanolayer-aarch64-unknown-linux-musl.tgz` | `aarch64` / `arm64` | `musl` (Alpine) |

### Recommended Single-Layer Dockerfile Pattern (with Checksum Verification)

Always download, verify, run `nanolayer`, and `rm` the binary **inside the same `RUN` instruction** so the binary itself adds zero bytes to the final layer:

```dockerfile
ARG NANOLAYER_VERSION=v0.6.0
RUN set -eux; \
    uname_m="$(uname -m)"; \
    case "$uname_m" in \
      x86_64) arch="x86_64" ;; \
      aarch64|arm64) arch="aarch64" ;; \
      *) echo "Unsupported arch: $uname_m" >&2; exit 1 ;; \
    esac; \
    libc="gnu"; \
    if [ -f /etc/alpine-release ]; then libc="musl"; fi; \
    archive="nanolayer-${arch}-unknown-linux-${libc}.tgz"; \
    base_url="https://github.com/mamanakis/nanolayer/releases/download/${NANOLAYER_VERSION}"; \
    curl -sfLo "/tmp/${archive}" "${base_url}/${archive}"; \
    curl -sfLo /tmp/SHA256SUMS "${base_url}/SHA256SUMS"; \
    (cd /tmp && grep " ${archive}\$" SHA256SUMS | sha256sum -c -); \
    tar -xzf "/tmp/${archive}" -C /tmp nanolayer; \
    chmod 755 /tmp/nanolayer; \
    /tmp/nanolayer install apt-get jq,curl; \
    rm -f "/tmp/${archive}" /tmp/SHA256SUMS /tmp/nanolayer
```

*(For unpinned latest installs, use `https://github.com/mamanakis/nanolayer/releases/latest/download/...`.)*

### Starter Templates for Dev Container Feature Authors

When creating or refactoring Dev Container Features that bootstrap `nanolayer` via `install.sh`, copy the matching starter template under [`docs/templates/`](../../../docs/templates/):

- [`devcontainer-feature-gh-release`](../../../docs/templates/devcontainer-feature-gh-release/) — GitHub Release binaries (`nanolayer install gh-release`).
- [`devcontainer-feature-apt-packages`](../../../docs/templates/devcontainer-feature-apt-packages/), [`devcontainer-feature-apt-get-packages`](../../../docs/templates/devcontainer-feature-apt-get-packages/), & [`devcontainer-feature-aptitude-packages`](../../../docs/templates/devcontainer-feature-aptitude-packages/) — Debian/Ubuntu `apt`, `apt-get`, and noninteractive `aptitude` with `pkgA|pkgB` fallbacks, `--ephemeral` build helpers, and PPA cleanup.
- [`devcontainer-feature-homebrew-package`](../../../docs/templates/devcontainer-feature-homebrew-package/), [`devcontainer-feature-npm-package`](../../../docs/templates/devcontainer-feature-npm-package/), [`devcontainer-feature-pipx-package`](../../../docs/templates/devcontainer-feature-pipx-package/), [`devcontainer-feature-pipenv-package`](../../../docs/templates/devcontainer-feature-pipenv-package/), [`devcontainer-feature-uv-package`](../../../docs/templates/devcontainer-feature-uv-package/), [`devcontainer-feature-asdf-package`](../../../docs/templates/devcontainer-feature-asdf-package/), [`devcontainer-feature-mise-package`](../../../docs/templates/devcontainer-feature-mise-package/), [`devcontainer-feature-sdkman-package`](../../../docs/templates/devcontainer-feature-sdkman-package/), [`devcontainer-feature-cargo-package`](../../../docs/templates/devcontainer-feature-cargo-package/), [`devcontainer-feature-go-package`](../../../docs/templates/devcontainer-feature-go-package/), & [`devcontainer-feature-conda-package`](../../../docs/templates/devcontainer-feature-conda-package/) — Language/ecosystem installers using `nanolayer_install_pkg`, `nanolayer_exec`, `nanolayer_env_export`, and zero-residue cache cleanup.

- [`docs/templates/thin-features/`](../../../docs/templates/thin-features/), [`docs/thin-features.md`](../../../docs/thin-features.md), & [`docs/features-migration-plan.md`](../../../docs/features-migration-plan.md) — 13–20 line single-tool thin features (`grype`, `worktrunk`, `xmrig`, `yamllint`, `renovate-cli`, `maven`, `elixir`, `netcat`) using `nanolayer_gh_release`, `nanolayer_install_pkg`, and in-repo `:1` base-feature option passthrough (`nanolayer_devcontainer_feature`).

Every template ships the canonical `library_scripts.sh` providing `ensure_nanolayer` (`SHA256SUMS` verification, `NANOLAYER_CLI_LOCATION` reuse across chained features, and `EXIT` cleanup) plus `validate_csv_tokens`, `ensure_ca_certificates`, `nanolayer_install_pkg`, `nanolayer_gh_release`, `nanolayer_devcontainer_feature`, `nanolayer_download`, `nanolayer_exec`, and `nanolayer_env_export`.

---

## 2. Choosing the Right `nanolayer install` Subcommand

All package and binary list arguments are **comma-separated** (no spaces unless inside quotes, e.g., `jq,curl`). Distro package installers must run as `root` (or under `sudo`), whereas `nanolayer install gh-release` checks target directory writeability (allowing rootless installs into user-writable paths like `~/.local/bin`, as well as rootless `--dry-run [--json]`).

All distro package subcommands (`pkg`, `apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`) support **`|` fallback candidates** (e.g., `'gpg|gnupg2,netcat-openbsd|netcat'`) and **`--ephemeral`** temporary build helpers (e.g., `--ephemeral gcc,make,python3-dev`) purged in the same `RUN` layer.

| Subcommand | Target Distros | Default Layer Hygiene Behavior | Key Flags |
|---|---|---|---|
| `pkg` | Auto-detected (`apt-get`, `apk`, `dnf`, `pacman`, or `zypper` via `/etc/os-release` + `PATH` fallback) | Delegates to the detected distro installer with full cache snapshot/restore and ephemeral helper purge. | `--ephemeral`, `--no-clean-cache` |
| `apt-get` / `apt` / `aptitude` | Debian, Ubuntu, Raspbian, Mint, Kali | Installs with `--no-install-recommends` (`apt-get`/`apt`), snapshots & restores `/var/lib/apt/lists`, removes added PPAs, purges temporary PPA & `--ephemeral` helpers, runs `clean`. | `--ephemeral`, `--ppas ppa:org/ppa`, `--force-ppas-on-non-ubuntu`, `--no-clean-ppas`, `--no-clean-cache`, `--no-preserve-apt-list` |
| `apk` | Alpine (`musl`), Wolfi / Chainguard (`glibc`) | Runs `apk add --no-cache`, purges `--ephemeral` helpers, and snapshots/restores `/var/cache/apk` (or deletes it if newly created). | `--ephemeral`, `--no-preserve-apk-cache` |
| `dnf` | RHEL, Fedora, Alma, Rocky, CentOS, Oracle, Amazon, Azure Linux/Mariner, Photon | Auto-selects `dnf`, `dnf5`, `microdnf`, `tdnf`, or `yum`; disables weak deps & sets `--setopt=retries=<N>` where supported; purges `--ephemeral` helpers; runs `<mgr> clean all`. | `--ephemeral`, `--no-clean-cache` |
| `pacman` | Arch Linux, Manjaro, EndeavourOS, CachyOS | Snapshots/restores `/var/lib/pacman/sync`, runs `pacman -Sy --noconfirm --needed`, purges `--ephemeral` helpers, cleans `/var/cache/pacman/pkg/*`. | `--ephemeral`, `--no-clean-cache`, `--no-preserve-sync-db` |
| `zypper` | openSUSE Leap/Tumbleweed, SLES, SUSE BCI | Runs `zypper --non-interactive install --no-recommends`, purges `--ephemeral` helpers, and runs `zypper --non-interactive clean --all`. | `--ephemeral`, `--no-clean-cache` |
| `gh-release` | Any Linux (`x86_64` / `aarch64`, `glibc` / `musl`) | Resolves release tag & compatible asset, verifies GitHub `sha256:` asset digest if present, extracts `.tar.*`/`.zip`/`.gz`/`.bz2`/`.xz`/`.zst`, installs to `/usr/local/bin` (and multi-file libs to `/usr/local/lib/<lib_name>`). | `--version`, `--prerelease`, `--release-tag-regex`, `--asset-regex`, `--bin-location`, `--lib-location`, `--lib-name`, `--force`, `--dry-run`, `--json`, `--no-filter-assets-by-{architecture,platform,misc,bitness}` |
| `devcontainer-feature` | Any Linux container (auto-bootstraps `bash` if absent) | Pulls OCI feature layer, verifies `sha256:` blob digest, resolves option defaults & `_REMOTE_USER`, runs `install.sh` (`bash -i +H`), writes `containerEnv` exports to `/etc/profile.d/nanolayer-<id>.sh` (and hooks `/etc/bash.bashrc` / `/etc/zsh/zshrc`). | `--option k=v` (repeatable), `--env k=v` (repeatable), `--remote-user`, `--invoke-entrypoint`, `--verbose` |

### Top-Level Helper Commands (`download`, `exec`, `env-export`)

Use these built-in top-level helpers in feature scripts and Dockerfiles instead of shipping custom shell downloaders, `su -` heredocs, or `updaterc` boilerplate:

| Command | Purpose | Key Flags |
|---|---|---|
| `nanolayer download <url> <dest>` | Streams HTTPS downloads using built-in TLS + retries and atomic temp-file replacement (zero `curl`/`wget` post-bootstrap dependency). | `--sha256 <hex>`, `--mode <octal>`, `--header Name:Value` |
| `nanolayer exec -- <cmd...>` | Runs user-space ecosystems (e.g., `brew`, `makepkg`, `asdf`, `pipx`) with clean `UID`/`GID` demotion, scrubbed `SUDO_*` vars, and reset `HOME`/`USER`/`LOGNAME`. | `--user auto\|<name>`, `--provision-user <name>`, `--env KEY=VAL`, `--prepend-path DIR`, `--cwd DIR`, `--load-profile/--no-load-profile` |
| `nanolayer env-export --name <id>` | Writes idempotent exports and deduplicated `PATH` prepends to `/etc/profile.d/nanolayer-<id>.sh` + `/etc/bash.bashrc` / `/etc/zsh/zshrc` (falling back to `~/.profile` when rootless). | `--name <id>`, `--env KEY=VAL`, `--prepend-path DIR` |

### Cross-Distro, Non-Root Exec & Dry-Run Examples

```shell
# Single distro-agnostic command with '|' fallback candidates and '--ephemeral' build helpers
nanolayer install pkg 'ca-certificates,gpg|gnupg2,netcat-openbsd|netcat' --ephemeral gcc,make

# Run a root-intolerant tool as the detected remote user (or auto-create 'linuxbrew' on root-only images)
nanolayer exec --user auto --provision-user linuxbrew --prepend-path /home/linuxbrew/.linuxbrew/bin -- brew install jq

# Rootless tag + asset resolution probe (no download, no writes to /usr/local/bin)
nanolayer install gh-release cli/cli gh --dry-run --json
```

---

## 3. `gh-release` Resolution & Troubleshooting Rules

When an upstream GitHub Release fails to resolve cleanly, diagnose using these rules:

1. **Multi-product repositories (monorepos)**: Pass `--release-tag-regex` (e.g., `--release-tag-regex '^cli-'`) so `latest` scopes to that product's tags before filtering prereleases.
2. **Variant ties (`baseline`, `profile`, `fips`)**: `nanolayer` prefers `static` builds when candidates differ only by a `static` marker and breaks **format-only** ties (`.tar.gz`/`.tgz` > `.zip` > `.tar.xz`/`.txz` > `.tar.bz2`/`.tbz2` > `.tar.zst`/`.tzst`), but deliberately refuses to guess between build variants like `bun-linux-x64.zip` vs `bun-linux-x64-baseline.zip`. Disambiguate with `--asset-regex` (e.g., `--asset-regex '^bun-linux-x64\.zip$'`).
3. **Multiple binaries**: `nanolayer install gh-release owner/repo bin1,bin2` requires **both** binaries to live inside a **single shared archive** (like `bufbuild/buf`). If upstream ships separate per-binary archives (like `kubectx` and `kubens`), invoke `nanolayer install gh-release` once per binary.
4. **`musl` strict ABI check (Alpine, Void musl, Chimera)**: Assets explicitly labeled `gnu`/`glibc` are rejected on `musl` targets (detected via `ID=alpine`, `/etc/alpine-release`, or `/lib/ld-musl-*.so*`). On minimal Alpine containers, install `ca-certificates` first (`nanolayer install apk ca-certificates`) before HTTPS downloads, and install `bash` (`nanolayer install apk bash`) before running `devcontainer-feature`.
5. **`.zst` / `.tar.zst` archives**: Supported out-of-the-box in standalone release binaries (built on Python 3.14 `compression.zstd`). When running `nanolayer` from source on Python 3.12/3.13, ensure `zstd` CLI or `zstandard`/`backports.zstd` is available.

---

## 4. Environment Variables Reference

| Variable | Default | Effect |
|---|---|---|
| `GITHUB_TOKEN` / `GH_TOKEN` | unset (also reads `/run/secrets/{GITHUB_TOKEN,GH_TOKEN,github_token}`) | Authenticates GitHub API & GHCR token requests to avoid 60 req/hr unauthenticated rate limits; automatically falls back unauthenticated on `HTTP 401`. |
| `NANOLAYER_HTTP_TIMEOUT` | `30` | Socket timeout (seconds) for GitHub API, asset downloads, and OCI registry calls. |
| `NANOLAYER_HTTP_RETRIES` | `3` | Retry count for HTTP `429`/`5xx` (and `403` with `Retry-After`) and transient socket errors. |
| `NANOLAYER_NETWORK_RETRIES` | `2` (APT/DNF: `3`) | Transient mirror/DNS retry count for package manager invocations, APT `Acquire::Retries`, and DNF/microdnf `--setopt=retries=<N>`. |
| `NANOLAYER_VERBOSE` | `""` | Set to `"1"` to run `devcontainer-feature` `install.sh` with `bash -x`. |
| `NANOLAYER_PROPAGATE_CLI_LOCATION` | `"1"` | Exposes `NANOLAYER_CLI_LOCATION` (defaults to `sys.executable` when frozen) so nested features reuse the binary instead of re-downloading. |
| `NANOLAYER_FORCE_CLI_INSTALLATION` | `""` | Forwarded to child features to force fresh CLI downloads when set. |
| `NANOLAYER_REPO` | `mamanakis/nanolayer` | Overrides the GitHub `owner/repo` queried by `nanolayer --release-version`. |

---

## 5. Downstream `NL-*` Workaround Retirement & `v1.0.0` CLI Scope

Downstream Dev Container Feature repositories (such as `devcontainers-extra-features`) can retire legacy `NL-*` workarounds when targeting `nanolayer >= v1.0.0`:

| Workaround ID | Legacy Downstream Workaround | Native `nanolayer` Behavior | `fixed_in_nanolayer` |
|---|---|---|---|
| `NL-ARCH-X86` | Custom `--asset-regex` for 64-bit Linux archives labeled with bare `x86` when no `x86_64`/`amd64`/`x64` asset exists | `AssetResolver` treats bare `x86` as `i386` when an explicit 64-bit x86 sibling asset exists (or when marked 32-bit), and falls back to `x86_64` when no explicit 64-bit x86 sibling is published. | `v1.0.0` |
| `NL-LIBC-MUSL` | Manual Alpine/musl asset regexes and GoReleaser `64bit` architecture workarounds | `AssetResolver._target_abi()` checks `ID=alpine`, `/etc/alpine-release`, and `/lib/ld-musl-*.so*` / `/usr/lib/ld-musl-*.so*` (accurately detecting Void musl, Chimera, and Alpine inside frozen PyInstaller binaries), rejects GNU/glibc assets on musl, and maps standalone `64bit` tokens to `x86_64`. | `v1.0.0` |
| `NL-COMPACT-ARCH` | Custom `--asset-regex` for unseparated `<os><arch>` names (`linuxamd64`, `linuxarm64`) or manual `_static` archive selection | `COMPOUND_PLATFORM_ARCH_REGEX` normalizes compact `<os><arch>` tokens before matching, and `STATIC_TOKEN` prefers `static` builds when surviving candidates differ only by a `static` marker. | `v1.0.0` |
| `NL-BUILD-DEPS` | Ad-hoc `apt-get install` / `apt-get purge` shell wrappers for temporary compilers and distro `if/elif` blocks for renamed packages | `--ephemeral <pkg1,pkg2>` snapshots pre-existing packages and purges newly added build helpers in the same `RUN` layer across all distro installers, paired with `pkgA|pkgB` candidate fallbacks and `nanolayer install pkg` auto-dispatch. | `v1.0.0` |

### Auditing Custom `--asset-regex` Overrides Rootlessly

Before deleting a legacy `--asset-regex` override in a downstream feature, verify native resolution offline/rootlessly without downloading archives or requiring `root`:

```shell
nanolayer install gh-release <owner>/<repo> <binary_name> --dry-run --json
```

### `v1.0.0` Subcommand & Flag Reconciliation Notes

- **10 Frozen `nanolayer install` Subcommands**: `pkg`, `apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`, `gh-release`, and `devcontainer-feature`.
- **Preserved Hygiene Flags**: `--clean-ppas / --no-clean-ppas`, `--clean-cache / --no-clean-cache`, and `--preserve-apt-list / --no-preserve-apt-list` on `apt-get` / `apt` / `aptitude` (alongside `--preserve-apk-cache` on `apk` and `--preserve-sync-db` on `pacman`) remain fully supported in `v1.0.0` for zero-breakage drop-in compatibility.
- **Language Package Managers Out of Scope for CLI**: Ecosystem installers such as `npm`, `pipx`, `asdf`, and `homebrew` belong in downstream Wave 0 Dev Container Features (`npm-package`, `pipx-package`, `asdf-package`, `homebrew-package`) rather than `nanolayer install` subcommands; those features use `nanolayer install pkg` (with `--ephemeral` and `|` fallbacks) and `gh-release` for OS/binary prerequisites.
