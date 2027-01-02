#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
PREFIX="${PREFIX:-/usr/local}"
IGNORE_SCRIPTS="${IGNORESCRIPTS:-${IGNORE_SCRIPTS:-false}}"
INSTALL_MISSING_NPM="${INSTALLMISSINGNPM:-${INSTALL_MISSING_NPM:-true}}"

if [ -n "$PACKAGE" ]; then
    case "$PACKAGE" in
        *[[:space:]]*)
            echo "ERROR: 'package' must be comma-separated without whitespace (got '$PACKAGE')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "package" "$PACKAGE"
fi

case "$VERSION" in
    "" | -* | *[[:space:]]*)
        echo "ERROR: 'version' must not be empty, start with '-', or contain whitespace (got '$VERSION')." >&2
        exit 1
        ;;
esac

case "$PREFIX" in
    /*)
        case "$PREFIX" in
            *[[:space:]]*)
                echo "ERROR: 'prefix' must not contain whitespace (got '$PREFIX')." >&2
                exit 1
                ;;
        esac
        ;;
    *)
        echo "ERROR: 'prefix' must be an absolute path starting with '/' (got '$PREFIX')." >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v npm >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_NPM" != "true" ]; then
        echo "ERROR: 'npm' was not found in PATH and 'installMissingNpm' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,nodejs,npm"
elif [ -n "$PACKAGE" ]; then
    if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
fi

mkdir -p "$PREFIX/bin" "$PREFIX/lib"
nanolayer_env_export npm-package --prepend-path "$PREFIX/bin"

if [ -z "$PACKAGE" ]; then
    exit 0
fi

NPM_TMP_DIR=$(mktemp -d)

# Clean isolated npm cache/logs directory without overriding ensure_nanolayer's EXIT trap.
cleanup_npm_tmp() {
    if [ -n "${NPM_TMP_DIR:-}" ] && [ -d "$NPM_TMP_DIR" ]; then
        rm -rf "$NPM_TMP_DIR"
    fi
}

set -- npm install -g --prefix "$PREFIX" --no-fund --no-audit
if [ "$IGNORE_SCRIPTS" = "true" ]; then
    set -- "$@" --ignore-scripts
fi

_pkg_rest="$PACKAGE"
while [ -n "$_pkg_rest" ]; do
    case "$_pkg_rest" in
        *,*)
            _pkg="${_pkg_rest%%,*}"
            _pkg_rest="${_pkg_rest#*,}"
            ;;
        *)
            _pkg="$_pkg_rest"
            _pkg_rest=""
            ;;
    esac

    _without_lead_at="${_pkg#@}"
    case "$_without_lead_at" in
        *@*)
            _spec="$_pkg"
            ;;
        *)
            _spec="${_pkg}@${VERSION}"
            ;;
    esac
    set -- "$@" "$_spec"
done

if ! NPM_CONFIG_CACHE="$NPM_TMP_DIR/cache" \
    NPM_CONFIG_LOGS_DIR="$NPM_TMP_DIR/logs" \
    NPM_CONFIG_UPDATE_NOTIFIER=false \
    "$@" </dev/null; then
    cleanup_npm_tmp
    exit 1
fi

cleanup_npm_tmp
