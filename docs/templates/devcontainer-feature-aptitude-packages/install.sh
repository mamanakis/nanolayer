#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

PACKAGES="${PACKAGES:-}"
EPHEMERAL="${EPHEMERAL:-}"
PPAS="${PPAS:-}"
FORCE_PPAS="${FORCEPPASONNONUBUNTU:-${FORCE_PPAS_ON_NON_UBUNTU:-false}}"
CLEAN_PPAS="${CLEANPPAS:-${CLEAN_PPAS:-true}}"
CLEAN_CACHE="${CLEANCACHE:-${CLEAN_CACHE:-true}}"
PRESERVE_APT_LIST="${PRESERVEAPTLIST:-${PRESERVE_APT_LIST:-true}}"
KEEP_APTITUDE="${KEEPAPTITUDE:-${KEEP_APTITUDE:-false}}"

if [ -z "$PACKAGES" ]; then
    echo "No packages specified; skipping aptitude installation."
    exit 0
fi

validate_csv_tokens "packages" "$PACKAGES" true

if [ -n "$EPHEMERAL" ]; then
    validate_csv_tokens "ephemeral" "$EPHEMERAL" true
fi
if [ -n "$PPAS" ]; then
    validate_csv_tokens "ppas" "$PPAS"
fi

# Enforce strict non-interactive execution across debconf, ucf, apt-listchanges, dpkg, and aptitude.
DEBIAN_FRONTEND=noninteractive
DEBCONF_NONINTERACTIVE_SEEN=true
APT_LISTCHANGES_FRONTEND=none
UCF_FORCE_CONFFOLD=1
export DEBIAN_FRONTEND DEBCONF_NONINTERACTIVE_SEEN APT_LISTCHANGES_FRONTEND UCF_FORCE_CONFFOLD

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

APT_CONF_FILE="/etc/apt/apt.conf.d/99nanolayer-aptitude-noninteractive"
_CREATED_APT_CONF="0"

if [ -d /etc/apt/apt.conf.d ] && [ -w /etc/apt/apt.conf.d ] && [ ! -e "$APT_CONF_FILE" ]; then
    cat <<'EOF' >"$APT_CONF_FILE"
APT::Get::Assume-Yes "true";
Aptitude::CmdLine::Assume-Yes "true";
Aptitude::CmdLine::Fix-Broken "true";
Aptitude::ProblemResolver::SolutionCost "safety, removals";
Dpkg::Use-Pty "0";
Dpkg::Options {
   "--force-confdef";
   "--force-confold";
};
EOF
    _CREATED_APT_CONF="1"
fi

# Remove temporary APT config without overriding ensure_nanolayer's EXIT cleanup trap.
cleanup_aptitude_noninteractive() {
    if [ "$_CREATED_APT_CONF" = "1" ]; then
        rm -f "$APT_CONF_FILE"
    fi
}

if ! command -v aptitude >/dev/null 2>&1 && [ "$KEEP_APTITUDE" = "true" ]; then
    PACKAGES="${PACKAGES},aptitude"
fi

set -- install aptitude "$PACKAGES"

if [ -n "$PPAS" ]; then
    set -- "$@" --ppas "$PPAS"
fi
if [ -n "$EPHEMERAL" ]; then
    set -- "$@" --ephemeral "$EPHEMERAL"
fi
if [ "$FORCE_PPAS" = "true" ]; then
    set -- "$@" --force-ppas-on-non-ubuntu
fi
if [ "$CLEAN_PPAS" = "false" ]; then
    set -- "$@" --no-clean-ppas
fi
if [ "$CLEAN_CACHE" = "false" ]; then
    set -- "$@" --no-clean-cache
fi
if [ "$PRESERVE_APT_LIST" = "false" ]; then
    set -- "$@" --no-preserve-apt-list
fi

if ! "$nanolayer_location" "$@" </dev/null; then
    cleanup_aptitude_noninteractive
    exit 1
fi

cleanup_aptitude_noninteractive
