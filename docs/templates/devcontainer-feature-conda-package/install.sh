#!/bin/sh
# shellcheck shell=sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
# shellcheck source=./library_scripts.sh
. "$SCRIPT_DIR/library_scripts.sh"

require_root

if [ "$(detect_libc)" = "musl" ]; then
    echo "ERROR: Miniforge / Conda on Linux requires glibc and is not supported on musl distributions (such as Alpine)." >&2
    exit 1
fi

PACKAGE="${PACKAGE:-}"
VERSION="${VERSION:-latest}"
CHANNEL="${CHANNEL:-conda-forge}"
ENV_NAME="${ENVNAME:-${ENV_NAME:-base}}"
CONDA_DIR="${CONDADIR:-${CONDA_DIR:-/opt/conda}}"
MINIFORGE_VERSION="${MINIFORGEVERSION:-${MINIFORGE_VERSION:-latest}}"
INSTALL_MISSING_CONDA="${INSTALLMISSINGCONDA:-${INSTALL_MISSING_CONDA:-true}}"

if [ -n "$PACKAGE" ]; then
    case "$PACKAGE" in
        *[[:space:]]*)
            echo "ERROR: 'package' must be comma-separated without whitespace (got '$PACKAGE')." >&2
            exit 1
            ;;
    esac
    validate_csv_tokens "package" "$PACKAGE"
fi

case "$CHANNEL" in
    *[[:space:]]*)
        echo "ERROR: 'channel' must be comma-separated without whitespace (got '$CHANNEL')." >&2
        exit 1
        ;;
esac
validate_csv_tokens "channel" "$CHANNEL"

for _ver_pair in "version:$VERSION" "miniforgeVersion:$MINIFORGE_VERSION"; do
    _label="${_ver_pair%%:*}"
    _val="${_ver_pair#*:}"
    case "$_val" in
        "" | -* | *[[:space:]]*)
            echo "ERROR: '$_label' must not be empty, start with '-', or contain whitespace (got '$_val')." >&2
            exit 1
            ;;
    esac
done

case "$ENV_NAME" in
    "" | -* | *[!A-Za-z0-9._-]*)
        echo "ERROR: 'envName' must contain only letters, digits, '.', '_', or '-' and not start with '-' (got '$ENV_NAME')." >&2
        exit 1
        ;;
esac

