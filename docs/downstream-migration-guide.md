# Downstream Dev Container Features Migration Guide

This guide is a self-contained onboarding and refactoring playbook for maintainers and AI coding agents updating downstream [Dev Container Feature](https://containers.dev/implementors/features/) repositories to use `nanolayer` `v1.x` (`library_scripts.sh`, cross-distro `pkg`, rootless `gh-release`, and top-level `download`, `exec`, and `env-export` helpers).

---

## 1. Context Bundle for Downstream Coding Agents

Before running automated refactors in your downstream features repository, copy or attach these files from [`mamanakis/nanolayer`](https://github.com/mamanakis/nanolayer):

| Source Path in `nanolayer` | Recommended Downstream Target | Purpose |
|:---|:---|:---|
| `.agents/skills/use-nanolayer-cli/SKILL.md` | `.agents/skills/use-nanolayer-cli/SKILL.md` | Complete external CLI specification: all 10 `install` subcommands, `pkgA\|pkgB` fallbacks, `--ephemeral` build-helper purging, `gh-release` tie-breaking, `download`/`exec`/`env-export` flags, and `NL-*` workaround retirement rules. |
| `docs/downstream-migration-guide.md` | `docs/nanolayer-migration.md` (or attach to prompt) | Step-by-step refactoring rules, before/after shell patterns, copy-ready agent prompt, and rollout pitfalls. |
| `docs/features-migration-plan.md` | `docs/features-migration-plan.md` (or attach to prompt) | Full 647-reference `ghcr.io/` collection audit, third-party namespace retirement (`ebaskoro`, `meaningful-ooo`), promotion tree, and Wave 0–3 rollout roadmap. |
| `docs/thin-features.md` & `docs/templates/thin-features/` | Read-only reference + thin-feature comparison examples | Playbook and 8 reference templates (`grype`, `worktrunk`, `xmrig`, `yamllint`, `renovate-cli`, `maven`, `elixir`, `netcat`) for 13–20 line thin features (`nanolayer_gh_release`, `nanolayer_install_pkg`, & `:1` option passthrough). |
| `docs/templates/devcontainer-feature-gh-release/library_scripts.sh` | Canonical shared `library_scripts.sh` (synced to all features) | Canonical POSIX `sh` bootstrap library (`ensure_nanolayer` + `SHA256SUMS` verification, `NANOLAYER_CLI_LOCATION` reuse, `EXIT` cleanup, and `nanolayer_*` wrappers). |
| `docs/templates/devcontainer-feature-{gh-release,apt-packages,apt-get-packages,aptitude-packages}/` | `src/{gh-release,apt-packages,apt-get-packages,aptitude-packages}/` | Canonical POSIX `sh` input validation, TLS root-CA bootstrap, `pkgA\|pkgB` fallbacks, `--ephemeral` helpers, and noninteractive `aptitude` dpkg/debconf guards. |
| `docs/templates/devcontainer-feature-{homebrew-package,npm-package,pipx-package,pipenv-package,uv-package,asdf-package,mise-package,sdkman-package,cargo-package,go-package,conda-package}/` | `src/{homebrew-package,npm-package,pipx-package,pipenv-package,uv-package,asdf-package,mise-package,sdkman-package,cargo-package,go-package,conda-package}/` | Production-hardened ecosystem starters: prefix-owner reuse, `nanolayer_exec`, `nanolayer_env_export`, `uv`/`mise`/`asdf`/`sdkman`/`cargo`/`go`/`conda` non-interactive bootstraps, and zero-residue cache cleanup. |
| `CHANGELOG.md` | Read-only reference context | Summary of `[1.0.0]` and `[Unreleased]` capabilities and retired `NL-*` workarounds. |

---

## 2. Pre-Flight Release & Version-Floor Gate

> **CRITICAL:** Top-level helpers (`nanolayer exec`, `nanolayer download`, `nanolayer env-export`), smart-privilege `gh-release`, and automatic `bash` bootstrap in `devcontainer-feature` were added after `v1.0.0`.

1. **Tag & Publish First**: Ensure a `nanolayer` GitHub Release containing these helpers (for example, `v1.1.0`) is published on `https://github.com/mamanakis/nanolayer/releases` with all 4 Linux target archives and `SHA256SUMS` before updating downstream features to call `nanolayer_exec`, `nanolayer_download`, or `nanolayer_env_export`.
2. **Align Minimum Version Floor**: Once that release tag is live, update:
   - `NANOLAYER_MIN_VERSION="${NANOLAYER_MIN_VERSION:-v1.1.0}"` at the top of your canonical `library_scripts.sh`.
   - `ensure_nanolayer nanolayer_location "v1.1.0"` inside refactored `install.sh` scripts so pre-installed `v1.0.0` binaries are skipped in favor of the new release.

---

## 3. Refactoring Decision Matrix

Use these deterministic rules when modernizing feature `install.sh` scripts:

| Legacy Downstream Pattern | New `nanolayer` Pattern | Why Migrate |
|:---|:---|:---|
| Multi-branch `if command -v apt-get ... elif apk ... elif dnf ...` OS blocks | `nanolayer_install_pkg "curl,ca-certificates,gpg\|gnupg2"` | Auto-dispatches across `apt-get`, `apk`, `dnf`/`microdnf`/`tdnf`/`yum`, `pacman`, and `zypper` while snapshotting and restoring OS package lists/caches. |
| Manual `apt-get install gcc make` followed by `apt-get purge` cleanup blocks | `nanolayer_install_pkg "python3" "gcc,make,python3-dev"` | Tracks which `--ephemeral` packages were missing beforehand and purges **only** newly installed build helpers in the same `RUN` layer (even on failure). |
| `su - "$_REMOTE_USER" -c "..."` or `sudo -u "$_REMOTE_USER" ...` | `nanolayer_exec --user auto --provision-user <fallback> -- <cmd...>` | Executes `argv` directly (`shell=False`), drops `UID`/`GID` + supplementary groups, resets `HOME`/`USER`/`LOGNAME` from `/etc/passwd`, scrubs `SUDO_*` vars, and provisions a fallback user on root-only images. |
| Ad-hoc `curl -fsSL` / `wget -qO` + manual `sha256sum` checks (post-bootstrap) | `nanolayer_download "$url" "$dest" --sha256 "$sha" --mode 755` | Streams HTTPS via `nanolayer`'s retry client, verifies SHA-256 via constant-time digest check, replaces files atomically, and avoids leaving `curl`/`wget` behind. |
| Manual `echo 'export PATH=...' >> /etc/bash.bashrc` or custom `updaterc` blocks | `nanolayer_env_export <id> --prepend-path "$dir" --env "KEY=VAL"` | Writes idempotent exports to `/etc/profile.d/nanolayer-<id>.sh` and hooks `/etc/bash.bashrc`, `/etc/bashrc`, `/etc/zsh/zshrc`, and `/etc/zshrc` (with `~/.profile` rootless fallback). |
| Legacy `--asset-regex` workarounds for `linuxamd64`, bare `x86`, `64bit`, or `musl` | Audit via `nanolayer install gh-release <repo> <bin> --dry-run --json`, then remove redundant regexes | Native `AssetResolver` handles `NL-ARCH-X86`, `NL-LIBC-MUSL`, and `NL-COMPACT-ARCH` out-of-the-box. |
| Bash-only `install.sh` (`#!/usr/bin/env bash`, arrays) where avoidable | POSIX `#!/bin/sh` + `. "$SCRIPT_DIR/library_scripts.sh"` | Runs natively on bare Alpine (`ash`) and minimal Debian/RPM containers without requiring `bash` to be pre-installed. |

---

## 4. Canonical `library_scripts.sh` Reference

Keep every feature's `library_scripts.sh` **byte-for-byte identical** to the canonical template (with `LF` line endings). Key functions exposed after sourcing `. "$SCRIPT_DIR/library_scripts.sh"`:

| Function | Signature & Behavior |
|:---|:---|
| `require_root` | Exits `1` with an actionable `USER root` / `sudo` message when `$(id -u) -ne 0`. |
| `detect_arch [raw]` | Normalizes `uname -m` to `x86_64`, `aarch64`, `armv7l`, or `i386` (returns `1` on unknown architectures). |
| `detect_libc` | Prints `musl` (checking `/lib/ld-musl-*.so*`, `/usr/lib/ld-musl-*.so*`, `/etc/alpine-release`, and `ldd --version`) or `gnu`. |
| `resolve_remote_user_home` | Resolves and exports `_REMOTE_USER` (defaults to `root`) and `_REMOTE_USER_HOME` via `getent`, `/etc/passwd`, or `su`. |
| `validate_csv_tokens` | `validate_csv_tokens <label> <csv> [allow_pipe]` — Rejects empty tokens (`""`, leading/trailing/double `,`) and any token or `\|` candidate starting with `-` (flag-injection guard). |
| `ensure_nanolayer` | `ensure_nanolayer <var_name> <required_version>` — Reuses a compatible `nanolayer` from `NANOLAYER_CLI_LOCATION` or `PATH`, or downloads & verifies `SHA256SUMS` into a temp directory registered for `EXIT` cleanup, exporting `<var_name>` and `NANOLAYER_CLI_LOCATION`. **Note:** `<var_name>` must not start with the reserved prefix `_nl_`. |
| `clean_download` | `clean_download <url> <dest> [sha256] [mode]` — Automatically delegates to `nanolayer download` when an active binary is present; falls back to `curl`/ephemeral `wget` during bootstrap. |
| `nanolayer_install_pkg` | `nanolayer_install_pkg <packages_csv> [ephemeral_csv]` — Auto-bootstraps `nanolayer` if needed and runs `nanolayer install pkg <packages_csv> [--ephemeral <ephemeral_csv>]`. |
| `nanolayer_download` | `nanolayer_download <url> <dest> [--sha256 <hex>] [--mode <octal>] [--header Name:Value]` — Wrapper around `nanolayer download`. |
| `nanolayer_exec` | `nanolayer_exec [--user auto\|<name>] [--provision-user <name>] [--env K=V ...] [--prepend-path DIR ...] [--cwd DIR] [--no-load-profile] -- <cmd...>` — Wrapper around `nanolayer exec`. |
| `nanolayer_env_export` | `nanolayer_env_export <profile_name> [--env K=V ...] [--prepend-path DIR ...]` — Wrapper around `nanolayer env-export --name <profile_name> ...`. |

---

## 5. Before & After Refactoring Blueprints

### 5.1 OS Packages, Renamed Candidates & Ephemeral Build Dependencies

**Before (legacy per-distro shell branching):**

```sh
if command -v apt-get >/dev/null 2>&1; then
    apt-get update -y
    apt-get install -y --no-install-recommends ca-certificates gnupg2 gcc make python3-dev
elif command -v apk >/dev/null 2>&1; then
    apk add --no-cache ca-certificates gpg build-base python3-dev
fi
# ... build step ...
# Often forgets to purge gcc/make or leaves /var/lib/apt/lists behind!
```

**After (single cross-distro layer-hygienic call):**

```sh
nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.1.0"

# Probes gpg then gnupg2; purges gcc/make/python3-dev/build-base if newly installed; restores OS caches
nanolayer_install_pkg "ca-certificates,gpg|gnupg2,python3" "gcc|build-base,make,python3-dev|python3-devel"
```

---

### 5.2 Non-Root Ecosystem Execution (`brew`, `pipx`, `npm`, `asdf`)

Root-intolerant ecosystems fail or corrupt permissions when `SUDO_UID=0` or `HOME=/root` leaks across `su`/`sudo`, or when chained features execute under different non-root users.

**Before (fragile `su -` quoting & root cache leaks):**

```sh
su - "$_REMOTE_USER" -c "export PATH='/home/linuxbrew/.linuxbrew/bin:$PATH' && brew install '$PACKAGE'"
echo 'export PATH="/home/linuxbrew/.linuxbrew/bin:$PATH"' >> /etc/bash.bashrc
```

**After (sanitized `nanolayer_exec` + `nanolayer_env_export`):**

```sh
# 1. Resolve non-root user (auto-detects _REMOTE_USER -> vscode -> node -> codespace -> linuxbrew -> UID 1000,
#    or creates 'linuxbrew' on root-only base images when useradd/adduser is present)
if ! command -v useradd >/dev/null 2>&1 && ! command -v adduser >/dev/null 2>&1; then
    nanolayer_install_pkg "shadow-utils|passwd|shadow"
fi
TARGET_USER=$(nanolayer_exec --user auto --provision-user linuxbrew --no-load-profile -- sh -c 'printf "%s" "$USER"')

# 2. Persist login + non-login interactive shell PATH & env exports
#    NOTE: In nanolayer_env_export, each --prepend-path prepends in order when sourced,
#    so pass sbin first and bin second for bin to lead in PATH!
nanolayer_env_export homebrew \
    --prepend-path "/home/linuxbrew/.linuxbrew/sbin" \
    --prepend-path "/home/linuxbrew/.linuxbrew/bin" \
    --env "HOMEBREW_PREFIX=/home/linuxbrew/.linuxbrew"

# 3. Execute commands with clean UID/GID, HOME/USER/LOGNAME, and scrubbed SUDO_* vars
#    NOTE: In nanolayer_exec, --prepend-path order is preserved left-to-right (bin first, sbin second).
nanolayer_exec \
    --user "$TARGET_USER" \
    --prepend-path "/home/linuxbrew/.linuxbrew/bin" \
    --prepend-path "/home/linuxbrew/.linuxbrew/sbin" \
    --env "HOMEBREW_NO_AUTO_UPDATE=1" \
    --env "HOMEBREW_NO_INSTALL_CLEANUP=1" \
    -- brew install "$PACKAGE"
```

*(For the complete production-hardened Homebrew implementation—including prefix-owner reuse across chained features, `musl` guard, shallow `Homebrew/brew` clone, and same-user bottle/API cache pruning—copy `docs/templates/devcontainer-feature-homebrew-package/` directly.)*

---

### 5.3 Retiring Legacy `NL-*` Workarounds in `gh-release` Features

When updating `gh-release`-backed features to `nanolayer >= v1.0.0`, audit custom `--asset-regex` flags against the retired `NL-*` ledger:

| Workaround ID | Retired Workaround | When Safe to Delete `--asset-regex` |
|:---|:---|:---|
| `NL-ARCH-X86` | Regex forcing bare `x86` Linux archive on `x86_64` | Upstream publishes a bare `x86` 64-bit archive with **no** explicit `x86_64`/`amd64`/`x64` sibling asset. |
| `NL-LIBC-MUSL` | Regex forcing `musl` on Alpine or `64bit` on GoReleaser repos | Upstream uses standard `musl`/`gnu` markers or standalone `64bit` tokens. |
| `NL-COMPACT-ARCH` | Regex matching `linuxamd64`/`linuxarm64` or preferring `_static` | Upstream uses compact `<os><arch>` names or stem-identical `_static` builds. |
| `NL-BUILD-DEPS` | Custom shell install/purge wrappers around `gh-release` helpers | Replace with `nanolayer_install_pkg "<runtime>" "<ephemeral>"`. |

**Keep `--asset-regex` when:**
- Upstream publishes unranked build variants for the same architecture/ABI (such as `baseline`, `profile`, `profiling`, or `fips`, e.g., `bun-linux-x64.zip` vs `bun-linux-x64-baseline.zip`).
- Multiple distinct archives exist that match the binary name and are not format-only ties.

**Verify rootlessly before deleting any `--asset-regex`:**

```sh
nanolayer install gh-release <owner>/<repo> <binary_names> --dry-run --json
```

---

## 6. Critical Pitfalls & Guardrails ("Watch Out For")

1. **NEVER Overwrite `trap ... EXIT` After Calling `ensure_nanolayer`**:
   - `ensure_nanolayer` registers `trap '_nanolayer_cleanup' EXIT` to delete the temporary `/tmp/tmp.*/nanolayer` binary (~15–20 MB) when `install.sh` finishes.
   - Rebinding `trap my_cleanup EXIT` in `install.sh` silently disables `_nanolayer_cleanup` and leaks the binary into the container image layer. Instead, run explicit cleanup functions before `exit 1` branches and at the end of `install.sh` (see `purge_brew_caches` in `docs/templates/devcontainer-feature-homebrew-package/install.sh`).
2. **`--prepend-path` Ordering (`env-export` vs `exec`)**:
   - `nanolayer env-export`: Writes sequential prepend statements to `nanolayer-<name>.sh`. Passing `--prepend-path /a --prepend-path /b` results in `/b:/a:$PATH` when sourced (`--prepend-path` last wins lead position).
   - `nanolayer exec`: Preserves left-to-right CLI flag precedence. Passing `--prepend-path /a --prepend-path /b` results in `/a:/b:$PATH` (`--prepend-path` first wins lead position).
3. **Reserved `_nl_*` Variable Prefix in `ensure_nanolayer`**:
   - Never pass a variable name starting with `_nl_` as the first argument to `ensure_nanolayer` (use `nanolayer_location`); `_nl_*` is reserved for POSIX `sh` internal locals and explicitly rejected.
4. **TLS Root Certificates on Bare Base Images**:
   - Minimal containers (`debian:bookworm-slim`, `ubuntu:24.04`, `alpine`) often lack `/etc/ssl/certs/ca-certificates.crt`. `ensure_nanolayer` handles its own bootstrap, **but** subsequent `gh-release`, `download`, or `git`/`curl` calls need CA certs. Guard with:
     ```sh
     if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
         && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
         && [ ! -f /etc/ssl/cert.pem ]; then
         nanolayer_install_pkg "ca-certificates"
     fi
     ```
5. **Input Validation Against Flag Injection**:
   - Always validate user-supplied comma-separated feature options (`package`, `binaryNames`, etc.) with `validate_csv_tokens "<optionName>" "$VALUE"` (or `validate_csv_tokens "<optionName>" "$VALUE" true` when `|` fallbacks are allowed) before invoking installers.
6. **LF Line Endings (`\n`) Across All Feature Shell Scripts**:
   - Every `install.sh` and `library_scripts.sh` **must** use Unix `LF` (`\n`) line endings—even when edited on Windows—or container builds will fail with `/bin/sh^M: bad interpreter`. Enforce `*.sh text eol=lf` in `.gitattributes`.
7. **Schema Extensions Supported by `devcontainer-feature.json`**:
   - `nanolayer install devcontainer-feature` natively tolerates `"x-thin"`, `"deprecatedIds"`, `"legacyIds"`, `"dependsOn"`, and custom `"x-*"` vendor metadata fields without emitting extra-field warnings, and auto-bootstraps `bash` via `PkgInstaller` when executing third-party OCI features on `bash`-less images.

---

## 7. Ready-to-Paste Prompt for Your Downstream Features Agent

Copy and paste the prompt below to instruct the coding agent in your Dev Container Features repository:

```markdown
We are migrating this Dev Container Features repository to the updated `nanolayer` CLI and canonical POSIX `library_scripts.sh`.

First, read these reference files in full:
1. `.agents/skills/use-nanolayer-cli/SKILL.md`
2. `docs/nanolayer-migration.md` (copied from `nanolayer`'s `docs/downstream-migration-guide.md`)
3. Canonical templates from `nanolayer` (`docs/templates/devcontainer-feature-*`):
   - Core installers: `gh-release`, `apt-packages`, `apt-get-packages`, `aptitude-packages` (noninteractive)
   - Ecosystem installers: `homebrew-package`, `npm-package`, `pipx-package`, `pipenv-package`, `uv-package`, `asdf-package`, `mise-package`, `sdkman-package`, `cargo-package`, `go-package`, `conda-package`

Apply the following refactoring rules across our features:
1. **Sync `library_scripts.sh` Byte-for-Byte**: Replace every feature's `library_scripts.sh` with the canonical `library_scripts.sh` (ensuring `NANOLAYER_MIN_VERSION` matches our target `nanolayer` release tag and all `.sh` files retain strict LF `\n` line endings).
2. **Adopt `homebrew-package` & Non-Root `nanolayer_exec` Pattern**:
   - Update `src/homebrew-package/` using the `devcontainer-feature-homebrew-package` template (`glibc` check, prefix-owner reuse, `nanolayer_exec --user auto --provision-user linuxbrew`, shallow `Homebrew/brew` bootstrap with `HOMEBREW_NO_AUTO_UPDATE=1`, `nanolayer_env_export homebrew`, and non-root `brew cleanup --prune=all -s` + cache removal).
   - Refactor other non-root ecosystem features (`pipx`, `npm`, `asdf`, etc.) to replace `su -` / `sudo -u` and manual RC file appends with `nanolayer_exec` and `nanolayer_env_export`.
3. **Consolidate OS Package & Build-Helper Blocks**:
   - Replace per-distro `apt-get`/`apk`/`dnf`/`pacman`/`zypper` `if/elif` shell blocks with `nanolayer_install_pkg "<packages_csv>" "[ephemeral_csv]"` using `pkgA|pkgB` fallbacks where distro package names differ.
   - Replace post-bootstrap `curl`/`wget` file downloads with `nanolayer_download`.
4. **Harden Inputs & Preserve Cleanup Traps**:
   - Validate comma-separated user inputs with `validate_csv_tokens`.
   - Never pass `_nl_*` variable names to `ensure_nanolayer`.
   - Never rebind `trap ... EXIT` after `ensure_nanolayer` (use explicit cleanup helper calls before error exits and at script completion so `_nanolayer_cleanup` removes the temporary `nanolayer` binary).
5. **Retire Obsolete `NL-*` `--asset-regex` Overrides Safely**:
   - Audit custom `--asset-regex` flags in `gh-release` features (`NL-ARCH-X86`, `NL-LIBC-MUSL`, `NL-COMPACT-ARCH`) using `nanolayer install gh-release <repo> <binaries> --dry-run --json`; remove redundant regexes while keeping variant disambiguators (`baseline`, `fips`, `profile`).
6. **Verify**:
   - Check that all `library_scripts.sh` copies are byte-identical, all `*.sh` files have LF line endings and pass `shellcheck`, and run `devcontainer features test` on modified features.
```
