# Dev Container Feature Starter Template (`npm-package`)

This directory provides a copy-ready starter template for authoring global `npm` CLI [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|:---|:---|
| **Residual `/root/.npm` & `~/.npm` tarball/log bloat** | Directs `NPM_CONFIG_CACHE` and `NPM_CONFIG_LOGS_DIR` into an ephemeral `mktemp -d` directory removed on both success and failure—without clobbering `ensure_nanolayer`'s `EXIT` cleanup trap. |
| **Missing `npm` on slim Linux images** | Auto-bootstraps `ca-certificates,nodejs,npm` via cross-distro `nanolayer_install_pkg` with automatic OS package-list restoration. |
| **Scoped `@org/pkg` version suffix bugs** | Distinguishes leading `@scope/` prefixes from trailing `@version` tags so `@devcontainers/cli` + `version=latest` resolves to `@devcontainers/cli@latest`. |
| **Custom `--prefix` binaries missing in interactive shells** | Persists `<prefix>/bin` across `/etc/profile.d/nanolayer-npm-package.sh`, `/etc/bash.bashrc`, and `/etc/zsh/zshrc` via `nanolayer_env_export`. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/npm-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/npm-package:1": {
            "package": "@devcontainers/cli,typescript",
            "version": "latest"
        }
    }
}
```
