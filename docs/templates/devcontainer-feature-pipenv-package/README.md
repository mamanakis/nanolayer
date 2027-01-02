# Dev Container Feature Starter Template (`pipenv-package`)

This directory provides a copy-ready starter template for bootstrapping `pipenv` and installing isolated Pipenv-managed Python tools in [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Key Capabilities

| Capability | Behavior |
|:---|:---|
| **CLI-only or managed-env installs** | Leave `package=""` to bootstrap `pipenv` cleanly for project `Pipfile` workflows, or pass `package="httpie"` to provision an isolated `/opt/pipenv/envs/<envName>/.venv` environment and link its console scripts into `/usr/local/bin`. |
| **Cross-distro `pipenv` fallback** | Installs OS `pipenv` when packaged (`nanolayer_install_pkg`) or bootstraps an isolated `/opt/pipenv-cli` virtualenv on distros that do not package `pipenv`. |
| **Sanitized non-root ownership & zero cache bloat** | Runs `pipenv install` via `nanolayer_exec` with `PIP_NO_CACHE_DIR=1` and redirects `PIPENV_CACHE_DIR` / `PIP_CACHE_DIR` into an ephemeral temp directory removed before layer completion. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/pipenv-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/pipenv-package:1": {
            "package": "httpie",
            "venvInProject": true
        }
    }
}
```
