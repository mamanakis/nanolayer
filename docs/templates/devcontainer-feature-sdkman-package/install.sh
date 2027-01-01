#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

CANDIDATE="${CANDIDATE:-${PACKAGE:-}}"
VERSION="${VERSION:-latest}"
JDK_VERSION="${JDKVERSION:-${JDK_VERSION:-none}}"
if [ -z "$JDK_VERSION" ]; then
    JDK_VERSION="none"
fi
SDKMAN_DIR="${SDKMANDIR:-${SDKMAN_DIR:-/usr/local/sdkman}}"
INSTALL_MISSING_SDKMAN="${INSTALLMISSINGSDKMAN:-${INSTALL_MISSING_SDKMAN:-true}}"

if [ -n "$CANDIDATE" ]; then
    case "$CANDIDATE" in
        -* | *[!A-Za-z0-9._-]*)
            echo "ERROR: 'candidate' contains invalid characters (got '$CANDIDATE')." >&2
            exit 1
            ;;
    esac
fi

for _ver_pair in "version:$VERSION" "jdkVersion:$JDK_VERSION"; do
    _label="${_ver_pair%%:*}"
    _val="${_ver_pair#*:}"
    case "$_val" in
        "" | -* | *[!A-Za-z0-9._+-]*)
            echo "ERROR: '$_label' contains invalid characters (got '$_val')." >&2
            exit 1
            ;;
    esac
done

case "$SDKMAN_DIR" in
    /*)
        case "$SDKMAN_DIR" in
            *[[:space:]\"\'\`]*)
                echo "ERROR: 'sdkmanDir' must not contain whitespace or quotes (got '$SDKMAN_DIR')." >&2
                exit 1
                ;;
        esac
        ;;
    *)
        echo "ERROR: 'sdkmanDir' must be an absolute path starting with '/' (got '$SDKMAN_DIR')." >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if [ ! -s "$SDKMAN_DIR/bin/sdkman-init.sh" ]; then
    if [ "$INSTALL_MISSING_SDKMAN" != "true" ]; then
        echo "ERROR: SDKMAN! was not found at '$SDKMAN_DIR' and 'installMissingSdkman' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,bash,curl,zip,unzip,tar,gzip,findutils"
elif [ -n "$CANDIDATE" ] || [ "$JDK_VERSION" != "none" ]; then
    if ! command -v bash >/dev/null 2>&1 \
        || ! command -v curl >/dev/null 2>&1 \
        || ! command -v zip >/dev/null 2>&1 \
        || ! command -v unzip >/dev/null 2>&1; then
        nanolayer_install_pkg "ca-certificates,bash,curl,zip,unzip,tar,gzip,findutils"
    elif [ ! -f /etc/ssl/certs/ca-certificates.crt ] \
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

if ! SDKMAN_USER=$(_detect_existing_owner "$SDKMAN_DIR"); then
    SDKMAN_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
SDKMAN_GROUP=$(nanolayer_exec --user "$SDKMAN_USER" --no-load-profile -- id -gn)

if [ ! -s "$SDKMAN_DIR/bin/sdkman-init.sh" ]; then
    mkdir -p "$(dirname "$SDKMAN_DIR")"
    # get.sdkman.io skips installation if SDKMAN_DIR already exists as a directory.
    if [ -d "$SDKMAN_DIR" ]; then
        rm -rf "$SDKMAN_DIR"
    fi
    _sdk_bootstrap_tmp=$(mktemp -d)
    if ! nanolayer_download "https://get.sdkman.io?rcupdate=false" "$_sdk_bootstrap_tmp/install-sdkman.sh" --mode 755; then
        rm -rf "$_sdk_bootstrap_tmp"
        exit 1
    fi
    if ! SDKMAN_DIR="$SDKMAN_DIR" bash "$_sdk_bootstrap_tmp/install-sdkman.sh" </dev/null; then
        rm -rf "$_sdk_bootstrap_tmp"
        exit 1
    fi
    rm -rf "$_sdk_bootstrap_tmp"
fi

mkdir -p "$SDKMAN_DIR/etc" "$SDKMAN_DIR/candidates" "$SDKMAN_DIR/tmp" "$SDKMAN_DIR/archives"
SDKMAN_CONFIG="$SDKMAN_DIR/etc/config"
touch "$SDKMAN_CONFIG"

_set_sdkman_cfg() {
    _cfg_key=$1
    _cfg_val=$2
    if grep -Eq "^${_cfg_key}=" "$SDKMAN_CONFIG" 2>/dev/null; then
        sed -i "s/^${_cfg_key}=.*/${_cfg_key}=${_cfg_val}/" "$SDKMAN_CONFIG"
    else
        printf '%s=%s\n' "$_cfg_key" "$_cfg_val" >>"$SDKMAN_CONFIG"
    fi
}

_set_sdkman_cfg "sdkman_auto_answer" "true"
_set_sdkman_cfg "sdkman_selfupdate_feature" "false"
_set_sdkman_cfg "sdkman_colour_enable" "false"

chown -R "${SDKMAN_USER}:${SDKMAN_GROUP}" "$SDKMAN_DIR"
chmod -R a+rX "$SDKMAN_DIR"

nanolayer_env_export sdkman --env "SDKMAN_DIR=$SDKMAN_DIR"
# Expose the interactive 'sdk' shell function in bash/zsh login and interactive sessions.
updaterc "export SDKMAN_DIR=\"${SDKMAN_DIR}\"; [ -s \"\$SDKMAN_DIR/bin/sdkman-init.sh\" ] && . \"\$SDKMAN_DIR/bin/sdkman-init.sh\""

