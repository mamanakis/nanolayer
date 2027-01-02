# Thin Dev Container Feature Template (`grype`)

Reference thin feature for [`anchore/grype`](https://github.com/anchore/grype) using direct `nanolayer_gh_release` invocation (no nested `gh-release` OCI pull required).

## Changes vs. Legacy Feature

- Uses strict POSIX `set -eu`, `SCRIPT_DIR` sourcing, and `require_root`.
- Upgrades `ensure_nanolayer` floor from `v0.8.0` to `v1.0.0`.
- Replaces `devcontainer-feature "ghcr.io/.../gh-release:1.0.31"` with `nanolayer_gh_release "anchore/grype" "grype"`, eliminating the GHCR OCI round-trip and `bash` dependency on Alpine.
