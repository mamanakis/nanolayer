#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
FEATURES="${FEATURES:-}"
LOCKED="${LOCKED:-true}"
PREFER_BINSTALL="${PREFERBINSTALL:-${PREFER_BINSTALL:-false}}"
CARGO_INSTALL_ROOT="${CARGOINSTALLROOT:-${CARGO_INSTALL_ROOT:-/usr/local/cargo}}"
EXTRA_PACKAGES="${EXTRAPACKAGES:-${EXTRA_PACKAGES:-}}"
INSTALL_MISSING_CARGO="${INSTALLMISSINGCARGO:-${INSTALL_MISSING_CARGO:-true}}"

if [ -n "$PACKAGE" ]; then
    case "$PACKAGE" in
        *[[:space:]]*)
            echo "ERROR: 'package' must be comma-separated without whitespace (got '$PACKAGE')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "package" "$PACKAGE"
fi

if [ -n "$FEATURES" ]; then
    case "$FEATURES" in
        *[[:space:]]*)
            echo "ERROR: 'features' must be comma-separated without whitespace (got '$FEATURES')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "features" "$FEATURES"
fi

case "$VERSION" in
    "" | -* | *[[:space:]]*)
        echo "ERROR: 'version' must not be empty, start with '-', or contain whitespace (got '$VERSION')." >&2
        exit 1
        ;;
esac

