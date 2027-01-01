---
name: develop-installers-and-resolvers
description: Engineering playbook for adding or modifying distro package installers, LinuxInformationDesk OS detection, gh-release resolvers/archives, OCI Dev Container Feature installation, and CLI subcommands in nanolayer.
---

# Developing Installers, Resolvers & Core Utilities

Use this skill when implementing bug fixes or new capabilities inside `nanolayer/`.

## 1. Package Manager Installer Contract (`nanolayer/installers/`)

Every distro installer (`apt_common.py` + `apt`/`apt_get`/`aptitude`, `apk`, `dnf`, `pacman`, `zypper`, plus cross-distro `pkg/pkg_installer.py` and shared `pkg_common.py`) must uphold five invariants:

1. **Distro Guard & Unknown-Derivative `PATH` Fallback**: Check `LinuxInformationDesk.is_release_or_path_fallback(...)` (`is_debian_like_distro()`, `is_apk_based()`, `is_rhel_or_fedora_like()`, `is_arch_like()`, `is_suse_like()`), which keeps `/etc/os-release` primary, falls back with a warning to probing `PATH` only when `get_release_id(id_like=True)` returns `None`, and fails fast with a clear `AssertionError` on known incompatible distros.
2. **Input Sanitization & `|` Fallback Candidates (`pkg_common.py`)**:
   - Parse package specs with `parse_package_specs()`, stripping whitespace, rejecting empty entries or empty `|` branches, and rejecting any candidate starting with `"-"` (`raise ValueError(f"invalid package name: {part}")`).
   - Resolve multi-candidate specs via `resolve_package_specs()` (`PackageCandidateNotFoundError` when none exist) and track missing `--ephemeral` helpers via `select_missing_ephemeral()` so pre-existing packages are never purged.
   - Format command arguments exclusively with `shlex.join(...)` and `shlex.quote(...)`.
3. **Executable Presence Check**: Where multiple frontends or optional tools exist (`dnf`/`dnf5`/`microdnf`/`tdnf`/`yum`, `pacman`, `zypper`), verify via `shutil.which(...)` and raise `FileNotFoundError` with an actionable message if absent.
4. **Transient Network Retry on Install**: Use `Invoker.invoke_with_transient_retry(...)` for network-touching update/install commands (`apt update`, `apk add`, `dnf install`, `pacman -Sy`, `zypper install`), and plain `Invoker.invoke(...)` for local filesystem backup/cleanup commands.
5. **Cleanup & Error Preservation in `finally`**:
   - Snapshot pre-existing index/sync directories (`cp -p -R`) into a `tempfile.TemporaryDirectory()` before mutating state; only attempt restore if the backup succeeded, or `rm -rf -- <dir>` if the directory did not exist beforehand and was newly created.
   - Capture `install_error: BaseException | None = None` around the install block. In `finally`, run all cleanup steps independently; if `install_error is not None`, attach any cleanup exception via `install_error.add_note(...)` instead of masking `install_error`. If installation succeeded (`install_error is None`) and cleanup failed, raise the cleanup exception (or `ExceptionGroup` when multiple cleanup commands fail).

### Adding a New Distro or Variant
1. Add or map the distro token in `LinuxInformationDesk.LinuxReleaseID` and `LinuxInformationDesk.get_release_id()` (`nanolayer/utils/linux_information_desk.py`). Note that `_get_release_id_str(id_like=True)` falls back to `ID` when `ID_LIKE` is missing or empty.
2. Update the installer's `SUPPORTED_RELEASE_IDS` frozenset (and `_python_bootstrap_lines()` in `tests/helpers.py` + `_get_pkg_install_cmd()` in `tests/test_binary_smoke.py` if adding a new package manager family).
3. Wire any new CLI subcommand or flag in `nanolayer/cli/install.py`.
4. Add offline unit tests (`tests/utils/test_os_parity.py`, `tests/installers/<mgr>/test_<mgr>_unit.py`, `tests/cli/test_cli_install.py`) and Docker integration cases (`@pytest.mark.integration`).

---

## 2. `gh-release` Pipeline (`nanolayer/installers/gh_release/`)

Keep the three stages strictly decoupled so all heuristics remain offline-testable:

| Component | File | Key Invariants |
|---|---|---|
| **`ReleaseResolver`** | `resolvers/release_resolver.py` | Prefers `git ls-remote --tags` (`GIT_TERMINAL_PROMPT=0`) when `git` exists; falls back to GitHub Releases API (`github_urlopen`) on `_GitRemoteError` or when `git` is absent. Scopes to `release_tag_regex` *before* filtering prereleases. `GHReleaseInstaller` catches `AssetResolver.NoReleaseError` (e.g., when a Git tag points to a draft/prerelease) and retries `ReleaseResolver.resolve(..., use_github_api=True)`. |
| **`AssetResolver`** | `resolvers/asset_resolver.py` | Tokenizes filenames via `_normalize_tokens` (`COMPOUND_PLATFORM_ARCH_REGEX` splits `linuxamd64` -> `linux-amd64`) and `_has_token`. `_target_abi()` checks `ID=alpine`, target filesystem musl loaders (`/etc/alpine-release`, `/lib/ld-musl-*.so*`, `/usr/lib/ld-musl-*.so*`), and `platform.libc_ver()`. Bare `arm` is never `ARM64`; bare `x86` is `x86_64` only when no explicit 64-bit x86 Linux/neutral sibling asset exists. Mandatory compatibility checks run first; preferences (`prefer(...)`, `STATIC_TOKEN`, `OPTIONAL_BUILD_FLAVORS`) only narrow surviving candidates and never revive rejected assets. Multi-binary requests match all binary names simultaneously (longest-first regex, order-independent). Format ties resolve via `FORMAT_PREFERENCE_ORDER`; variant ties (`VARIANT_SUFFIX`) raise `AssetResolverError` instructing the user to pass `--asset-regex`. `GHReleaseInstaller.resolve()` exposes rootless `--dry-run [--json]` resolution without downloading payloads or touching `--bin-location`. |
| **`BinaryResolver` & `Archive`** | `resolvers/binary_resolver.py`, `utils/archive.py`, `utils/compressed_file.py` | Tar extraction must always pass `filter="tar"`; zip extraction must call `_validate_zip_member_path` before extracting (zip-slip guard). `GHReleaseInstaller` streams downloads to disk (`_stream_asset_to_path`), verifies `sha256:` digests via `hmac.compare_digest` before extraction, and unlinks `temp_asset_path` right after extraction to minimize peak layer disk usage. |

---

## 3. `devcontainer-feature` & `OCIRegistry`

- **OCI Layer Selection**: Modern features may include `in-toto` / attestation layers or multi-arch OCI Image Indexes. `OCIRegistry.get_manifest()` resolves multi-arch indexes via `_select_manifest_from_index()`, and both `OCIFeature._select_feature_layer_index()` and `OCIRegistry.download_layer()` skip `AUX_LAYER_MEDIATYPE_REGEX` layers.
- **Digest Integrity**: `OCIRegistry.get_manifest()` (for `@sha256:` refs) and `_stream_blob_to_file()` verify SHA-256 digests and unlink partial files on any failure.
- **Execution Environment**: `OCIFeatureInstaller` auto-bootstraps `bash` via `PkgInstaller.install(["bash"])` when absent on Linux (raising `FileNotFoundError` if bootstrap fails), escapes `\` `"` `$` `` ` `` in inline option/env assignments, passes `GITHUB_TOKEN`/`GH_TOKEN` via `Invoker.invoke(..., envs=secret_envs)` (not in the printed command string), and writes idempotent `export` lines to `/etc/profile.d/nanolayer-<feature.id>.sh` while hooking `/etc/bash.bashrc` and `/etc/zsh/zshrc` via `ShellProfileManager`.
- **Smart Privileges & Top-Level Helpers (`nanolayer/cli/helpers.py`, `nanolayer/utils/user.py`, `nanolayer/utils/shell_rc.py`)**: Distro package managers enforce `Invoker.check_root_privileges()`, `GHReleaseInstaller` validates directory writeability via `LinuxInformationDesk.is_writable_target_dir()` (enabling rootless installs to user-writable `--bin-location`), `nanolayer exec` drops UID/GID/supplementary groups and resets `HOME`/`USER`/`LOGNAME` via `Invoker.invoke_argv()`, `nanolayer download` streams verified HTTP downloads atomically, and `nanolayer env-export` persists shell exports across login and non-login interactive shells.

---

## 4. Typing & Platform Compatibility Rules

- `pyproject.toml` sets `[tool.mypy] python_version = "3.12"` and `platform = "linux"`, while contributors and CI packaging/unit runs may execute on Windows or Linux across Python 3.12–3.14.
- Guard Unix-only stdlib modules (such as `pwd` in `oci_feature_installer.py`) when imported at module top level so offline tests can import modules on Windows.
- In unit tests that create symlinks (`os.symlink`), probe symlink support first and `pytest.skip(...)` on `OSError` so unprivileged Windows shells do not fail spuriously.
