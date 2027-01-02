#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
WITH_PACKAGES="${WITHPACKAGES:-${WITH_PACKAGES:-}}"
PYTHON_SPEC="${PYTHON:-}"
UV_VERSION="${UVVERSION:-${UV_VERSION:-latest}}"
UV_TOOL_DIR="${UVTOOLDIR:-${UV_TOOL_DIR:-/opt/uv/tools}}"
UV_TOOL_BIN_DIR="${UVTOOLBINDIR:-${UV_TOOL_BIN_DIR:-/opt/uv/bin}}"
UV_PYTHON_INSTALL_DIR="${UVPYTHONINSTALLDIR:-${UV_PYTHON_INSTALL_DIR:-/opt/uv/python}}"
INSTALL_MISSING_UV="${INSTALLMISSINGUV:-${INSTALL_MISSING_UV:-true}}"

if [ -n "$PACKAGE" ]; then
    case "$PACKAGE" in
        *[[:space:]]*)
            echo "ERROR: 'package' must be comma-separated without whitespace (got '$PACKAGE')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "package" "$PACKAGE"
fi

if [ -n "$WITH_PACKAGES" ]; then
    WITH_PACKAGES=$(printf '%s' "$WITH_PACKAGES" | tr ' ' ',')
    validate_csv_tokens "withPackages" "$WITH_PACKAGES"
fi

for _ver_pair in "version:$VERSION" "uvVersion:$UV_VERSION"; do
    _label="${_ver_pair%%:*}"
    _val="${_ver_pair#*:}"
    case "$_val" in
        "" | -* | *[[:space:]]*)
            echo "ERROR: '$_label' must not be empty, start with '-', or contain whitespace (got '$_val')." >&2
            exit 1
            ;;
    esac
done

case "$PYTHON_SPEC" in
    -* | *[[:space:]]*)
        echo "ERROR: 'python' must not start with '-' or contain whitespace (got '$PYTHON_SPEC')." >&2
        exit 1
        ;;
esac

for _dir_pair in "uvToolDir:$UV_TOOL_DIR" "uvToolBinDir:$UV_TOOL_BIN_DIR" "uvPythonInstallDir:$UV_PYTHON_INSTALL_DIR"; do
    _label="${_dir_pair%%:*}"
    _val="${_dir_pair#*:}"
    case "$_val" in
        /*)
            case "$_val" in
                *[[:space:]]*)
                    echo "ERROR: '$_label' must not contain whitespace (got '$_val')." >&2
                    exit 1
                    ;;
            esac
            ;;
        *)
            echo "ERROR: '$_label' must be an absolute path starting with '/' (got '$_val')." >&2
            exit 1
            ;;
    esac
done

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v uv >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_UV" != "true" ]; then
        echo "ERROR: 'uv' was not found in PATH and 'installMissingUv' is false." >&2
        exit 1
    fi
    if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
    "$nanolayer_location" install gh-release astral-sh/uv uv,uvx --version "$UV_VERSION"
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

if ! UV_USER=$(_detect_existing_owner "$UV_TOOL_DIR"); then
    UV_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
UV_GROUP=$(nanolayer_exec --user "$UV_USER" --no-load-profile -- id -gn)

mkdir -p "$UV_TOOL_DIR" "$UV_TOOL_BIN_DIR" "$UV_PYTHON_INSTALL_DIR"
chown -R "${UV_USER}:${UV_GROUP}" "$UV_TOOL_DIR" "$UV_TOOL_BIN_DIR" "$UV_PYTHON_INSTALL_DIR"
chmod -R a+rX "$UV_TOOL_DIR" "$UV_TOOL_BIN_DIR" "$UV_PYTHON_INSTALL_DIR"

nanolayer_env_export uv \
    --prepend-path "$UV_TOOL_BIN_DIR" \
    --env "UV_TOOL_DIR=$UV_TOOL_DIR" \
    --env "UV_TOOL_BIN_DIR=$UV_TOOL_BIN_DIR" \
    --env "UV_PYTHON_INSTALL_DIR=$UV_PYTHON_INSTALL_DIR" \
    --env "UV_LINK_MODE=copy"

if [ -z "$PACKAGE" ]; then
    exit 0
fi

UV_TMP_CACHE=$(mktemp -d)
chown -R "${UV_USER}:${UV_GROUP}" "$UV_TMP_CACHE"

# Clean isolated uv cache without overriding ensure_nanolayer's EXIT trap.
purge_uv_caches() {
    rm -rf "$UV_TMP_CACHE"
    chmod -R a+rX "$UV_TOOL_DIR" "$UV_TOOL_BIN_DIR" "$UV_PYTHON_INSTALL_DIR" 2>/dev/null || true
}

run_as_uv_user() {
    nanolayer_exec \
        --user "$UV_USER" \
        --env "UV_TOOL_DIR=$UV_TOOL_DIR" \
        --env "UV_TOOL_BIN_DIR=$UV_TOOL_BIN_DIR" \
        --env "UV_PYTHON_INSTALL_DIR=$UV_PYTHON_INSTALL_DIR" \
        --env "UV_CACHE_DIR=$UV_TMP_CACHE" \
        --env "UV_LINK_MODE=copy" \
        --env "UV_NO_PROGRESS=1" \
        -- "$@"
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

    set -- uv tool install --force --no-cache
    if [ -n "$PYTHON_SPEC" ]; then
        set -- "$@" --python "$PYTHON_SPEC"
    fi
    if [ -n "$WITH_PACKAGES" ]; then
        _with_rest="$WITH_PACKAGES"
        while [ -n "$_with_rest" ]; do
            case "$_with_rest" in
                *,*)
                    _with_pkg="${_with_rest%%,*}"
                    _with_rest="${_with_rest#*,}"
                    ;;
                *)
                    _with_pkg="$_with_rest"
                    _with_rest=""
                    ;;
            esac
            set -- "$@" --with "$_with_pkg"
        done
    fi
    set -- "$@" "$_spec"

    if ! run_as_uv_user "$@"; then
        purge_uv_caches
        exit 1
    fi
done

if [ "$UV_TOOL_BIN_DIR" != "/usr/local/bin" ] && [ -d /usr/local/bin ]; then
    for _bin_path in "$UV_TOOL_BIN_DIR"/*; do
        if [ -x "$_bin_path" ]; then
            _bin_name=$(basename "$_bin_path")
            if [ ! -e "/usr/local/bin/$_bin_name" ]; then
                ln -s "$_bin_path" "/usr/local/bin/$_bin_name"
            fi
        fi
    done
fi

purge_uv_caches