case "$CARGO_INSTALL_ROOT" in
    /*)
        case "$CARGO_INSTALL_ROOT" in
            *[[:space:]]*)
                echo "ERROR: 'cargoInstallRoot' must not contain whitespace (got '$CARGO_INSTALL_ROOT')." >&2
                exit 1
                ;;
        esac
        ;;
    *)
        echo "ERROR: 'cargoInstallRoot' must be an absolute path starting with '/' (got '$CARGO_INSTALL_ROOT')." >&2
        exit 1
        ;;
esac

if [ -n "$EXTRA_PACKAGES" ]; then
    validate_csv_tokens "extraPackages" "$EXTRA_PACKAGES" true
fi

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v cargo >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_CARGO" != "true" ]; then
        echo "ERROR: 'cargo' was not found in PATH and 'installMissingCargo' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,cargo|rust,rustc|rust,gcc|build-base,libc6-dev|musl-dev|glibc-devel,pkg-config|pkgconf"
elif [ -n "$PACKAGE" ]; then
    if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
    if [ "$PREFER_BINSTALL" != "true" ] && ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
        nanolayer_install_pkg "gcc|build-base,libc6-dev|musl-dev|glibc-devel,pkg-config|pkgconf"
    fi
fi

if [ -n "$EXTRA_PACKAGES" ]; then
    nanolayer_install_pkg "$EXTRA_PACKAGES"
fi

_detect_existing_owner() {
    if [ ! -d "$1" ]; then
        return 1
    fi
    _owner=""
    if command -v stat >/dev/null 2>&1; then
        _owner=$(stat -c '%U' "$1" 2>/dev/null || true)
    fi
    if [ -z "$_owner" ] || [ "$_owner" = "UNKNOWN" ]; then
        # shellcheck disable=SC2012
        _owner=$(ls -ld "$1" 2>/dev/null | awk '{print $3}' || true)
    fi
    case "$_owner" in
        "" | root | 0 | UNKNOWN)
            return 1
            ;;
    esac
    if id -u "$_owner" >/dev/null 2>&1; then
        printf '%s\n' "$_owner"
        return 0
    fi
    return 1
}

if ! CARGO_USER=$(_detect_existing_owner "$CARGO_INSTALL_ROOT"); then
    CARGO_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
CARGO_GROUP=$(nanolayer_exec --user "$CARGO_USER" --no-load-profile -- id -gn)

mkdir -p "$CARGO_INSTALL_ROOT/bin"
chown -R "${CARGO_USER}:${CARGO_GROUP}" "$CARGO_INSTALL_ROOT"
chmod -R a+rX "$CARGO_INSTALL_ROOT"

nanolayer_env_export cargo-package --prepend-path "$CARGO_INSTALL_ROOT/bin"

if [ -z "$PACKAGE" ]; then
    exit 0
fi

CARGO_TMP_DIR=$(mktemp -d)
mkdir -p "$CARGO_TMP_DIR/home" "$CARGO_TMP_DIR/target" "$CARGO_TMP_DIR/bin"
chown -R "${CARGO_USER}:${CARGO_GROUP}" "$CARGO_TMP_DIR"

if [ "$PREFER_BINSTALL" = "true" ] && ! command -v cargo-binstall >/dev/null 2>&1; then
    "$nanolayer_location" install gh-release cargo-bins/cargo-binstall cargo-binstall \
        --bin-location "$CARGO_TMP_DIR/bin" || true
fi

# Purge isolated crates.io index, .crate archives, target build artifacts, and ephemeral cargo-binstall.
purge_cargo_caches() {
    rm -rf "$CARGO_TMP_DIR" "$CARGO_INSTALL_ROOT/registry" "$CARGO_INSTALL_ROOT/git"
    chmod -R a+rX "$CARGO_INSTALL_ROOT" 2>/dev/null || true
}

run_as_cargo_user() {
    nanolayer_exec \
        --user "$CARGO_USER" \
        --prepend-path "$CARGO_TMP_DIR/bin" \
        --prepend-path "$CARGO_INSTALL_ROOT/bin" \
        --env "CARGO_HOME=$CARGO_TMP_DIR/home" \
        --env "CARGO_TARGET_DIR=$CARGO_TMP_DIR/target" \
        --env "CARGO_NET_GIT_FETCH_WITH_CLI=true" \
        --env "GIT_TERMINAL_PROMPT=0" \
        -- "$@"
}

_pkg_rest="$PACKAGE"
while [ -n "$_pkg_rest" ]; do
    case "$_pkg_rest" in
        *,*)
            _crate="${_pkg_rest%%,*}"
            _pkg_rest="${_pkg_rest#*,}"
            ;;
        *)
            _crate="$_pkg_rest"
            _pkg_rest=""
            ;;
    esac

    _crate_name="${_crate%%@*}"
    _crate_ver=""
    case "$_crate" in
        *@*)
            _crate_ver="${_crate#*@}"
            ;;
        *)
            if [ "$VERSION" != "latest" ]; then
                _crate_ver="$VERSION"
            fi
            ;;
    esac

    _installed="false"
    if [ "$PREFER_BINSTALL" = "true" ] && [ -z "$FEATURES" ]; then
        if command -v cargo-binstall >/dev/null 2>&1 || [ -x "$CARGO_TMP_DIR/bin/cargo-binstall" ]; then
            set -- cargo-binstall --no-confirm --force --root "$CARGO_INSTALL_ROOT"
            if [ "$LOCKED" = "true" ]; then
                set -- "$@" --locked
            fi
            if [ -n "$_crate_ver" ]; then
                set -- "$@" "${_crate_name}@${_crate_ver}"
            else
                set -- "$@" "$_crate_name"
            fi
            if run_as_cargo_user "$@"; then
                _installed="true"
            fi
        fi
    fi

    if [ "$_installed" != "true" ]; then
        if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
            nanolayer_install_pkg "gcc|build-base,libc6-dev|musl-dev|glibc-devel,pkg-config|pkgconf"
        fi
        set -- cargo install --force --root "$CARGO_INSTALL_ROOT"
        if [ "$LOCKED" = "true" ]; then
            set -- "$@" --locked
        fi
        if [ -n "$FEATURES" ]; then
            set -- "$@" --features "$FEATURES"
        fi
        if [ -n "$_crate_ver" ]; then
            set -- "$@" --version "$_crate_ver"
        fi
        set -- "$@" "$_crate_name"
        if ! run_as_cargo_user "$@"; then
            purge_cargo_caches
            exit 1
        fi
    fi
done

purge_cargo_caches
