# Dev Container Feature Starter Template (`cargo-package`)

This directory provides a copy-ready starter template for installing Rust CLI crates via `cargo install` (with optional `cargo-binstall` binary acceleration) in [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|---|---|
| **500 MB–1.5 GB `$CARGO_HOME/registry` & `target/` layer bloat** | Installs binaries into `--root /usr/local/cargo` while isolating `CARGO_HOME` (crates.io index & `.crate` tarballs) and `CARGO_TARGET_DIR` inside an ephemeral `mktemp -d` directory removed on both success and failure. |
| **Slow source builds when precompiled binaries exist** | Setting `preferBinstall=true` stages an ephemeral `cargo-binstall` binary via `gh-release` into the temp directory to fetch precompiled crate releases and removes `cargo-binstall` afterward (zero extra layer bytes). |
| **Root-owned prefixes & missing `PATH` in interactive shells** | Executes Cargo as the non-root prefix owner via `nanolayer_exec` and persists `/usr/local/cargo/bin` across login and interactive shells via `nanolayer_env_export`. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/cargo-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/cargo-package:1": {
            "package": "just,fd-find",
            "preferBinstall": true
        }
    }
}
```
