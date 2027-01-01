# Downstream Dev Container Features Repository Migration Plan

This document analyzes all **647 `ghcr.io/` feature references** across `mamanakis/devcontainers-features` and lays out a phased migration path toward **native `nanolayer` installers** (`nanolayer_gh_release`, `nanolayer_install_pkg`) where possible and **in-repo `:1` ecosystem base features** (`sdkman-package:1`, `npm-package:1`, `pipx-package:1`, `asdf-package:1`, `homebrew-package:1`, `uv-package:1`, `cargo-package:1`, `go-package:1`, `mise-package:1`, `conda-package:1`, `pipenv-package:1`) everywhere else.

---

## 1. Executive Summary & Target State

1. **Zero Missing Package Ecosystems**: Every recurring package source in the 647-reference audit maps cleanly to either native `nanolayer` commands (`gh-release`, `pkg`) or the 15 starter templates under [`docs/templates/`](templates/).
2. **Eliminate Third-Party Personal OCI Dependencies**: Roughly **one-third of all `ghcr.io/` calls (~220+ references across ~55 JVM features)** chain `devcontainers/features/java:1.2.1` + `ebaskoro/devcontainer-features/sdkman:1.0.0` + `mamanakis/devcontainers-features/bash-command:1.0.6` (plus `meaningful-ooo/devcontainer-features/homebrew:2.0.3` inside `homebrew-package`). Publishing `sdkman-package:1` (with `jdkVersion` support) and the self-contained `homebrew-package:1` eliminates every external personal namespace dependency and collapses 3 OCI pulls per JVM tool into 1.
3. **Prefer Direct `nanolayer` Calls Over Nested OCI Wrappers**:
   - Single-binary GitHub Release wrappers (~205 features) move from `devcontainer-feature ".../gh-release:1.0.31"` to direct `nanolayer_gh_release` (skipping GHCR round-trips and `bash` bootstrap on Alpine).
   - Non-PPA OS package wrappers (~20 features) move from `devcontainer-feature ".../apt-get-packages:1.0.12"` to direct `nanolayer_install_pkg "pkgA|pkgB"` (unlocking Alpine, RHEL/Fedora, Arch, and openSUSE support).
   - `asdf`, `homebrew`, and `bash-command` features whose upstream projects now publish precompiled Linux GitHub Releases are promoted directly to `nanolayer_gh_release`.

---

## 2. Quantitative Audit of Existing `ghcr.io/` References

| Current `ghcr.io/` Reference | Approx. Refs | Current Usage Pattern | Target Architecture |
|:---|---:|:---|:---|
| `mamanakis/devcontainers-features/gh-release:1.0.31` | ~205 | Thin wrappers pulling `gh-release` from GHCR on every install | **Direct `nanolayer_gh_release`** (or `gh-release:1` only when exposing `assetRegex`/`prerelease` options) |
| `ebaskoro/devcontainer-features/sdkman:1.0.0` | ~116 | Third-party SDKMAN bootstrap across ~55 JVM features (`install.sh` + `installsAfter`) | **Retire completely** -> in-repo `mamanakis/devcontainers-features/sdkman-package:1` |
| `mamanakis/devcontainers-features/npm-package:1.1.4` | ~90 | Global npm CLI wrappers pinned to patch `1.1.4` | **In-repo `npm-package:1`** via `nanolayer_devcontainer_feature` |
| `mamanakis/devcontainers-features/bash-command:1.0.6` | ~71 | ~50x running `sdk install` after `ebaskoro/sdkman`; ~20x custom download/install snippets | **Retire ~50x** via `sdkman-package:1`; refactor ~20x to `nanolayer_gh_release`, `nanolayer_download`, or `nanolayer_exec` |
| `mamanakis/devcontainers-features/pipx-package:1.1.17` | ~58 | Isolated Python CLI wrappers pinned to patch `1.1.17` | **In-repo `pipx-package:1`** (or `uv-package:1` for net-new Python tools) |
| `devcontainers/features/java:1.2.1` & `:1` | ~56 | Invoked inside JVM thin features to provision a JDK before `sdk install` | **Handled natively by `sdkman-package:1`** via `--option jdkVersion="${JDKVERSION:-latest}"` (keep `java` only in `installsAfter`) |
| `mamanakis/devcontainers-features/asdf-package:1.1.5` | ~54 | `asdf` plugin wrappers pinned to patch `1.1.5` | **Triage**: promote to `nanolayer_gh_release` if upstream ships Linux binaries; otherwise **in-repo `asdf-package:1`** |
| `mamanakis/devcontainers-features/homebrew-package:1.0.17` | ~21 | Linuxbrew formula wrappers (`glibc` only) | **Triage**: promote to `nanolayer_gh_release` where possible (adds `musl`/Alpine support); otherwise **in-repo `homebrew-package:1`** |
| `mamanakis/devcontainers-features/apt-get-packages:1.0.12` | ~20 | Debian-only OS package wrappers & prerequisites | **Direct `nanolayer_install_pkg "pkgA\|pkgB"`** (`apt-packages:1` / `apt-get-packages:1` only when Ubuntu PPAs are needed) |
| `meaningful-ooo/devcontainer-features/homebrew:2.0.3` | 1 | Legacy upstream bootstrap inside `src/homebrew-package` | **Retire completely** -> self-contained `devcontainer-feature-homebrew-package` starter |
| `devcontainers/features/{node,python,go,dotnet,docker-in-docker}` | 7 | `installsAfter` ordering hints + 1 `.NET` tool dependency | Keep major tags in `installsAfter`; no dedicated `.NET` starter needed for a single feature |

