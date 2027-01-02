# Updating & Authoring Thin Dev Container Features

Most features in a downstream Dev Container Features repository (such as `grype`, `worktrunk`, `xmrig`, `yamllint`, `renovate-cli`, `maven`, `elixir`, or `netcat`) are **thin features**: small 13–20 line wrappers that bind a single upstream CLI tool to one of `nanolayer`'s native installers or in-repo `:1` ecosystem base features.

This guide explains how to modernize thin features so their `install.sh` scripts stay minimal while inheriting non-root execution (`nanolayer_exec`), login/interactive `PATH` persistence (`nanolayer_env_export`), input validation, and zero-residue cache cleanup from the 15 base starter templates. For the full repository-wide audit and rollout sequence, see [`docs/features-migration-plan.md`](features-migration-plan.md).

---

## 1. Decision Matrix: Which Thin-Feature Pattern Should You Use?

| Tool Source | Recommended Pattern | `install.sh` Length | Why Choose This Pattern |
|:---|:---|:---|:---|
| **GitHub Release binary** (`grype`, `worktrunk`, `xmrig`, plus eligible `asdf`/`homebrew`/`bash-command` tools) | **Pattern A — Direct `nanolayer_gh_release`** | ~13 lines | Invokes `nanolayer install gh-release` directly after auto-checking `ca-certificates`. Skips the extra `ghcr.io` OCI pull, runs on bare Alpine `ash` without installing `bash`, and works immediately against `nanolayer >= v1.0.0`. |
| **Language / runtime / JVM ecosystem package** (`yamllint` via `pipx`, `renovate-cli` via `npm`, `maven` via `sdkman`, `elixir` via `asdf`, `ruff` via `uv`, `just` via `cargo`, `shfmt` via `go`) | **Pattern B — In-Repo Base-Feature Delegation (`nanolayer_devcontainer_feature ".../<base>:1"`)** | ~18–20 lines | Delegates to the shared in-repo `<ecosystem>-package:1` OCI feature using a floating `:1` major tag and forwards extra options (`jdkVersion`, `injections`, `ignoreScripts`, `extraPackages`, etc.) without local `if` checks. |
| **OS distro package without Ubuntu PPAs** (`netcat`, `tmux`, `bind-utils`, etc. formerly using `apt-get-packages:1.0.12`) | **Pattern C — Direct `nanolayer_install_pkg`** | ~13 lines | Calls `nanolayer install pkg "pkgA\|pkgB"` directly—skipping the GHCR OCI pull while adding Alpine, RHEL/Fedora, Arch, and openSUSE support with automatic OS cache restoration. |
| **GitHub Release binary exposing optional `assetRegex` / `prerelease` / `force` / `binLocation` options** | **Pattern B — Base-Feature Delegation (`gh-release:1`)** | ~18–20 lines | Lets `OCIFeatureInstaller` resolve empty `""` passthrough options back to `gh-release`'s defaults without writing `if [ -n ... ]` branches in the thin feature. |

---

## 2. How Zero-Boilerplate Option Passthrough Works

When delegating to a base feature via `nanolayer_devcontainer_feature` (`nanolayer install devcontainer-feature`), you **never** need shell `if` statements to guard unset or default options:

1. **Empty Strings Resolve to Base Feature Defaults**: In `OCIFeatureInstaller._resolve_options()`, any `--option key=""` automatically falls back to `default` in the target base feature's `devcontainer-feature.json` (for example, `version=""` resolves to `"latest"`, and `includeDeps=""` resolves to `false`).
2. **Centralized Flag-Injection & Token Validation**: Every base starter template (`pipx-package`, `npm-package`, `uv-package`, `cargo-package`, etc.) runs `validate_csv_tokens` and rejects leading `-` flags internally, so thin features do not duplicate validation logic.
3. **Single Binary Download & `_REMOTE_USER` Propagation**: `ensure_nanolayer` exports `NANOLAYER_CLI_LOCATION` and `OCIFeatureInstaller` forwards `_REMOTE_USER` / `_REMOTE_USER_HOME` (and `GITHUB_TOKEN` via environment, never logged on the command line). Once the base feature uses the updated `library_scripts.sh`, nested features reuse the same `nanolayer` binary with zero extra downloads.

