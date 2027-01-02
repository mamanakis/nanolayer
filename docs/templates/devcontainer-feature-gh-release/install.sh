#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

case "${REPO:-}" in
    "" | -* | /* | */ | */*/* | *[[:space:]]*)
        echo "ERROR: 'repo' must be a valid GitHub 'owner/repo' slug (got '${REPO:-}')." >&2
        exit 1
        ;;
    */*)
        ;;
    *)
        echo "ERROR: 'repo' must be formatted as 'owner/repo' (got '${REPO:-}')." >&2
        exit 1
        ;;
esac

BINARY_NAMES="${BINARYNAMES:-${REPO##*/}}"
validate_csv_tokens "binaryNames" "$BINARY_NAMES"

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
    && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
    && [ ! -f /etc/ssl/cert.pem ]; then
    "$nanolayer_location" install pkg ca-certificates
fi

set -- install gh-release "$REPO" "$BINARY_NAMES" --version "${VERSION:-latest}"

if [ -n "${BINLOCATION:-}" ]; then
    set -- "$@" --bin-location "$BINLOCATION"
fi
if [ -n "${LIBLOCATION:-}" ]; then
    set -- "$@" --lib-location "$LIBLOCATION"
fi
if [ -n "${LIBNAME:-}" ]; then
    set -- "$@" --lib-name "$LIBNAME"
fi
if [ -n "${ASSETREGEX:-}" ]; then
    set -- "$@" --asset-regex "$ASSETREGEX"
fi
if [ -n "${RELEASETAGREGEX:-}" ]; then
    set -- "$@" --release-tag-regex "$RELEASETAGREGEX"
fi
if [ "${PRERELEASE:-false}" = "true" ]; then
    set -- "$@" --prerelease
fi
if [ "${FORCE:-false}" = "true" ]; then
    set -- "$@" --force
fi

"$nanolayer_location" "$@"