case "$CONDA_DIR" in
    /*)
        case "$CONDA_DIR" in
            *[[:space:]\"\'\`]*)
                echo "ERROR: 'condaDir' must not contain whitespace or quotes (got '$CONDA_DIR')." >&2
                exit 1
                ;;
        esac
        ;;
    *)
        echo "ERROR: 'condaDir' must be an absolute path starting with '/' (got '$CONDA_DIR')." >&2
        exit 1
        ;;
esac

nanolayer_location=""
ensure_nanolayer nanolayer_location "v1.0.0"

if [ ! -x "$CONDA_DIR/bin/conda" ]; then
    if [ "$INSTALL_MISSING_CONDA" != "true" ]; then
        echo "ERROR: Conda was not found at '$CONDA_DIR/bin/conda' and 'installMissingConda' is false." >&2
        exit 1
    fi
    nanolayer_install_pkg "ca-certificates,bash,bzip2"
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

if ! CONDA_USER=$(_detect_existing_owner "$CONDA_DIR"); then
    CONDA_USER=$(nanolayer_exec --user auto --no-load-profile -- sh -c 'printf "%s" "$USER"' 2>/dev/null || printf '%s' "root")
fi
CONDA_GROUP=$(nanolayer_exec --user "$CONDA_USER" --no-load-profile -- id -gn)

if [ ! -x "$CONDA_DIR/bin/conda" ]; then
    _arch=$(detect_arch)
    case "$_arch" in
        x86_64 | aarch64) ;;
        *)
            echo "ERROR: Unsupported architecture for Miniforge: '$_arch'." >&2
            exit 1
            ;;
    esac

    if [ "$MINIFORGE_VERSION" = "latest" ]; then
        _mf_url="https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-${_arch}.sh"
    else
        _mf_url="https://github.com/conda-forge/miniforge/releases/download/${MINIFORGE_VERSION}/Miniforge3-${MINIFORGE_VERSION}-Linux-${_arch}.sh"
    fi

    _mf_tmp=$(mktemp -d)
    if ! nanolayer_download "$_mf_url" "$_mf_tmp/miniforge.sh" --mode 755 \
        || ! nanolayer_download "${_mf_url}.sha256" "$_mf_tmp/miniforge.sh.sha256"; then
        rm -rf "$_mf_tmp"
        exit 1
    fi
    _mf_expected_sha=$(awk '{print $1; exit}' "$_mf_tmp/miniforge.sh.sha256")
    if [ -z "$_mf_expected_sha" ] || ! _verify_file_sha256 "$_mf_tmp/miniforge.sh" "$_mf_expected_sha"; then
        rm -rf "$_mf_tmp"
        exit 1
    fi
    mkdir -p "$(dirname "$CONDA_DIR")"
    if ! bash "$_mf_tmp/miniforge.sh" -b -u -p "$CONDA_DIR" </dev/null; then
        rm -rf "$_mf_tmp"
        exit 1
    fi
    rm -rf "$_mf_tmp"
fi

cat <<'EOF' >"$CONDA_DIR/.condarc"
channels:
  - conda-forge
channel_priority: strict
auto_update_conda: false
notify_outdated_conda: false
always_yes: true
EOF

chown -R "${CONDA_USER}:${CONDA_GROUP}" "$CONDA_DIR"
chmod -R a+rX "$CONDA_DIR"

nanolayer_env_export conda \
    --prepend-path "$CONDA_DIR/bin" \
    --env "CONDA_DIR=$CONDA_DIR"
updaterc "[ -r \"${CONDA_DIR}/etc/profile.d/conda.sh\" ] && . \"${CONDA_DIR}/etc/profile.d/conda.sh\""

CONDA_SOLVER="$CONDA_DIR/bin/conda"
if [ -x "$CONDA_DIR/bin/mamba" ]; then
    CONDA_SOLVER="$CONDA_DIR/bin/mamba"
fi

CONDA_TMP_PKGS=$(mktemp -d)
chown -R "${CONDA_USER}:${CONDA_GROUP}" "$CONDA_TMP_PKGS"

# Purge downloaded .conda/.tar.bz2 archives and repodata caches without overriding ensure_nanolayer's EXIT trap.
purge_conda_caches() {
    nanolayer_exec \
        --user "$CONDA_USER" \
        --env "CONDA_PKGS_DIRS=$CONDA_TMP_PKGS" \
        -- "$CONDA_SOLVER" clean -afy >/dev/null 2>&1 || true
    rm -rf "$CONDA_TMP_PKGS" "$CONDA_DIR/pkgs/cache"
    find "$CONDA_DIR/pkgs" -mindepth 1 -maxdepth 1 ! -name 'urls*' -exec rm -rf {} + 2>/dev/null || true
    chmod -R a+rX "$CONDA_DIR" 2>/dev/null || true
}

if [ -z "$PACKAGE" ]; then
    purge_conda_caches
    exit 0
fi

if [ "$ENV_NAME" = "base" ]; then
    set -- "$CONDA_SOLVER" install -y --no-update-deps -n base
elif [ -d "$CONDA_DIR/envs/$ENV_NAME" ]; then
    set -- "$CONDA_SOLVER" install -y --no-update-deps -n "$ENV_NAME"
else
    set -- "$CONDA_SOLVER" create -y -n "$ENV_NAME"
fi

set -- "$@" --override-channels
_chan_rest="$CHANNEL"
while [ -n "$_chan_rest" ]; do
    case "$_chan_rest" in
        *,*)
            _ch="${_chan_rest%%,*}"
            _chan_rest="${_chan_rest#*,}"
            ;;
        *)
            _ch="$_chan_rest"
            _chan_rest=""
            ;;
    esac
    set -- "$@" -c "$_ch"
done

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
            *[<>=!~:]*)
                _spec="$_pkg"
                ;;
            *)
                _spec="${_pkg}=${VERSION}"
                ;;
        esac
    else
        _spec="$_pkg"
    fi
    set -- "$@" "$_spec"
done

if ! nanolayer_exec \
    --user "$CONDA_USER" \
    --prepend-path "$CONDA_DIR/bin" \
    --env "CONDA_DIR=$CONDA_DIR" \
    --env "CONDA_PKGS_DIRS=$CONDA_TMP_PKGS" \
    -- "$@"; then
    purge_conda_caches
    exit 1
fi

if [ "$ENV_NAME" != "base" ] && [ -d "$CONDA_DIR/envs/$ENV_NAME/bin" ]; then
    nanolayer_env_export "conda-${ENV_NAME}" --prepend-path "$CONDA_DIR/envs/$ENV_NAME/bin"
fi

purge_conda_caches
