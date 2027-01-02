# Dev Container Feature Starter Template (`asdf-package`)

This directory provides a copy-ready starter template for authoring [`asdf`](https://asdf-vm.com/) runtime and tool [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|:---|:---|
| **Legacy `~/.asdf` git-clone & `.bashrc` sourcing breakage (`asdf v0.16+`)** | Installs the standalone Go `asdf` release directly via `nanolayer install gh-release asdf-vm/asdf asdf` and exports `ASDF_DATA_DIR=/opt/asdf` + `/opt/asdf/shims` across all login and interactive shells via `nanolayer_env_export`. |
| **CLI subcommand break between `asdf <= 0.15` (`global`) and `asdf >= 0.16` (`set -u`)** | Probes `asdf set --help` so both modern `asdf v0.16+` (`asdf set -u`) and pre-installed legacy `asdf` (`asdf global`) record `~/.tool-versions` cleanly. |
| **Cross-user UID conflicts & residual source tarballs** | Reuses the existing non-root owner of `/opt/asdf` across chained features via `nanolayer_exec` and purges `/opt/asdf/downloads` on both success and failure. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/asdf-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/asdf-package:1": {
            "plugin": "direnv",
            "version": "latest"
        }
    }
}
```
