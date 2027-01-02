# Dev Container Feature Starter Template (`pipx-package`)

This directory provides a copy-ready starter template for authoring isolated Python CLI [Dev Container Features](https://containers.dev/implementors/features/) using `pipx` and [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|:---|:---|
| **`/root/.local/bin` permission failures for non-root users** | Installs into shared `/opt/pipx` (`PIPX_HOME`) and `/opt/pipx/bin` (`PIPX_BIN_DIR`) owned by the detected non-root container user via `nanolayer_exec`, persists `PATH` via `nanolayer_env_export`, and symlinks binaries into `/usr/local/bin` for non-login entrypoints. |
| **Distros lacking an OS `pipx` package (e.g., Alma/Rocky)** | Attempts `nanolayer_install_pkg "ca-certificates,python3,python3-venv\|python3,pipx\|python-pipx"` first and seamlessly falls back to bootstrapping an isolated `/opt/pipx-cli` venv when OS repos lack `pipx`. |
| **Leftover wheel, pip HTTP, and pipx shared caches** | Enforces `PIP_NO_CACHE_DIR=1` + `--pip-args=--no-cache-dir` and purges `$PIPX_HOME/.cache`, `$PIPX_HOME/logs`, and temporary pip cache directories on both success and failure. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/pipx-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/pipx-package:1": {
            "package": "poetry",
            "injections": "poetry-plugin-export"
        }
    }
}
```