### Passthrough Options Available per Base Feature

Expose only the subset of options that make sense for your tool in its `devcontainer-feature.json`, then pass `--option <name>="${<UPPER_NAME>:-}"` unconditionally:

| Base Feature (`:1`) | Fixed Option in Thin `install.sh` | Useful Optional Passthroughs (`--option name="${NAME:-}"`) |
|:---|:---|:---|
| `pipx-package:1` | `--option package="<pkg>"` | `version`, `injections`, `includeDeps`, `interpreter` |
| `uv-package:1` | `--option package="<pkg>"` | `version`, `withPackages`, `python` |
| `npm-package:1` | `--option package="<pkg>"` | `version`, `ignoreScripts`, `prefix` |
| `cargo-package:1` | `--option package="<crate>"` | `version`, `features`, `locked`, `preferBinstall` |
| `go-package:1` | `--option package="<module>"` | `version`, `stripSymbols`, `cgoEnabled` |
| `mise-package:1` | `--option tool="<tool>"` | `version`, `extraPackages` |
| `asdf-package:1` | `--option plugin="<plugin>"` | `version`, `pluginRepo`, `extraPackages` |
| `homebrew-package:1` | `--option package="<formula>"` | `version`, `shallowInstall`, `flags` |
| `sdkman-package:1` | `--option candidate="<cand>"` | `version`, `jdkVersion` (`"latest"`, `"21-tem"`, `"none"`) |
| `pipenv-package:1` | `--option package="<pkg>"` | `version`, `python`, `venvInProject` |
| `conda-package:1` | `--option package="<pkg>"` | `version`, `channel`, `envName` |
| `gh-release:1` | `--option repo="<owner/repo>"` + `--option binaryNames="<bins>"` | `version`, `assetRegex`, `releaseTagRegex`, `prerelease`, `force`, `binLocation` |

---

## 3. Before & After Walkthrough (Reference Thin Templates)

Ready-to-compare reference implementations for all eight thin-feature patterns live under [`docs/templates/thin-features/`](templates/thin-features/):

| Thin Feature | Legacy Issues Fixed | Modernized Template Path |
|:---|:---|:---|
| **`grype`** | Replaced `set -e` + `. ./library_scripts.sh` + unquoted `$nanolayer_location`, `v0.8.0` pin, and `gh-release:1.0.31` OCI pull with 13-line direct `nanolayer_gh_release "anchore/grype" "grype"`. | [`docs/templates/thin-features/grype/`](templates/thin-features/grype/) |
| **`worktrunk`** | Retired obsolete `--option assetRegex='worktrunk.*(tar).*'` (`nanolayer >= v1.0.0` excludes `.sha256` sidecars and prefers matching arch/ABI `.tar.xz` archives natively), switched to `nanolayer_gh_release`, and populated empty `installsAfter`. | [`docs/templates/thin-features/worktrunk/`](templates/thin-features/worktrunk/) |
| **`xmrig`** | Replaced `gh-release:1.0.31` OCI pull and `v0.8.0` pin with direct `nanolayer_gh_release "xmrig/xmrig" "xmrig"` (automatically selecting `linux-static-x64` over `focal-x64` via `LINUX`/`STATIC_TOKEN` preference). | [`docs/templates/thin-features/xmrig/`](templates/thin-features/xmrig/) |
| **`yamllint`** | Fixed copy-pasted `isort` description in `devcontainer-feature.json`, replaced pinned `pipx-package:1.1.17` with floating `pipx-package:1`, and added zero-`if` passthrough for `injections`, `includeDeps`, and `interpreter`. | [`docs/templates/thin-features/yamllint/`](templates/thin-features/yamllint/) |
| **`renovate-cli`** | Replaced pinned `npm-package:1.1.4` with floating `npm-package:1`, added `common-utils` to `installsAfter`, and added zero-`if` passthrough for `ignoreScripts`. | [`docs/templates/thin-features/renovate-cli/`](templates/thin-features/renovate-cli/) |
| **`maven`** | Collapsed the 3-feature JVM chain (`devcontainers/features/java:1.2.1` + third-party `ebaskoro/devcontainer-features/sdkman:1.0.0` + `bash-command:1.0.6`) into a single in-repo `sdkman-package:1` call with `jdkVersion` (`"latest"`, `"21-tem"`, `"none"`). | [`docs/templates/thin-features/maven/`](templates/thin-features/maven/) |
| **`elixir`** | Replaced pinned `asdf-package:1.1.5` with floating in-repo `asdf-package:1` (standalone Go `asdf >= 0.16`) and optional cross-distro `extraPackages` passthrough. | [`docs/templates/thin-features/elixir/`](templates/thin-features/elixir/) |
| **`netcat`** | Replaced Debian-only `apt-get-packages:1.0.12` OCI pull with 13-line direct `nanolayer_install_pkg "netcat-openbsd\|nmap-ncat\|openbsd-netcat"` for multi-distro support. | [`docs/templates/thin-features/netcat/`](templates/thin-features/netcat/) |

