#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

nanolayer_devcontainer_feature \
    "ghcr.io/mamanakis/devcontainers-features/pipx-package:1" \
    --option package="yamllint" \
    --option version="${VERSION:-}" \
    --option injections="${INJECTIONS:-}" \
    --option includeDeps="${INCLUDEDEPS:-}" \
    --option interpreter="${INTERPRETER:-}"
