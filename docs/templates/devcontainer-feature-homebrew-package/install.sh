#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

if [ "$(detect_libc)" = "musl" ]; then
    echo "ERROR: Homebrew on Linux (Linuxbrew) requires glibc and is not supported on musl distributions (such as Alpine)." >&2
    exit 1
fi

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
SHALLOW_INSTALL="${SHALLOWINSTALL:-false}"
INSTALL_MISSING_BREW="${INSTALLMISSINGBREW:-true}"
EXTRA_FLAGS="${FLAGS:-}"

if [ -n "$PACKAGE" ]; then
    validate_csv_tokens "package" "$PACKAGE"
fi

case "$VERSION" in
    "" | -* | *[[:space:]]*)
        echo "ERROR: 'version' must not be empty, start with '-', or contain whitespace (got '$VERSION')." >&2
        exit 1
        ;;
esac

case "$EXTRA_FLAGS" in
    *[!A-Za-z0-9_./=+:[:space:]-]*)
        echo "ERROR: 'flags' contains unsupported shell characters: '$EXTRA_FLAGS'" >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

BREW_PREFIX="/home/linuxbrew/.linuxbrew"
BREW_BIN="$BREW_PREFIX/bin/brew"

# Reuse the existing non-root owner of /home/linuxbrew/.linuxbrew when present
# so chained features never mix UIDs inside a shared Homebrew prefix.
_detect_existing_brew_owner() {
    if [ ! -d "$BREW_PREFIX" ]; then
        return 1
    fi
    _owner=""
    if command -v stat >/dev/null 2>&1; then
        _owner=$(stat -c '%U' "$BREW_PREFIX" 2>/dev/null || true)
    fi
    if [ -z "$_owner" ] || [ "$_owner" = "UNKNOWN" ]; then
        # shellcheck disable=SC2012
        _owner=$(ls -ld "$BREW_PREFIX" 2>/dev/null | awk '{print $3}' || true)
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

if [ ! -x "$BREW_BIN" ]; then
    if [ "$INSTALL_MISSING_BREW" != "true" ]; then
        echo "ERROR: Homebrew was not found at '$BREW_BIN' and 'installMissingBrew' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,curl,git,file,procps|procps-ng,tar,gzip"
elif [ -n "$PACKAGE" ]; then
    if [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -f /etc/pki/tls/certs/ca-bundle.crt ] \
        && [ ! -f /etc/ssl/cert.pem ]; then
        nanolayer_install_pkg "ca-certificates"
    fi
    if ! command -v curl >/dev/null 2>&1 || ! command -v git >/dev/null 2>&1; then
        nanolayer_install_pkg "ca-certificates,curl,git,file,procps|procps-ng"
    fi
fi

if ! BREW_USER=$(_detect_existing_brew_owner); then
    if ! command -v useradd >/dev/null 2>&1 && ! command -v adduser >/dev/null 2>&1; then
        nanolayer_install_pkg "shadow-utils|passwd|shadow"
    fi
    BREW_USER=$(nanolayer_exec --user auto --provision-user linuxbrew --no-load-profile -- sh -c 'printf "%s" "$USER"')
fi
BREW_GROUP=$(nanolayer_exec --user "$BREW_USER" --no-load-profile -- id -gn)

if [ ! -x "$BREW_BIN" ]; then
    mkdir -p "$BREW_PREFIX/Homebrew" "$BREW_PREFIX/bin" "$BREW_PREFIX/sbin" \
        "$BREW_PREFIX/Cellar" "$BREW_PREFIX/Caskroom" "$BREW_PREFIX/etc" \
        "$BREW_PREFIX/include" "$BREW_PREFIX/lib" "$BREW_PREFIX/opt" \
        "$BREW_PREFIX/share" "$BREW_PREFIX/var"
    chown -R "${BREW_USER}:${BREW_GROUP}" /home/linuxbrew

    if [ ! -d "$BREW_PREFIX/Homebrew/.git" ]; then
        nanolayer_exec --user "$BREW_USER" --no-load-profile \
            --env "GIT_TERMINAL_PROMPT=0" \
            -- git clone --depth=1 https://github.com/Homebrew/brew "$BREW_PREFIX/Homebrew"
    fi
    nanolayer_exec --user "$BREW_USER" --no-load-profile \
        -- ln -sf ../Homebrew/bin/brew "$BREW_BIN"
fi

# Prepend sbin first and bin second so $BREW_PREFIX/bin leads in PATH across login & interactive shells.
nanolayer_env_export homebrew \
    --prepend-path "$BREW_PREFIX/sbin" \
    --prepend-path "$BREW_PREFIX/bin" \
    --env "HOMEBREW_PREFIX=$BREW_PREFIX" \
    --env "HOMEBREW_CELLAR=$BREW_PREFIX/Cellar" \
    --env "HOMEBREW_REPOSITORY=$BREW_PREFIX/Homebrew"

run_as_brew_user() {
    nanolayer_exec \
        --user "$BREW_USER" \
        --prepend-path "$BREW_PREFIX/bin" \
        --prepend-path "$BREW_PREFIX/sbin" \
        --env "HOMEBREW_PREFIX=$BREW_PREFIX" \
        --env "HOMEBREW_CELLAR=$BREW_PREFIX/Cellar" \
        --env "HOMEBREW_REPOSITORY=$BREW_PREFIX/Homebrew" \
        --env "NONINTERACTIVE=1" \
        --env "HOMEBREW_NO_AUTO_UPDATE=1" \
        --env "HOMEBREW_NO_INSTALL_CLEANUP=1" \
        --env "HOMEBREW_NO_ANALYTICS=1" \
        --env "HOMEBREW_NO_ENV_HINTS=1" \
        -- "$@"
}

# Purge downloaded bottles and JSON API indexes as BREW_USER (never root) without overriding ensure_nanolayer's EXIT trap.
purge_brew_caches() {
    run_as_brew_user sh -eu -c '
        if command -v brew >/dev/null 2>&1; then
            _cache_dir="$(brew --cache 2>/dev/null || true)"
            brew cleanup --prune=all -s >/dev/null 2>&1 || true
            if [ -n "$_cache_dir" ] && [ -d "$_cache_dir" ]; then
                rm -rf "$_cache_dir"
            fi
        fi
        rm -rf "${HOME}/.cache/Homebrew"
    ' || true
}

if [ -n "$PACKAGE" ]; then
    set -- brew install
    if [ "$SHALLOW_INSTALL" = "true" ]; then
        set -- "$@" --ignore-dependencies
    fi
    if [ -n "$EXTRA_FLAGS" ]; then
        # shellcheck disable=SC2086 # Validated space-separated brew flags
        set -- "$@" $EXTRA_FLAGS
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
                *@*) ;;
                *)
                    if run_as_brew_user brew info --formula "${_pkg}@${VERSION}" >/dev/null 2>&1; then
                        _pkg="${_pkg}@${VERSION}"
                    else
                        echo "ERROR: Versioned formula '${_pkg}@${VERSION}' was not found in Homebrew. Use 'version=latest', a supported '${_pkg}@<major>' formula, or 'gh-release' for exact binary pins without cloning full tap history." >&2
                        purge_brew_caches
                        exit 1
                    fi
                    ;;
            esac
        fi
        set -- "$@" "$_pkg"
    done

    if ! run_as_brew_user "$@"; then
        purge_brew_caches
        exit 1
    fi
fi

purge_brew_caches
