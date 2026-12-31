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

---

## 2. Choosing the Right `nanolayer install` Subcommand

All package and binary list arguments are **comma-separated** (no spaces unless inside quotes, e.g., `jq,curl`). Commands must run as `root` (or under `sudo`).

| Subcommand | Target Distros | Default Layer Hygiene Behavior | Key Flags |
|---|---|---|---|
| `apt-get` / `apt` / `aptitude` | Debian, Ubuntu, Raspbian, Mint, Kali | Installs with `--no-install-recommends` (`apt-get`/`apt`), snapshots & restores `/var/lib/apt/lists`, removes added PPAs, purges temporary PPA helpers (`software-properties-common`), runs `clean`. | `--ppas ppa:org/ppa`, `--force-ppas-on-non-ubuntu`, `--no-clean-ppas`, `--no-clean-cache`, `--no-preserve-apt-list` |
| `apk` | Alpine (`musl`), Wolfi / Chainguard (`glibc`) | Runs `apk add --no-cache` and snapshots/restores `/var/cache/apk` (or deletes it if newly created). | `--no-preserve-apk-cache` |
| `dnf` | RHEL, Fedora, Alma, Rocky, CentOS, Oracle, Amazon, Azure Linux/Mariner, Photon | Auto-selects `dnf`, `dnf5`, `microdnf`, `tdnf`, or `yum`; disables weak deps where supported; runs `<mgr> clean all`. | `--no-clean-cache` |
| `pacman` | Arch Linux, Manjaro, EndeavourOS, CachyOS | Snapshots/restores `/var/lib/pacman/sync`, runs `pacman -Sy --noconfirm --needed`, cleans `/var/cache/pacman/pkg/*`. | `--no-clean-cache`, `--no-preserve-sync-db` |
| `zypper` | openSUSE Leap/Tumbleweed, SLES, SUSE BCI | Runs `zypper --non-interactive install --no-recommends` and `zypper --non-interactive clean --all`. | `--no-clean-cache` |
| `gh-release` | Any Linux (`x86_64` / `aarch64`, `glibc` / `musl`) | Resolves release tag & compatible asset, verifies GitHub `sha256:` asset digest if present, extracts `.tar.*`/`.zip`/`.gz`/`.bz2`/`.xz`/`.zst`, installs to `/usr/local/bin` (and multi-file libs to `/usr/local/lib/<lib_name>`). | `--version`, `--prerelease`, `--release-tag-regex`, `--asset-regex`, `--bin-location`, `--lib-location`, `--lib-name`, `--force`, `--no-filter-assets-by-{architecture,platform,misc,bitness}` |
| `devcontainer-feature` | Any Linux container (**requires `bash`**) | Pulls OCI feature layer, verifies `sha256:` blob digest, resolves option defaults & `_REMOTE_USER`, runs `install.sh` (`bash -i +H`), writes `containerEnv` exports to `/etc/profile.d/nanolayer-<id>.sh`. | `--option k=v` (repeatable), `--env k=v` (repeatable), `--remote-user`, `--invoke-entrypoint`, `--verbose` |

---

## 3. `gh-release` Resolution & Troubleshooting Rules

When an upstream GitHub Release fails to resolve cleanly, diagnose using these rules:

1. **Multi-product repositories (monorepos)**: Pass `--release-tag-regex` (e.g., `--release-tag-regex '^cli-'`) so `latest` scopes to that product's tags before filtering prereleases.
2. **Variant ties (`baseline`, `profile`, `fips`)**: `nanolayer` prefers `static` builds when candidates differ only by a `static` marker and breaks **format-only** ties (`.tar.gz`/`.tgz` > `.zip` > `.tar.xz`/`.txz` > `.tar.bz2`/`.tbz2` > `.tar.zst`/`.tzst`), but deliberately refuses to guess between build variants like `bun-linux-x64.zip` vs `bun-linux-x64-baseline.zip`. Disambiguate with `--asset-regex` (e.g., `--asset-regex '^bun-linux-x64\.zip$'`).
3. **Multiple binaries**: `nanolayer install gh-release owner/repo bin1,bin2` requires **both** binaries to live inside a **single shared archive** (like `bufbuild/buf`). If upstream ships separate per-binary archives (like `kubectx` and `kubens`), invoke `nanolayer install gh-release` once per binary.
4. **Alpine (`musl`) strict ABI check**: Assets explicitly labeled `gnu`/`glibc` are rejected on Alpine. On minimal Alpine containers, install `ca-certificates` first (`nanolayer install apk ca-certificates`) before HTTPS downloads, and install `bash` (`nanolayer install apk bash`) before running `devcontainer-feature`.
5. **`.zst` / `.tar.zst` archives**: Supported out-of-the-box in standalone release binaries (built on Python 3.14 `compression.zstd`). When running `nanolayer` from source on Python 3.12/3.13, ensure `zstd` CLI or `zstandard`/`backports.zstd` is available.

---

## 4. Environment Variables Reference

| Variable | Default | Effect |
|---|---|---|
| `GITHUB_TOKEN` / `GH_TOKEN` | unset (also reads `/run/secrets/{GITHUB_TOKEN,GH_TOKEN,github_token}`) | Authenticates GitHub API & GHCR token requests to avoid 60 req/hr unauthenticated rate limits; automatically falls back unauthenticated on `HTTP 401`. |
| `NANOLAYER_HTTP_TIMEOUT` | `30` | Socket timeout (seconds) for GitHub API, asset downloads, and OCI registry calls. |
| `NANOLAYER_HTTP_RETRIES` | `3` | Retry count for HTTP `429`/`5xx` (and `403` with `Retry-After`) and transient socket errors. |
| `NANOLAYER_NETWORK_RETRIES` | `2` (APT `Acquire::Retries`: `3`) | Transient mirror/DNS retry count for package manager invocations. |
| `NANOLAYER_VERBOSE` | `""` | Set to `"1"` to run `devcontainer-feature` `install.sh` with `bash -x`. |
| `NANOLAYER_PROPAGATE_CLI_LOCATION` | `"1"` | Exposes `NANOLAYER_CLI_LOCATION` (defaults to `sys.executable` when frozen) so nested features reuse the binary instead of re-downloading. |
| `NANOLAYER_FORCE_CLI_INSTALLATION` | `""` | Forwarded to child features to force fresh CLI downloads when set. |
| `NANOLAYER_REPO` | `mamanakis/nanolayer` | Overrides the GitHub `owner/repo` queried by `nanolayer --release-version`. |
