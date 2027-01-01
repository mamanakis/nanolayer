#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGES="${PACKAGES:-}"
EPHEMERAL="${EPHEMERAL:-}"
PPAS="${PPAS:-}"
FORCE_PPAS="${FORCEPPASONNONUBUNTU:-${FORCE_PPAS_ON_NON_UBUNTU:-false}}"
CLEAN_PPAS="${CLEANPPAS:-${CLEAN_PPAS:-true}}"
CLEAN_CACHE="${CLEANCACHE:-${CLEAN_CACHE:-true}}"
PRESERVE_APT_LIST="${PRESERVEAPTLIST:-${PRESERVE_APT_LIST:-true}}"

if [ -z "$PACKAGES" ]; then
    echo "No packages specified; skipping apt-get installation."
    exit 0
fi

validate_csv_tokens "packages" "$PACKAGES" true

if [ -n "$EPHEMERAL" ]; then
    validate_csv_tokens "ephemeral" "$EPHEMERAL" true
fi
if [ -n "$PPAS" ]; then
    validate_csv_tokens "ppas" "$PPAS"
fi

DEBIAN_FRONTEND=noninteractive
export DEBIAN_FRONTEND

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

set -- install apt-get "$PACKAGES"

if [ -n "$PPAS" ]; then
    set -- "$@" --ppas "$PPAS"
fi
if [ -n "$EPHEMERAL" ]; then
    set -- "$@" --ephemeral "$EPHEMERAL"
fi
if [ "$FORCE_PPAS" = "true" ]; then
    set -- "$@" --force-ppas-on-non-ubuntu
fi
if [ "$CLEAN_PPAS" = "false" ]; then
    set -- "$@" --no-clean-ppas
fi
if [ "$CLEAN_CACHE" = "false" ]; then
    set -- "$@" --no-clean-cache
fi
if [ "$PRESERVE_APT_LIST" = "false" ]; then
    set -- "$@" --no-preserve-apt-list
fi

"$nanolayer_location" "$@" </dev/null
