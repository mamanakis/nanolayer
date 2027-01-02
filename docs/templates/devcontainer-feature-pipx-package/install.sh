#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
INJECTIONS="${INJECTIONS:-}"
INCLUDE_DEPS="${INCLUDEDEPS:-${INCLUDE_DEPS:-false}}"
INTERPRETER="${INTERPRETER:-}"
PIPX_HOME="${PIPXHOME:-${PIPX_HOME:-/opt/pipx}}"
PIPX_BIN_DIR="${PIPXBINDIR:-${PIPX_BIN_DIR:-/opt/pipx/bin}}"
INSTALL_MISSING_PIPX="${INSTALLMISSINGPIPX:-${INSTALL_MISSING_PIPX:-true}}"

if [ -n "$PACKAGE" ]; then
    case "$PACKAGE" in
        *[[:space:]]*)
            echo "ERROR: 'package' must be comma-separated without whitespace (got '$PACKAGE')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "package" "$PACKAGE"
fi

if [ -n "$INJECTIONS" ]; then
    # Normalize space-delimited legacy inputs to comma-delimited tokens before validating.
    INJECTIONS=$(printf '%s' "$INJECTIONS" | tr ' ' ',')
    validate_csv_tokens "injections" "$INJECTIONS"
fi

case "$VERSION" in
    "" | -* | *[[:space:]]*)
        echo "ERROR: 'version' must not be empty, start with '-', or contain whitespace (got '$VERSION')." >&2
        exit 1
        ;;
esac

case "$INTERPRETER" in
    -* | *[[:space:]]*)
        echo "ERROR: 'interpreter' must not start with '-' or contain whitespace (got '$INTERPRETER')." >&2
        exit 1
        ;;
esac

case "$PIPX_HOME" in
    /*) ;;
    *)
        echo "ERROR: 'pipxHome' must be an absolute path starting with '/' (got '$PIPX_HOME')." >&2
        exit 1
        ;;
esac

case "$PIPX_BIN_DIR" in
    /*) ;;
    *)
        echo "ERROR: 'pipxBinDir' must be an absolute path starting with '/' (got '$PIPX_BIN_DIR')." >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v pipx >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_PIPX" != "true" ]; then
        echo "ERROR: 'pipx' was not found in PATH and 'installMissingPipx' is false." >&2
        exit 1
    fi
    if ! nanolayer_install_pkg "ca-certificates,python3,python3-venv|python3,pipx|python-pipx"; then
        nanolayer_install_pkg "ca-certificates,python3,python3-venv|python3,python3-pip"
        python3 -m venv /opt/pipx-cli
        PIP_NO_CACHE_DIR=1 /opt/pipx-cli/bin/pip install --no-cache-dir --disable-pip-version-check pipx
        ln -sf /opt/pipx-cli/bin/pipx /usr/local/bin/pipx
    fi
elif [ -n "$PACKAGE" ]; then
    if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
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

if ! PIPX_USER=$(_detect_existing_owner "$PIPX_HOME"); then
    PIPX_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
PIPX_GROUP=$(nanolayer_exec --user "$PIPX_USER" --no-load-profile -- id -gn)

mkdir -p "$PIPX_HOME" "$PIPX_BIN_DIR"
chown -R "${PIPX_USER}:${PIPX_GROUP}" "$PIPX_HOME" "$PIPX_BIN_DIR"
chmod -R a+rX "$PIPX_HOME" "$PIPX_BIN_DIR"

nanolayer_env_export pipx \
    --prepend-path "$PIPX_BIN_DIR" \
    --env "PIPX_HOME=$PIPX_HOME" \
    --env "PIPX_BIN_DIR=$PIPX_BIN_DIR"

if [ -z "$PACKAGE" ]; then
    exit 0
fi

PIPX_TMP_CACHE=$(mktemp -d)
chown -R "${PIPX_USER}:${PIPX_GROUP}" "$PIPX_TMP_CACHE"

run_as_pipx_user() {
    nanolayer_exec \
        --user "$PIPX_USER" \
        --env "PIPX_HOME=$PIPX_HOME" \
        --env "PIPX_BIN_DIR=$PIPX_BIN_DIR" \
        --env "PIP_NO_CACHE_DIR=1" \
        --env "PIP_DISABLE_PIP_VERSION_CHECK=1" \
        --env "PIP_CACHE_DIR=$PIPX_TMP_CACHE" \
        --env "PYTHONNOUSERSITE=1" \
        -- "$@"
}

# Purge pipx shared/build caches without overriding ensure_nanolayer's EXIT trap.
purge_pipx_caches() {
    rm -rf "$PIPX_TMP_CACHE" "$PIPX_HOME/.cache" "$PIPX_HOME/logs"
    chmod -R a+rX "$PIPX_HOME" "$PIPX_BIN_DIR" 2>/dev/null || true
}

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

    _base_pkg="${_pkg%%[<>=!~@\[]*}"
    if [ "$VERSION" != "latest" ]; then
        case "$_pkg" in
            *[<>=!~@]*)
                _spec="$_pkg"
                ;;
            *)
                _spec="${_pkg}==${VERSION}"
                ;;
        esac
    else
        _spec="$_pkg"
    fi

    set -- pipx install --force --pip-args=--no-cache-dir
    if [ "$INCLUDE_DEPS" = "true" ]; then
        set -- "$@" --include-deps
    fi
    if [ -n "$INTERPRETER" ]; then
        set -- "$@" --python "$INTERPRETER"
    fi
    set -- "$@" "$_spec"

    if ! run_as_pipx_user "$@"; then
        purge_pipx_caches
        exit 1
    fi

    if [ -n "$INJECTIONS" ]; then
        set -- pipx inject "$_base_pkg" --pip-args=--no-cache-dir
        _inj_rest="$INJECTIONS"
        while [ -n "$_inj_rest" ]; do
            case "$_inj_rest" in
                *,*)
                    _inj="${_inj_rest%%,*}"
                    _inj_rest="${_inj_rest#*,}"
                    ;;
                *)
                    _inj="$_inj_rest"
                    _inj_rest=""
                    ;;
            esac
            set -- "$@" "$_inj"
        done
        if ! run_as_pipx_user "$@"; then
            purge_pipx_caches
            exit 1
        fi
    fi
done

if [ "$PIPX_BIN_DIR" != "/usr/local/bin" ] && [ -d /usr/local/bin ]; then
    for _bin_path in "$PIPX_BIN_DIR"/*; do
        if [ -x "$_bin_path" ]; then
            _bin_name=$(basename "$_bin_path")
            if [ ! -e "/usr/local/bin/$_bin_name" ]; then
                ln -s "$_bin_path" "/usr/local/bin/$_bin_name"
            fi
        fi
    done
fi

purge_pipx_caches
