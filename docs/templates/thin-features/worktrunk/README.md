# Thin Dev Container Feature Template (`worktrunk`)

Reference thin feature for [`max-sixty/worktrunk`](https://github.com/max-sixty/worktrunk) (`wt`) demonstrating `assetRegex` workaround retirement in `nanolayer >= v1.0.0`.

## Changes vs. Legacy Feature

- Retires `--option assetRegex='worktrunk.*(tar).*'` (`AssetResolver` now excludes `.sha256` / metadata sidecars and selects the matching `gnu` or `musl` `.tar.xz` archive natively).
- Replaces `devcontainer-feature "ghcr.io/.../gh-release:1.0.31"` with direct `nanolayer_gh_release "max-sixty/worktrunk" "wt"`.
- Populates `installsAfter` with `common-utils` and `gh-release`.