# Clean downloaded candidate archives and staging files without overriding ensure_nanolayer's EXIT trap.
purge_sdkman_caches() {
    rm -rf "$SDKMAN_DIR/tmp" "$SDKMAN_DIR/archives"
    mkdir -p "$SDKMAN_DIR/tmp" "$SDKMAN_DIR/archives"
    chown "${SDKMAN_USER}:${SDKMAN_GROUP}" "$SDKMAN_DIR/tmp" "$SDKMAN_DIR/archives"
    chmod -R a+rX "$SDKMAN_DIR" 2>/dev/null || true
}

if [ -z "$CANDIDATE" ] && [ "$JDK_VERSION" = "none" ]; then
    purge_sdkman_caches
    exit 0
fi

# Note: sdkman-init.sh references unset shell variables internally, so source it without 'bash -u'.
_install_sdkman_candidate() {
    _isc_cand=$1
    _isc_ver=$2
    nanolayer_exec \
        --user "$SDKMAN_USER" \
        --env "SDKMAN_DIR=$SDKMAN_DIR" \
        -- bash -c '
            set -e
            _cand="$1"
            _ver="$2"
            # shellcheck disable=SC1091
            . "$SDKMAN_DIR/bin/sdkman-init.sh"
            if [ "$_ver" = "latest" ]; then
                sdk install "$_cand" </dev/null
                exit 0
            fi
            _resolved="$_ver"
            if [ "$_cand" = "java" ]; then
                _list_out=$(sdk list java </dev/null || true)
                _exact=""
                _primary=""
                _fallback=""
                while IFS="|" read -r _ _ _ _ _ _id _; do
                    _id="${_id#"${_id%%[![:space:]]*}"}"
                    _id="${_id%"${_id##*[![:space:]]}"}"
                    if [ -z "$_id" ] || [ "$_id" = "Identifier" ]; then
                        continue
                    fi
                    if [ "$_id" = "$_ver" ]; then
                        _exact="$_id"
                        break
                    fi
                    case "$_ver" in
                        *-*)
                            _pfx="${_ver%%-*}"
                            _vendor="${_ver#*-}"
                            case "$_id" in
                                "${_pfx}-${_vendor}" | "${_pfx}."*"-${_vendor}")
                                    if [ -z "$_primary" ]; then _primary="$_id"; fi
                                    ;;
                            esac
                            ;;
                        *)
                            case "$_id" in
                                "${_ver}-tem" | "${_ver}."*"-tem")
                                    if [ -z "$_primary" ]; then _primary="$_id"; fi
                                    ;;
                                "${_ver}-"* | "${_ver}."*"-"*)
                                    if [ -z "$_fallback" ]; then _fallback="$_id"; fi
                                    ;;
                            esac
                            ;;
                    esac
                done <<EOF
$_list_out
EOF
                if [ -n "$_exact" ]; then
                    _resolved="$_exact"
                elif [ -n "$_primary" ]; then
                    _resolved="$_primary"
                elif [ -n "$_fallback" ]; then
                    _resolved="$_fallback"
                fi
            fi
            sdk install "$_cand" "$_resolved" </dev/null
            sdk default "$_cand" "$_resolved" </dev/null || true
        ' bash "$_isc_cand" "$_isc_ver"
}

_export_sdkman_candidate_env() {
    _esc_cand=$1
    _esc_current="$SDKMAN_DIR/candidates/$_esc_cand/current"
    if [ ! -d "$_esc_current" ]; then
        return 0
    fi
    set -- "sdkman-${_esc_cand}"
    if [ -d "$_esc_current/bin" ]; then
        set -- "$@" --prepend-path "$_esc_current/bin"
    fi
    case "$_esc_cand" in
        java)
            set -- "$@" --env "JAVA_HOME=$_esc_current"
            ;;
        maven)
            set -- "$@" --env "MAVEN_HOME=$_esc_current"
            ;;
        gradle)
            set -- "$@" --env "GRADLE_HOME=$_esc_current"
            ;;
        kotlin)
            set -- "$@" --env "KOTLIN_HOME=$_esc_current"
            ;;
        ant)
            set -- "$@" --env "ANT_HOME=$_esc_current"
            ;;
        sbt)
            set -- "$@" --env "SBT_HOME=$_esc_current"
            ;;
        groovy)
            set -- "$@" --env "GROOVY_HOME=$_esc_current"
            ;;
        grails)
            set -- "$@" --env "GRAILS_HOME=$_esc_current"
            ;;
    esac
    nanolayer_env_export "$@"
}

if [ "$CANDIDATE" != "java" ] && [ "$JDK_VERSION" != "none" ]; then
    if [ "$JDK_VERSION" != "latest" ] \
        || { ! command -v java >/dev/null 2>&1 && [ ! -x "$SDKMAN_DIR/candidates/java/current/bin/java" ]; }; then
        if ! _install_sdkman_candidate "java" "$JDK_VERSION"; then
            purge_sdkman_caches
            exit 1
        fi
    fi
    _export_sdkman_candidate_env "java"
fi

if [ -n "$CANDIDATE" ]; then
    if ! _install_sdkman_candidate "$CANDIDATE" "$VERSION"; then
        purge_sdkman_caches
        exit 1
    fi
    _export_sdkman_candidate_env "$CANDIDATE"
fi

purge_sdkman_caches
