# Thin Dev Container Feature Template (`yamllint`)

Reference thin ecosystem feature delegating to `pipx-package:1` with zero-branch option passthrough.

## Changes vs. Legacy Feature

- Fixes the copy-pasted `isort` description in `devcontainer-feature.json`.
- Replaces hardcoded `pipx-package:1.1.17` with floating `pipx-package:1` via `nanolayer_devcontainer_feature`.
- Exposes `injections`, `includeDeps`, and `interpreter` and forwards them unconditionally (empty strings resolve back to `pipx-package`'s defaults via `OCIFeatureInstaller._resolve_options`).
