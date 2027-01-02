# Dev Container Feature Starter Template (`mise-package`)

This directory provides a copy-ready starter template for bootstrapping [`mise`](https://mise.jdx.dev/) (`jdx/mise`) and installing polyglot runtimes and CLI tools (`core`, `aqua`, `ubi`, `vfox`, `asdf` backends) in [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|---|---|
| **`~/.local/share/mise` root ownership & missing shims in non-interactive shells** | Centralizes `MISE_DATA_DIR`, `MISE_CONFIG_DIR`, and `MISE_STATE_DIR` under `/opt/mise`, reuses the non-root prefix owner across chained features via `nanolayer_exec`, and prepends `/opt/mise/shims` via `nanolayer_env_export`. |
| **Interactive trust prompts & leftover archive downloads** | Runs `mise use --global --yes` with `MISE_YES=1` and isolated `MISE_CACHE_DIR`, then purges `$MISE_TMP_CACHE` and `/opt/mise/downloads` on both success and failure without clobbering `ensure_nanolayer`'s `EXIT` trap. |
| **Cross-libc (`glibc` & `musl`) binary resolution** | Installs the standalone `mise` binary directly via `nanolayer install gh-release jdx/mise mise` with automatic `musl` and architecture selection. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/mise-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/mise-package:1": {
            "tool": "node@22,jq",
            "version": "latest"
        }
    }
}
```
