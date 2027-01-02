# Dev Container Feature Starter Template (`conda-package`)

This directory provides a copy-ready starter template for bootstrapping [Miniforge](https://github.com/conda-forge/miniforge) (`conda` + `mamba` preconfigured with `conda-forge`) and installing Conda packages in [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|---|---|
| **Anaconda `defaults` channel ToS blocks & slow solver runs** | Bootstraps SHA-256-verified **Miniforge3** (`conda-forge` only, `--override-channels`) and prefers `mamba` automatically when solving environments. |
| **300–800 MB `$CONDA_DIR/pkgs` tarball & repodata bloat** | Directs `CONDA_PKGS_DIRS` into an ephemeral temp directory during installation, runs `mamba/conda clean -afy`, and purges `$CONDA_DIR/pkgs` caches on both success and failure without clobbering `ensure_nanolayer`'s `EXIT` trap. |
| **`/opt/conda` cross-user permission errors & missing `PATH`** | Reuses the non-root owner of `/opt/conda` across chained features via `nanolayer_exec` and persists `CONDA_DIR` + `PATH` via `nanolayer_env_export` alongside interactive `conda.sh` shell hooks. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/conda-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/conda-package:1": {
            "package": "numpy,scipy",
            "envName": "science"
        }
    }
}
```
