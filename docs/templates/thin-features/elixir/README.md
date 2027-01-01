# Thin Dev Container Feature Template (`elixir`)

Reference thin runtime feature delegating to in-repo `asdf-package:1` with zero-branch option passthrough.

## Changes vs. Legacy Feature

- Replaces hardcoded `asdf-package:1.1.5` with floating `asdf-package:1` (upgrading from legacy `~/.asdf` git clones to the standalone Go `asdf >= 0.16` release binary under `/opt/asdf`).
- Exposes optional `extraPackages` passthrough (supporting cross-distro `pkgA|pkgB` fallbacks such as `erlang-nox|erlang`).
- Note: For `asdf`-backed features whose upstream projects now publish standalone Linux binaries on GitHub Releases, prefer promoting directly to `nanolayer_gh_release`.
