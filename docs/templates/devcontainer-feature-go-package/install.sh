#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
GOBIN_TARGET="${GOBIN:-/usr/local/bin}"
STRIP_SYMBOLS="${STRIPSYMBOLS:-${STRIP_SYMBOLS:-true}}"
CGO_ENABLED_OPT="${CGOENABLED:-${CGO_ENABLED_OPT:-false}}"
INSTALL_MISSING_GO="${INSTALLMISSINGGO:-${INSTALL_MISSING_GO:-true}}"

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

case "$GOBIN_TARGET" in
    /*)
        case "$GOBIN_TARGET" in
            *[[:space:]]*)
                echo "ERROR: 'gobin' must not contain whitespace (got '$GOBIN_TARGET')." >&2
                exit 1
                ;;
        esac
        ;;
    *)
        echo "ERROR: 'gobin' must be an absolute path starting with '/' (got '$GOBIN_TARGET')." >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v go >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_GO" != "true" ]; then
        echo "ERROR: 'go' was not found in PATH and 'installMissingGo' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,git,golang|go"
elif [ -n "$PACKAGE" ]; then
    if ! command -v git >/dev/null 2>&1; then
        nanolayer_install_pkg "ca-certificates,git"
    elif [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
fi

if [ "$CGO_ENABLED_OPT" = "true" ] && ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
    nanolayer_install_pkg "gcc|build-base,libc6-dev|musl-dev|glibc-devel"
fi

mkdir -p "$GOBIN_TARGET"
if [ "$GOBIN_TARGET" != "/usr/local/bin" ]; then
    nanolayer_env_export go-package --prepend-path "$GOBIN_TARGET"
fi

if [ -z "$PACKAGE" ]; then
    exit 0
fi

GO_BUILD_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
GO_BUILD_GROUP=$(nanolayer_exec --user "$GO_BUILD_USER" --no-load-profile -- id -gn)

GO_TMP_DIR=$(mktemp -d)
mkdir -p "$GO_TMP_DIR/bin" "$GO_TMP_DIR/gopath" "$GO_TMP_DIR/modcache" "$GO_TMP_DIR/gocache"
chown -R "${GO_BUILD_USER}:${GO_BUILD_GROUP}" "$GO_TMP_DIR"

# Reset read-only Go module cache permissions before deleting temporary build directories.
purge_go_caches() {
    if [ -n "${GO_TMP_DIR:-}" ] && [ -d "$GO_TMP_DIR" ]; then
        chmod -R u+w "$GO_TMP_DIR" 2>/dev/null || true
        rm -rf "$GO_TMP_DIR"
    fi
}

CGO_VAL="0"
if [ "$CGO_ENABLED_OPT" = "true" ]; then
    CGO_VAL="1"
fi

_pkg_rest="$PACKAGE"
while [ -n "$_pkg_rest" ]; do
    case "$_pkg_rest" in
        *,*)
            _mod="${_pkg_rest%%,*}"
            _pkg_rest="${_pkg_rest#*,}"
            ;;
        *)
            _mod="$_pkg_rest"
            _pkg_rest=""
            ;;
    esac

    case "$_mod" in
        *@*)
            _spec="$_mod"
            ;;
        *)
            _spec="${_mod}@${VERSION}"
            ;;
    esac

    set -- go install
    if [ "$STRIP_SYMBOLS" = "true" ]; then
        set -- "$@" -trimpath "-ldflags=-s -w"
    fi
    set -- "$@" "$_spec"

    if ! nanolayer_exec \
        --user "$GO_BUILD_USER" \
        --env "GOBIN=$GO_TMP_DIR/bin" \
        --env "GOPATH=$GO_TMP_DIR/gopath" \
        --env "GOMODCACHE=$GO_TMP_DIR/modcache" \
        --env "GOCACHE=$GO_TMP_DIR/gocache" \
        --env "CGO_ENABLED=$CGO_VAL" \
        --env "GIT_TERMINAL_PROMPT=0" \
        -- "$@"; then
        purge_go_caches
        exit 1
    fi
done

for _built_bin in "$GO_TMP_DIR/bin"/*; do
    if [ -f "$_built_bin" ]; then
        _bin_name=$(basename "$_built_bin")
        cp -f "$_built_bin" "$GOBIN_TARGET/$_bin_name"
        chmod 0755 "$GOBIN_TARGET/$_bin_name"
    fi
done

purge_go_caches
