#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
ENV_NAME="${ENVNAME:-${ENV_NAME:-default}}"
PYTHON_SPEC="${PYTHON:-}"
VENV_IN_PROJECT="${VENVINPROJECT:-${VENV_IN_PROJECT:-true}}"
INSTALL_MISSING_PIPENV="${INSTALLMISSINGPIPENV:-${INSTALL_MISSING_PIPENV:-true}}"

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

case "$ENV_NAME" in
    "" | -* | *[!A-Za-z0-9._-]*)
        echo "ERROR: 'envName' must contain only letters, digits, '.', '_', or '-' and not start with '-' (got '$ENV_NAME')." >&2
        exit 1
        ;;
esac

case "$PYTHON_SPEC" in
    -* | *[[:space:]]*)
        echo "ERROR: 'python' must not start with '-' or contain whitespace (got '$PYTHON_SPEC')." >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v pipenv >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_PIPENV" != "true" ]; then
        echo "ERROR: 'pipenv' was not found in PATH and 'installMissingPipenv' is false." >&2
        exit 1
    fi
    if ! nanolayer_install_pkg "ca-certificates,python3,python3-venv|python3,pipenv"; then
        nanolayer_install_pkg "ca-certificates,python3,python3-venv|python3,python3-pip"
        python3 -m venv /opt/pipenv-cli
        PIP_NO_CACHE_DIR=1 /opt/pipenv-cli/bin/pip install --no-cache-dir --disable-pip-version-check pipenv
        ln -sf /opt/pipenv-cli/bin/pipenv /usr/local/bin/pipenv
    fi
elif [ -n "$PACKAGE" ]; then
    if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
fi

if [ "$VENV_IN_PROJECT" = "true" ]; then
    nanolayer_env_export pipenv \
        --env "PIPENV_VENV_IN_PROJECT=1" \
        --env "PIPENV_NOSPIN=1"
else
    nanolayer_env_export pipenv --env "PIPENV_NOSPIN=1"
fi

if [ -z "$PACKAGE" ]; then
    exit 0
fi

PIPENV_ROOT="/opt/pipenv"
ENV_DIR="$PIPENV_ROOT/envs/$ENV_NAME"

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

if ! PIPENV_USER=$(_detect_existing_owner "$PIPENV_ROOT"); then
    PIPENV_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
PIPENV_GROUP=$(nanolayer_exec --user "$PIPENV_USER" --no-load-profile -- id -gn)

mkdir -p "$ENV_DIR"
chown -R "${PIPENV_USER}:${PIPENV_GROUP}" "$PIPENV_ROOT"

PIPENV_TMP_CACHE=$(mktemp -d)
chown -R "${PIPENV_USER}:${PIPENV_GROUP}" "$PIPENV_TMP_CACHE"

# Clean isolated pipenv & pip caches without overriding ensure_nanolayer's EXIT trap.
purge_pipenv_caches() {
    rm -rf "$PIPENV_TMP_CACHE"
    chmod -R a+rX "$PIPENV_ROOT" 2>/dev/null || true
}

set -- pipenv install
if [ -n "$PYTHON_SPEC" ]; then
    set -- "$@" --python "$PYTHON_SPEC"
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
    set -- "$@" "$_spec"
done

if ! nanolayer_exec \
    --user "$PIPENV_USER" \
    --cwd "$ENV_DIR" \
    --env "PIPENV_VENV_IN_PROJECT=1" \
    --env "PIPENV_YES=1" \
    --env "PIPENV_NOSPIN=1" \
    --env "PIPENV_HIDE_EMOJIS=1" \
    --env "PIPENV_CACHE_DIR=$PIPENV_TMP_CACHE/pipenv" \
    --env "PIP_CACHE_DIR=$PIPENV_TMP_CACHE/pip" \
    --env "PIP_NO_CACHE_DIR=1" \
    --env "PIP_DISABLE_PIP_VERSION_CHECK=1" \
    -- "$@"; then
    purge_pipenv_caches
    exit 1
fi

if [ -d "$ENV_DIR/.venv/bin" ] && [ -d /usr/local/bin ]; then
    for _bin_path in "$ENV_DIR/.venv/bin"/*; do
        if [ -x "$_bin_path" ] && [ ! -d "$_bin_path" ]; then
            _bin_name=$(basename "$_bin_path")
            case "$_bin_name" in
                python* | pip* | wheel* | activate* | easy_install* | pydoc*)
                    ;;
                *)
                    if [ ! -e "/usr/local/bin/$_bin_name" ]; then
                        ln -s "$_bin_path" "/usr/local/bin/$_bin_name"
                    fi
                    ;;
            esac
        fi
    done
fi

purge_pipenv_caches