---

## 3. Target Migration Decision Tree

Evaluate each downstream feature in order from top to bottom:

```mermaid
flowchart TD
    Start["Downstream Thin Feature"] --> Q1{"Publishes precompiled Linux binaries on GitHub Releases?<br/>(Verify via: nanolayer install gh-release ... --dry-run --json)"}
    Q1 -->|"Yes (gh-release, eligible asdf/brew/bash-command)"| P1["Pattern A: Direct nanolayer_gh_release<br/>(Zero GHCR pull, glibc + musl, ~13 lines)"]
    Q1 -->|"No"| Q2{"Installs OS distro packages without Ubuntu PPAs?"}
    Q2 -->|"Yes (legacy apt-get-packages)"| P3["Pattern C: Direct nanolayer_install_pkg 'pkgA|pkgB'<br/>(Cross-distro apt/apk/dnf/pacman/zypper, ~13 lines)"]
    Q2 -->|"No"| Q3{"JVM SDK / CLI currently chaining<br/>java + ebaskoro/sdkman + bash-command?"}
    Q3 -->|"Yes (~55 JVM features)"| P2A["Pattern B (SDKMAN): sdkman-package:1<br/>(--option candidate=... --option version=... --option jdkVersion=...)"]
    Q3 -->|"No"| Q4{"Language / runtime ecosystem package?<br/>(npm, pipx, uv, cargo, go, asdf, homebrew, mise, conda, pipenv)"}
    Q4 -->|"Yes"| P2B["Pattern B (Ecosystem): <ecosystem>-package:1<br/>via nanolayer_devcontainer_feature + zero-branch passthrough"]
    Q4 -->|"Custom script (bash-command)"| P4["Direct POSIX sh + library_scripts.sh<br/>(nanolayer_download + nanolayer_install_pkg + nanolayer_exec + nanolayer_env_export)"]
```

---

## 4. Phased Rollout Roadmap

### Pre-Flight: Publish `nanolayer` Release (`v1.1.0`)

Before rolling out Wave 0 ecosystem starters (`homebrew-package`, `sdkman-package`, `pipx-package`, `npm-package`, `asdf-package`, etc.) that invoke `nanolayer_exec`, `nanolayer_download`, and `nanolayer_env_export`:

1. Tag and publish `nanolayer` `v1.1.0` on `https://github.com/mamanakis/nanolayer/releases` (all 4 `gnu`/`musl` x `x86_64`/`aarch64` archives + `SHA256SUMS`).
2. Bump `NANOLAYER_MIN_VERSION="${NANOLAYER_MIN_VERSION:-v1.1.0}"` in canonical `library_scripts.sh` and `ensure_nanolayer nanolayer_location "v1.1.0"` across templates.