### Pattern A Example (`worktrunk/install.sh` — Direct `nanolayer_gh_release`)

```sh
#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

nanolayer_gh_release "max-sixty/worktrunk" "wt" --version "${VERSION:-latest}"
```

### Pattern B Example (`yamllint/install.sh` — Ecosystem `:1` Delegation + Passthrough)

```sh
#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

nanolayer_devcontainer_feature \
    "ghcr.io/mamanakis/devcontainers-features/pipx-package:1" \
    --option package="yamllint" \
    --option version="${VERSION:-}" \
    --option injections="${INJECTIONS:-}" \
    --option includeDeps="${INCLUDEDEPS:-}" \
    --option interpreter="${INTERPRETER:-}"
```

### Pattern B (JVM / SDKMAN) Example (`maven/install.sh` — Replaces `java` + `ebaskoro/sdkman` + `bash-command`)

```sh
#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

nanolayer_devcontainer_feature \
    "ghcr.io/mamanakis/devcontainers-features/sdkman-package:1" \
    --option candidate="maven" \
    --option version="${VERSION:-}" \
    --option jdkVersion="${JDKVERSION:-latest}"
```

### Pattern C Example (`netcat/install.sh` — Direct Cross-Distro `nanolayer_install_pkg`)

```sh
#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

nanolayer_install_pkg "netcat-openbsd|nmap-ncat|openbsd-netcat"
```

---

## 4. Step-by-Step Checklist for Updating Thin Features

1. **Sync `library_scripts.sh` Byte-for-Byte**: Copy the canonical [`docs/templates/devcontainer-feature-gh-release/library_scripts.sh`](templates/devcontainer-feature-gh-release/library_scripts.sh) into every thin feature folder (preserving Unix `LF` line endings).
2. **Audit `devcontainer-feature.json` Metadata**:
   - Fix stale copy-pasted `description` strings (such as `isort` descriptions left in Python tool features).
   - Ensure `installsAfter` includes `"ghcr.io/devcontainers/features/common-utils"` (plus the relevant runtime/base feature for ecosystem tools).
   - Add optional passthrough properties (`injections`, `includeDeps`, `interpreter`, `ignoreScripts`, etc.) where useful and bump the feature's minor `version` when adding new options (or patch `version` when only updating `install.sh`).
3. **Modernize `install.sh`**:
   - Use `#!/bin/sh`, `set -eu`, `SCRIPT_DIR`-anchored `. "$SCRIPT_DIR/library_scripts.sh"`, and `require_root`.
   - Bump `ensure_nanolayer nanolayer_location "v1.0.0"` (or `"v1.1.0"` once `v1.1.0` is published on GitHub Releases).
   - For single-option `gh-release` features, switch to `nanolayer_gh_release "<owner>/<repo>" "<binaries>" --version "${VERSION:-latest}"` and verify whether any legacy `assetRegex` can be deleted via `--dry-run --json`.
   - For ecosystem features, switch hardcoded patch tags (`:1.1.17`, `:1.1.4`) to floating major tags (`:1`) via `nanolayer_devcontainer_feature`.

---

## 5. Rollout Order & Local Testing Instructions

### Wave 0 vs. Wave 1 Behaviour

