# Thin Dev Container Feature Template (`renovate-cli`)

Reference thin ecosystem feature delegating to `npm-package:1` with zero-branch option passthrough.

## Changes vs. Legacy Feature

- Replaces hardcoded `npm-package:1.1.4` with floating `npm-package:1` via `nanolayer_devcontainer_feature`.
- Exposes `ignoreScripts` passthrough (`OCIFeatureInstaller` resolves empty/default values automatically without shell `if` checks).
- Adds `ghcr.io/devcontainers/features/common-utils` to `installsAfter`.