*(Note: Wave 1 Pattern A `nanolayer_gh_release` and Pattern C `nanolayer_install_pkg` features only use subcommands already shipped in `nanolayer v1.0.0`, so they can be tested immediately.)*

---

### Wave 0: Publish In-Repo Base Package Manager Features (`:1`)

Copy and publish the 15 base starter templates from [`docs/templates/`](templates/) into `mamanakis/devcontainers-features/src/`:

| Wave 0 Feature (`src/<id>`) | Key Upgrade Unlocked for Downstream Thin Features |
|:---|:---|
| **`sdkman-package`** *(new in-repo feature)* | Replaces `ebaskoro/devcontainer-features/sdkman:1.0.0` + `devcontainers/features/java:1.2.1` + `bash-command:1.0.6`. Supports `candidate`, `version`, and `jdkVersion` (`"none"`, `"latest"`, `"21-tem"`, `"17-tem"`), non-root `nanolayer_exec`, `JAVA_HOME`/`MAVEN_HOME`/`GRADLE_HOME` persistence, and `$SDKMAN_DIR/archives` cleanup. |
| **`homebrew-package`** | Replaces `meaningful-ooo/devcontainer-features/homebrew:2.0.3` with a shallow `Homebrew/brew` bootstrap, `HOMEBREW_NO_AUTO_UPDATE=1`, `nanolayer_exec --provision-user linuxbrew`, and non-root bottle/cache pruning. |
| **`pipx-package` & `npm-package`** | Shared non-root `/opt/pipx` and `/usr/local` prefixes, isolated ephemeral caches, login/interactive `PATH` hooks, and updated `library_scripts.sh` (`>=` version reuse so nested calls never re-download `nanolayer`). |
| **`asdf-package`** | Standalone Go `asdf` (`>= 0.16`) via `gh-release` (`asdf set -u` + legacy `asdf global` compatibility), `/opt/asdf/shims` export, and download cache cleanup. |
| **`gh-release`, `apt-packages`, `apt-get-packages`, `aptitude-packages`** | Input token validation (`validate_csv_tokens`), `pkgA\|pkgB` fallbacks, `--ephemeral` build-helper purging, and noninteractive `aptitude` dpkg/debconf guards. |
| **`uv-package`, `mise-package`, `cargo-package`, `go-package`, `conda-package`, `pipenv-package`** | Ready-to-use `:1` base features for Rust crates (`cargo-binstall`), Go CLIs (`-ldflags="-s -w"`), Miniforge (`conda-forge`), `uv tool`, `mise`, and `pipenv`. |

---

### Wave 1: Native `nanolayer_gh_release` & `nanolayer_install_pkg` Migrations (~225 Features)

