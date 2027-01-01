# Thin Dev Container Feature Template (`xmrig`)

Reference thin feature for [`xmrig/xmrig`](https://github.com/xmrig/xmrig) using direct `nanolayer_gh_release` resolution (`linux-static-x64` preferred automatically on `x86_64` Linux).

## Changes vs. Legacy Feature

- Uses strict POSIX `set -eu`, `SCRIPT_DIR` sourcing, and `require_root`.
- Upgrades `ensure_nanolayer` floor from `v0.8.0` to `v1.0.0`.
- Replaces `devcontainer-feature "ghcr.io/.../gh-release:1.0.31"` with direct `nanolayer_gh_release "xmrig/xmrig" "xmrig"`.
