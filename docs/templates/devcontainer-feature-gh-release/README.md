# Dev Container Feature Starter Template (`gh-release`)

This directory provides a copy-ready starter template for authoring [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Template Files

| File | Purpose |
|:---|:---|
| `library_scripts.sh` | Canonical POSIX `sh` bootstrap library: downloads and verifies `nanolayer` against `SHA256SUMS`, reuses `NANOLAYER_CLI_LOCATION` across chained features, cleans up temporary binaries on `EXIT`, and exposes helper wrappers (`nanolayer_install_pkg`, `nanolayer_download`, `nanolayer_exec`, `nanolayer_env_export`). |
| `devcontainer-feature.json` | Reference feature manifest exposing `repo`, `binaryNames`, `version`, `binLocation`, `libLocation`, `libName`, `assetRegex`, `releaseTagRegex`, `prerelease`, and `force`. |
| `install.sh` | POSIX `sh` entrypoint that validates inputs against flag injection, ensures TLS root certificates exist on minimal images, and invokes `nanolayer install gh-release`. |

---

## 1. Using as a Generic `gh-release` Feature

Copy this folder into `src/gh-release/` inside your Dev Container Features repository and reference it in `devcontainer.json`:

```json
{
    "features": {
        "ghcr.io/your-org/features/gh-release:1": {
            "repo": "cli/cli",
            "binaryNames": "gh",
            "version": "latest"
        }
    }
}
```

---

## 2. Adapting into a Dedicated Single-Tool Feature

If you are publishing a feature for one specific CLI tool (for example, `ripgrep`), keep `library_scripts.sh` unchanged, expose only `version` in `devcontainer-feature.json`, and hardcode the target repository and binary name in `install.sh`:

```sh
#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
. "$SCRIPT_DIR/library_scripts.sh"

require_root

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

"$nanolayer_location" install gh-release BurntSushi/ripgrep rg --version "${VERSION:-latest}"
```

---

## 3. Built-in `library_scripts.sh` Helpers

Beyond `ensure_nanolayer`, `library_scripts.sh` provides convenience wrappers for common multi-distro feature tasks:

| Function | Equivalent CLI Action |
|:---|:---|
| `validate_csv_tokens <label> <csv> [allow_pipe]` | Rejects empty entries and flag-like tokens starting with `-` before invoking installers. |
| `nanolayer_install_pkg <pkgs_csv> [ephemeral_csv]` | Auto-dispatches `nanolayer install pkg` (supports `pkgA\|pkgB` fallbacks and `--ephemeral` build helpers). |
| `nanolayer_download <url> <dest> [--sha256 ...] [--mode ...]` | Streams verified HTTPS downloads atomically without leaving `curl` or `wget` behind. |
| `nanolayer_exec [--user auto] [--provision-user ...] -- <cmd...>` | Drops root privileges cleanly (`UID`/`GID`, `HOME`, `USER`, `LOGNAME`) for non-root ecosystems like `brew` or `pipx`. |
| `nanolayer_env_export <profile_name> [--env K=V ...] [--prepend-path DIR ...]` | Persists idempotent environment exports and `PATH` entries across login and interactive shells. |