1. **~205 `gh-release` Thin Features** (see [`docs/templates/thin-features/{grype,worktrunk,xmrig}/`](templates/thin-features/)):
   - Replace `devcontainer-feature "ghcr.io/mamanakis/devcontainers-features/gh-release:1.0.31"` with `nanolayer_gh_release "<owner>/<repo>" "<binaries>" --version "${VERSION:-latest}"`.
   - Audit custom `--asset-regex` flags with `nanolayer install gh-release <owner>/<repo> <binaries> --dry-run --json` and delete retired `NL-ARCH-X86`, `NL-LIBC-MUSL`, and `NL-COMPACT-ARCH` regex workarounds (like `worktrunk`'s `assetRegex`).
2. **~20 `apt-get-packages` OS Thin Features** (see [`docs/templates/thin-features/netcat/`](templates/thin-features/netcat/)):
   - Replace `devcontainer-feature "ghcr.io/mamanakis/devcontainers-features/apt-get-packages:1.0.12"` with `nanolayer_install_pkg "<debian_pkg>|<rpm_pkg>|<arch_pkg>"` using `|` fallback candidates where package names differ across distros.

---

### Wave 2: JVM / SDKMAN Consolidation (~55 Features, ~220+ `ghcr.io/` Refs Retired)

Refactor every feature currently referencing `ghcr.io/ebaskoro/devcontainer-features/sdkman:1.0.0` (such as `maven`, `gradle`, `kotlin`, `ant`, `sbt`, `groovy`, `grails`, `jbang`, `micronaut`, `quarkus`, `springboot`, `leiningen`, `visualvm`, etc.) using [`docs/templates/thin-features/maven/`](templates/thin-features/maven/):

- **Before (3 sequential OCI feature pulls + external namespace)**:
  1. `ghcr.io/devcontainers/features/java:1.2.1` (`--option version="$JDKVERSION"`)
  2. `ghcr.io/ebaskoro/devcontainer-features/sdkman:1.0.0` (`--option candidate="maven" --option version="$VERSION"`)
  3. `ghcr.io/mamanakis/devcontainers-features/bash-command:1.0.6` (custom `sdk` / `ln -s` glue)
- **After (1 in-repo `:1` OCI feature call)**:
  ```sh
  nanolayer_devcontainer_feature \
      "ghcr.io/mamanakis/devcontainers-features/sdkman-package:1" \
      --option candidate="maven" \
      --option version="${VERSION:-}" \
      --option jdkVersion="${JDKVERSION:-latest}"
  ```
- **Backwards Compatibility Preserved**:
  - `jdkVersion="latest"` (default in thin JVM features) installs SDKMAN's default stable JDK only when `java` is not already present on the base image, preventing duplicate 200 MB JDK downloads on `devcontainers/java` images.
  - `jdkVersion="21-tem"` (or `"17-tem"`, `"21"`) resolves and installs that specific JDK vendor/version via SDKMAN and exports `JAVA_HOME` + `PATH`.
  - `jdkVersion="none"` skips JDK provisioning completely.

---

### Wave 3: Ecosystem `:1` Modernization & `asdf` / `homebrew` / `bash-command` Triage (~240 Features)

1. **`npm-package` (~90 features) & `pipx-package` (~58 features)** (see [`renovate-cli`](templates/thin-features/renovate-cli/) & [`yamllint`](templates/thin-features/yamllint/)):
   - Replace hardcoded `:1.1.4` and `:1.1.17` patch pins with `:1` via `nanolayer_devcontainer_feature`.
   - Fix copy-pasted `isort` descriptions in `devcontainer-feature.json` and optionally expose passthrough options (`ignoreScripts`, `injections`, `includeDeps`, `interpreter`).
2. **`asdf-package` (~54 features) & `homebrew-package` (~21 features)** (see [`elixir`](templates/thin-features/elixir/)):
   - First check if upstream now publishes precompiled `x86_64`/`aarch64` Linux releases on GitHub (`nanolayer install gh-release <owner>/<repo> <bin> --dry-run --json`). If **yes**, promote the feature to **Pattern A (`nanolayer_gh_release`)**—dropping heavy `Homebrew` git clones or `asdf` plugin dependencies and adding `musl`/Alpine support.
   - If **no** (for example `elixir`, `erlang`, `ruby`/source plugins, or macOS/glibc-only formulae), switch the hardcoded `:1.1.5` / `:1.0.17` tag to `:1` (`asdf-package:1` or `homebrew-package:1`).
3. **Remaining ~20 Non-SDKMAN `bash-command:1.0.6` Features**:
   - Promote GitHub-hosted binaries to `nanolayer_gh_release`.
   - For custom installer scripts or single-file HTTPS downloads, replace `bash-command:1.0.6` with direct POSIX `sh` calls in `install.sh` using `nanolayer_install_pkg`, `nanolayer_download`, `nanolayer_exec`, and `nanolayer_env_export`.

---

## 5. Downstream Verification & Completion Audit Gates

Run these checks in `mamanakis/devcontainers-features` after each migration batch:

```sh
# 1. Confirm zero third-party personal OCI namespaces remain
rg "ghcr\.io/(ebaskoro|meaningful-ooo)/" src

# 2. Confirm zero hardcoded patch pins remain on in-repo base features
rg -g "install.sh" "ghcr\.io/mamanakis/devcontainers-features/[a-z0-9-]+:[0-9]+\.[0-9]+" src

# 3. Confirm zero redundant bash-command calls remain
rg "devcontainers-features/bash-command" src

# 4. Verify all library_scripts.sh copies are byte-identical and all .sh scripts keep LF endings
# (using sync_templates.py adapted for src/*)
```
