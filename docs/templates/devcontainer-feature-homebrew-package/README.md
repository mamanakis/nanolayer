# Dev Container Feature Starter Template (`homebrew-package`)

This directory provides a copy-ready starter template for authoring Linuxbrew / Homebrew [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|:---|:---|
| **`HOME=/root` & `SUDO_UID=0` privilege-drop leaks** | Executes every `brew` command via `nanolayer_exec`, which drops `UID`/`GID` and supplementary groups, resets `HOME`, `USER`, and `LOGNAME` to the target passwd entry, and scrubs `SUDO_*` variables. |
| **Root-owned cache & cross-user prefix conflicts** | Detects and reuses the existing non-root owner of `/home/linuxbrew/.linuxbrew` across chained features, or provisions `linuxbrew` automatically on root-only containers (`--user auto --provision-user linuxbrew`). |
| **Unpruned bottle tarballs & JSON API cache bloat** | Runs `brew cleanup --prune=all -s` and removes `$(brew --cache)` / `${HOME}/.cache/Homebrew` as the non-root Homebrew owner on both success and failure—without clobbering `ensure_nanolayer`'s `EXIT` cleanup trap. |
| **800 MB+ `homebrew-core` git tap clones** | Shallow-clones `Homebrew/brew` (`--depth=1`), sets `HOMEBREW_NO_AUTO_UPDATE=1` during builds to consume Homebrew's JSON bottle API directly, and avoids `brew extract` tap history downloads. |
| **OS prerequisite cache bloat & distro package renames** | Installs `ca-certificates,curl,git,file,procps\|procps-ng,tar,gzip` (and `shadow-utils\|passwd\|shadow` only when `useradd`/`adduser` are missing) via `nanolayer_install_pkg` with automatic OS cache restoration. |
| **Missing `brew` in non-login interactive shells** | Persists `HOMEBREW_PREFIX`, `HOMEBREW_CELLAR`, `HOMEBREW_REPOSITORY`, and `PATH` entries across `/etc/profile.d/nanolayer-homebrew.sh`, `/etc/bash.bashrc`, and `/etc/zsh/zshrc` via `nanolayer_env_export`. |

---

## Template Files

| File | Purpose |
|:---|:---|
| `library_scripts.sh` | Canonical POSIX `sh` bootstrap library (`ensure_nanolayer`, `SHA256SUMS` verification, `nanolayer_exec`, `nanolayer_env_export`, `nanolayer_install_pkg`). |
| `devcontainer-feature.json` | Reference feature manifest exposing `package`, `version`, `shallowInstall`, `flags`, and `installMissingBrew`. |
| `install.sh` | POSIX `sh` entrypoint with `musl` guard, input sanitization, prefix-owner detection, shallow Linuxbrew bootstrap, and guaranteed non-root cache purging. |

---

## 1. Using as a Generic `homebrew-package` Feature

Copy this folder into `src/homebrew-package/` inside your Dev Container Features repository and reference it in `devcontainer.json`:

```json
{
    "features": {
        "ghcr.io/your-org/features/homebrew-package:1": {
            "package": "jq,fd",
            "version": "latest"
        }
    }
}
```

---

## 2. Adapting into a Dedicated Single-Formula Feature

To publish a dedicated feature backed by a Homebrew formula, keep `library_scripts.sh` and `install.sh` intact and hardcode `PACKAGE="${PACKAGE:-my-formula}"` at the top of `install.sh` while exposing only `version` and `shallowInstall` in `devcontainer-feature.json`.