- **Pattern A (`nanolayer_gh_release`)** (`grype`, `worktrunk`, `xmrig`) executes `nanolayer install gh-release` directly against `nanolayer >= v1.0.0` on GitHub Releases—you can test and ship Pattern A features **immediately**, even before republishing base features to GHCR.
- **Pattern B (`nanolayer_devcontainer_feature ".../<base>:1"`)** (`yamllint`, `renovate-cli`) pulls `<base>:1` from GHCR:
  - **Before Wave 0 base features are republished**: `:1` resolves to your existing `1.x` base feature on GHCR (`pipx-package:1.1.17`, `npm-package:1.1.4`), so tests still succeed (though the legacy `library_scripts.sh` inside `1.1.17` will download a temporary `v0.8.0` binary because it used exact `==` version matching).
  - **After Wave 0 base features (`pipx-package`, `npm-package`, `gh-release`, etc.) are republished with the new starter templates**: `:1` automatically upgrades every thin feature to reuse `NANOLAYER_CLI_LOCATION` (single binary download), run non-root via `nanolayer_exec`, and leave zero pip/npm/wheel caches behind.

### Comparing & Testing the 8 Generated Thin Templates

1. **Diff against your downstream repository**:
   ```sh
   diff -u ../devcontainers-features/src/grype docs/templates/thin-features/grype
   diff -u ../devcontainers-features/src/worktrunk docs/templates/thin-features/worktrunk
   diff -u ../devcontainers-features/src/xmrig docs/templates/thin-features/xmrig
   diff -u ../devcontainers-features/src/yamllint docs/templates/thin-features/yamllint
   diff -u ../devcontainers-features/src/renovate-cli docs/templates/thin-features/renovate-cli
   diff -u ../devcontainers-features/src/maven docs/templates/thin-features/maven
   diff -u ../devcontainers-features/src/elixir docs/templates/thin-features/elixir
   diff -u ../devcontainers-features/src/netcat docs/templates/thin-features/netcat
   ```
2. **Probe `gh-release` asset resolution rootlessly (no Docker or root needed)**:
   ```sh
   python3 -m nanolayer install gh-release anchore/grype grype --dry-run --json
   python3 -m nanolayer install gh-release max-sixty/worktrunk wt --dry-run --json
   python3 -m nanolayer install gh-release xmrig/xmrig xmrig --dry-run --json
   ```
3. **Run live container checks with `@devcontainers/cli`** (after copying into `src/<feature>` in your features repo, or pointing `--collection-folder` at a workspace with `src/`):
   ```sh
   devcontainer features test -f grype --skip-scenarios -i debian:bookworm-slim
   devcontainer features test -f worktrunk --skip-scenarios -i alpine:3.21
   devcontainer features test -f xmrig --skip-scenarios -i ubuntu:24.04
   devcontainer features test -f yamllint --skip-scenarios -i debian:bookworm-slim
   devcontainer features test -f renovate-cli --skip-scenarios -i ubuntu:24.04
   ```

---

## 6. Watch Out For (Common Pitfalls)

- **Hardcoded base-feature patch versions (`:1.0.31`, `:1.1.17`, `:1.1.4`)**: Always target `:1` so security and layer-hygiene improvements in a base feature roll out without touching 300 thin features.
- **Relative `. ./library_scripts.sh` sourcing**: Always resolve `SCRIPT_DIR` first so `install.sh` works regardless of the caller's working directory.
- **Passing empty environment-sensitive names to un-migrated base features**: Avoid passing `--option prefix=""` to legacy `npm-package:1.1.4` before Wave 0 is published (until `npm-package` defines `"prefix"` in `devcontainer-feature.json`, an unknown option would export `PREFIX=""` into the shell environment). Options already defined in the base feature (or boolean options defaulting to `false`) are safe immediately.
- **Architecture availability in upstream releases**: Some upstream binaries (for example `xmrig/xmrig`) publish Linux `x86_64` binaries only; test those features on `linux/amd64` images rather than `linux/arm64`.
- **Windows CRLF line endings**: Keep `*.sh text eol=lf` in `.gitattributes` and run `python3 scripts/sync_templates.py --check` so container builds never fail with `/bin/sh^M: bad interpreter`.
