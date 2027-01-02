#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PLUGIN="${PLUGIN:-}"
VERSION="${VERSION:-latest}"
PLUGIN_REPO="${PLUGINREPO:-${PLUGIN_REPO:-}}"
ASDF_VERSION="${ASDFVERSION:-${ASDF_VERSION:-latest}}"
ASDF_DATA_DIR="${ASDFDATADIR:-${ASDF_DATA_DIR:-/opt/asdf}}"
EXTRA_PACKAGES="${EXTRAPACKAGES:-${EXTRA_PACKAGES:-}}"
INSTALL_MISSING_ASDF="${INSTALLMISSINGASDF:-${INSTALL_MISSING_ASDF:-true}}"

if [ -n "$PLUGIN" ]; then
    case "$PLUGIN" in
        -* | *[!A-Za-z0-9._-]*)
            echo "ERROR: 'plugin' contains invalid characters (got '$PLUGIN')." >&2
            exit 1
            ;;
    esac
fi

case "$VERSION" in
    "" | -* | *[[:space:]]*)
        echo "ERROR: 'version' must not be empty, start with '-', or contain whitespace (got '$VERSION')." >&2
        exit 1
        ;;
esac

case "$ASDF_VERSION" in
    "" | -* | *[[:space:]]*)
        echo "ERROR: 'asdfVersion' must not be empty, start with '-', or contain whitespace (got '$ASDF_VERSION')." >&2
        exit 1
        ;;
esac

if [ -n "$PLUGIN_REPO" ]; then
    case "$PLUGIN_REPO" in
        https://* | http://* | ssh://* | git@*)
            case "$PLUGIN_REPO" in
                *[[:space:]]*)
                    echo "ERROR: 'pluginRepo' must not contain whitespace (got '$PLUGIN_REPO')." >&2
                    exit 1
                    ;;
            esac
            ;;
        *)
            echo "ERROR: 'pluginRepo' must be a valid Git URL starting with https://, http://, ssh://, or git@ (got '$PLUGIN_REPO')." >&2
            exit 1
            ;;
    esac
fi

case "$ASDF_DATA_DIR" in
    /*) ;;
    *)
        echo "ERROR: 'asdfDataDir' must be an absolute path starting with '/' (got '$ASDF_DATA_DIR')." >&2
        exit 1
        ;;
esac

if [ -n "$EXTRA_PACKAGES" ]; then
    validate_csv_tokens "extraPackages" "$EXTRA_PACKAGES" true
fi

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if ! command -v asdf >/dev/null 2>&1; then
    if [ "$INSTALL_MISSING_ASDF" != "true" ]; then
        echo "ERROR: 'asdf' was not found in PATH and 'installMissingAsdf' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,bash,curl,git,tar,gzip,unzip"
    "$nanolayer_location" install gh-release asdf-vm/asdf asdf --version "$ASDF_VERSION"
elif [ -n "$PLUGIN" ]; then
    if ! command -v bash >/dev/null 2>&1 \
        || ! command -v curl >/dev/null 2>&1 \
        || ! command -v git >/dev/null 2>&1; then
        nanolayer_install_pkg "ca-certificates,bash,curl,git,tar,gzip,unzip"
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

if ! ASDF_USER=$(_detect_existing_owner "$ASDF_DATA_DIR"); then
    ASDF_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
ASDF_GROUP=$(nanolayer_exec --user "$ASDF_USER" --no-load-profile -- id -gn)

mkdir -p "$ASDF_DATA_DIR/plugins" "$ASDF_DATA_DIR/installs" "$ASDF_DATA_DIR/shims" "$ASDF_DATA_DIR/downloads"
chown -R "${ASDF_USER}:${ASDF_GROUP}" "$ASDF_DATA_DIR"
chmod -R a+rX "$ASDF_DATA_DIR"

nanolayer_env_export asdf \
    --prepend-path "$ASDF_DATA_DIR/shims" \
    --env "ASDF_DATA_DIR=$ASDF_DATA_DIR"

if [ -z "$PLUGIN" ]; then
    exit 0
fi

run_as_asdf_user() {
    nanolayer_exec \
        --user "$ASDF_USER" \
        --prepend-path "$ASDF_DATA_DIR/shims" \
        --env "ASDF_DATA_DIR=$ASDF_DATA_DIR" \
        --env "GIT_TERMINAL_PROMPT=0" \
        -- "$@"
}

# Remove downloaded source archives without overriding ensure_nanolayer's EXIT trap.
purge_asdf_downloads() {
    rm -rf "$ASDF_DATA_DIR/downloads"
    mkdir -p "$ASDF_DATA_DIR/downloads"
    chown "${ASDF_USER}:${ASDF_GROUP}" "$ASDF_DATA_DIR/downloads"
    chmod -R a+rX "$ASDF_DATA_DIR" 2>/dev/null || true
}

if ! run_as_asdf_user sh -eu -c 'asdf plugin list 2>/dev/null | grep -Fxq "$1"' sh "$PLUGIN"; then
    if [ -n "$PLUGIN_REPO" ]; then
        if ! run_as_asdf_user asdf plugin add "$PLUGIN" "$PLUGIN_REPO"; then
            purge_asdf_downloads
            exit 1
        fi
    else
        if ! run_as_asdf_user asdf plugin add "$PLUGIN"; then
            purge_asdf_downloads
            exit 1
        fi
    fi
fi

TARGET_VERSION="$VERSION"
if [ "$TARGET_VERSION" = "latest" ]; then
    _resolved_latest=$(run_as_asdf_user asdf latest "$PLUGIN" 2>/dev/null || true)
    if [ -n "$_resolved_latest" ]; then
        TARGET_VERSION="$_resolved_latest"
    fi
fi

if ! run_as_asdf_user asdf install "$PLUGIN" "$TARGET_VERSION"; then
    purge_asdf_downloads
    exit 1
fi

# Support both Go-based asdf >= 0.16 ('asdf set -u') and legacy bash asdf <= 0.15 ('asdf global').
if run_as_asdf_user sh -c 'asdf set --help >/dev/null 2>&1'; then
    run_as_asdf_user asdf set -u "$PLUGIN" "$TARGET_VERSION"
else
    run_as_asdf_user asdf global "$PLUGIN" "$TARGET_VERSION"
fi

run_as_asdf_user asdf reshim "$PLUGIN" "$TARGET_VERSION" || true
purge_asdf_downloads
