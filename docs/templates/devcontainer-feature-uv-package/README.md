# Dev Container Feature Starter Template (`uv-package`)

This directory provides a copy-ready starter template for bootstrapping Astral [`uv`](https://docs.astral.sh/uv/) (`uv` + `uvx`) and installing isolated Python CLI tools in [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|---|---|
| **`/root/.local/bin` permission traps & cross-user UID conflicts** | Installs into shared `/opt/uv/{tools,bin,python}`, reuses the existing non-root owner across chained features via `nanolayer_exec`, persists `PATH` via `nanolayer_env_export`, and links executables into `/usr/local/bin`. |
| **Residual `~/.cache/uv` wheel & archive bloat** | Passes `--no-cache`, sets `UV_LINK_MODE=copy`, and directs `UV_CACHE_DIR` into an ephemeral temp directory purged on both success and failure without clobbering `ensure_nanolayer`'s `EXIT` trap. |
| **Python-less slim containers (`alpine`, `bookworm-slim`)** | Bootstraps static `uv` and `uvx` binaries directly via `nanolayer install gh-release astral-sh/uv uv,uvx` and lets `uv` provision managed Python runtimes into `/opt/uv/python` on demand. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/uv-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/uv-package:1": {
            "package": "ruff,mypy",
            "version": "latest"
        }
    }
}
```
