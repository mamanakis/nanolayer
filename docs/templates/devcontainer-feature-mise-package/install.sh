#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

TOOL="${TOOL:-${PACKAGE:-}}"
VERSION="${VERSION:-latest}"
MISE_VERSION="${MISEVERSION:-${MISE_VERSION:-latest}}"
MISE_DATA_DIR="${MISEDATADIR:-${MISE_DATA_DIR:-/opt/mise}}"
EXTRA_PACKAGES="${EXTRAPACKAGES:-${EXTRA_PACKAGES:-}}"
INSTALL_MISSING_MISE="${INSTALLMISSINGMISE:-${INSTALL_MISSING_MISE:-true}}"

if [ -n "$TOOL" ]; then
    case "$TOOL" in
        *[[:space:]]*)
            echo "ERROR: 'tool' must be comma-separated without whitespace (got '$TOOL')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "tool" "$TOOL"
fi

for _ver_pair in "version:$VERSION" "miseVersion:$MISE_VERSION"; do
    _label="${_ver_pair%%:*}"
    _val="${_ver_pair#*:}"
    case "$_val" in
        "" | -* | *[[:space:]]*)
            echo "ERROR: '$_label' must not be empty, start with '-', or contain whitespace (got '$_val')." >&2
            exit 1
            ;;
    esac
done

case "$MISE_DATA_DIR" in
    /*)
        case "$MISE_DATA_DIR" in
            *[[:space:]]*)
                echo "ERROR: 'miseDataDir' must not contain whitespace (got '$MISE_DATA_DIR')." >&2
                exit 1
                ;;
        esac
        ;;
    *)
        echo "ERROR: 'miseDataDir' must be an absolute path starting with '/' (got '$MISE_DATA_DIR')." >&2
        exit 1
        ;;
esac

if [ -n "$EXTRA_PACKAGES" ]; then
    validate_csv_tokens "extraPackages" "$EXTRA_PACKAGES" true
fi

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v mise >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_MISE" != "true" ]; then
        echo "ERROR: 'mise' was not found in PATH and 'installMissingMise' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,curl,git,tar,gzip,xz-utils|xz,unzip"
    "$nanolayer_location" install gh-release jdx/mise mise --version "$MISE_VERSION"
elif [ -n "$TOOL" ]; then
    if ! command -v curl >/dev/null 2>&1 \
        || ! command -v git >/dev/null 2>&1 \
        || ! command -v tar >/dev/null 2>&1; then
        nanolayer_install_pkg "ca-certificates,curl,git,tar,gzip,xz-utils|xz,unzip"
    elif [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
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

if ! MISE_USER=$(_detect_existing_owner "$MISE_DATA_DIR"); then
    MISE_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
MISE_GROUP=$(nanolayer_exec --user "$MISE_USER" --no-load-profile -- id -gn)

MISE_CONFIG_DIR="$MISE_DATA_DIR/config"
MISE_STATE_DIR="$MISE_DATA_DIR/state"

mkdir -p "$MISE_DATA_DIR/installs" "$MISE_DATA_DIR/shims" "$MISE_DATA_DIR/downloads" "$MISE_CONFIG_DIR" "$MISE_STATE_DIR"
chown -R "${MISE_USER}:${MISE_GROUP}" "$MISE_DATA_DIR"
chmod -R a+rX "$MISE_DATA_DIR"

nanolayer_env_export mise \
    --prepend-path "$MISE_DATA_DIR/shims" \
    --env "MISE_DATA_DIR=$MISE_DATA_DIR" \
    --env "MISE_CONFIG_DIR=$MISE_CONFIG_DIR" \
    --env "MISE_STATE_DIR=$MISE_STATE_DIR"

if [ -z "$TOOL" ]; then
    exit 0
fi

MISE_TMP_CACHE=$(mktemp -d)
chown -R "${MISE_USER}:${MISE_GROUP}" "$MISE_TMP_CACHE"

run_as_mise_user() {
    nanolayer_exec \
        --user "$MISE_USER" \
        --prepend-path "$MISE_DATA_DIR/shims" \
        --env "MISE_DATA_DIR=$MISE_DATA_DIR" \
        --env "MISE_CONFIG_DIR=$MISE_CONFIG_DIR" \
        --env "MISE_STATE_DIR=$MISE_STATE_DIR" \
        --env "MISE_CACHE_DIR=$MISE_TMP_CACHE" \
        --env "MISE_YES=1" \
        --env "MISE_QUIET=1" \
        --env "GIT_TERMINAL_PROMPT=0" \
        -- "$@"
}

# Clean temporary caches and downloaded tarballs without overriding ensure_nanolayer's EXIT trap.
purge_mise_caches() {
    rm -rf "$MISE_TMP_CACHE" "$MISE_DATA_DIR/downloads"
    mkdir -p "$MISE_DATA_DIR/downloads"
    chown "${MISE_USER}:${MISE_GROUP}" "$MISE_DATA_DIR/downloads"
    chmod -R a+rX "$MISE_DATA_DIR" 2>/dev/null || true
}

set -- mise use --global --yes
_tool_rest="$TOOL"
while [ -n "$_tool_rest" ]; do
    case "$_tool_rest" in
        *,*)
            _item="${_tool_rest%%,*}"
            _tool_rest="${_tool_rest#*,}"
            ;;
        *)
            _item="$_tool_rest"
            _tool_rest=""
            ;;
    esac

    case "$_item" in
        *@*)
            _spec="$_item"
            ;;
        *)
            _spec="${_item}@${VERSION}"
            ;;
    esac
    set -- "$@" "$_spec"
done

if ! run_as_mise_user "$@"; then
    purge_mise_caches
    exit 1
fi

run_as_mise_user mise reshim || true
purge_mise_caches
