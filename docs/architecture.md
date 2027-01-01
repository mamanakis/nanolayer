# Nanolayer Architecture

This document describes the architecture of the `nanolayer` repository, how the CLI and its installers work internally, how the 4-tier test harness validates behavior across Linux distributions and architectures, how CI/CD workflows are structured, and the design rationale behind these choices.

---

## 1. High-Level Overview & Design Goals

`nanolayer` is a Linux-focused CLI tool designed to keep OCI/Docker container image layers small. Because container image layers are immutable, deleting package caches or temporary helper packages in a subsequent `RUN` instruction does not reclaim space. `nanolayer` solves this by wrapping package installation, cache preservation/restoration, and temporary dependency cleanup inside a single command execution.

### Core Architectural Principles

| Principle | Implementation | Why It Matters |
|---|---|---|
| **Single-layer hygiene** | Snapshot/restore package caches and purge temporary helpers (e.g., PPA tools) within one `RUN` step, including on failure. | Prevents bloated image layers without requiring brittle hand-written shell cleanup in every Dockerfile. |
| **Zero-runtime-dependency distribution** | Standalone PyInstaller `--onefile` Linux binaries for `x86_64` and `aarch64` across `glibc` (`gnu`) and `musl`. | Target base images (e.g., `alpine`, `debian:bookworm-slim`) often lack Python 3.12+ or any Python runtime at all. |
| **Offline-testable core logic** | Pure-Python resolvers (`ReleaseResolver`, `AssetResolver`, `BinaryResolver`) and `os-release`/HTTP abstractions decoupled from container execution. | Enables a fast unit-test feedback loop across Python 3.12–3.14 without Docker or network access. |
| **Single source of truth for dependencies & targets** | `pyproject.toml` defines runtime deps, `[binary]` (PyInstaller), and mirrored `[dev]` extras; `ci-targets.json` + `scripts/check_eol.py` syncs Python and container versions. | Centralizes grouped Dependabot and automated EOL bumps while keeping dev tools out of shipped binaries. |
| **Supply-chain & release guardrails** | SHA-pinned GitHub Actions (`pinact.yaml`), Trivy `CRITICAL` runtime-venv scan, static readiness tests (`test_release_readiness.py`), clean-tag version checks, `SHA256SUMS`, and bare-container smoke tests. | Prevents vulnerable, unverified, or dirty-versioned binaries from reaching GitHub Releases without noisy OS-image false positives. |
| **Progressive AI agent context** | Root `AGENTS.md` router + modular `.agents/skills/*/SKILL.md` playbooks for external CLI consumers and internal maintainers. | Gives coding agents exact CLI, installer, release, and CI invariants without scanning all repository files. |

---

## 2. Repository Hierarchy

```mermaid
flowchart TB
    Repo["nanolayer repository"]

    Repo --> Pkg["nanolayer/ (Core Python Package)"]
    Repo --> Scripts["scripts/ (Build & Lifecycle Automation)"]
    Repo --> Tests["tests/ (4-Tier Pytest Suite)"]
    Repo --> GH[".github/ (CI/CD & Governance)"]
    Repo --> Agents["AGENTS.md & .agents/skills/ (Agent Playbooks)"]
    Repo --> Meta["pyproject.toml / ci-targets.json / docs/ / README.md"]

    Pkg --> Entry["__main__.py (Typer CLI entry point)"]
    Pkg --> CLI["cli/install.py (10 install subcommands)"]
    Pkg --> Inst["installers/"]
    Pkg --> Utils["utils/"]

    Inst --> PkgGrp["pkg/ + pkg_common.py (Cross-distro auto-dispatch & fallbacks)"]
    Inst --> AptGrp["apt_common.py + apt/ + apt_get/ + aptitude/"]
    Inst --> Apk["apk/ (Alpine / Wolfi)"]
    Inst --> Dnf["dnf/ (RHEL / Fedora / RPM)"]
    Inst --> Pacman["pacman/ (Arch / Manjaro)"]
    Inst --> Zypper["zypper/ (SUSE / openSUSE)"]
    Inst --> GhRel["gh_release/ (resolvers/ + utils/)"]
    Inst --> Feat["devcontainer_feature/ (oci_feature + installer)"]

    Utils --> U1["invoker.py (subprocess wrapper)"]
    Utils --> U2["linux_information_desk.py (/etc/os-release, /proc)"]
    Utils --> U3["http.py & github.py (retries + 401 fallback)"]
    Utils --> U4["oci_registry.py (OCI Bearer auth + SHA-256)"]
    Utils --> U5["version.py & settings.py (NANOLAYER_* config)"]

    Scripts --> BuildSh["build_binary.sh (Containerized PyInstaller)"]
    Scripts --> CheckEol["check_eol.py (endoflife.date target sync)"]
    Scripts --> RelocPy["relocate_repo.py (Fork Relocation & Lineage)"]
    Scripts --> SyncTpl["sync_templates.py (Template & LF Sync)"]

    Tests --> Unit["Offline Unit & Lifecycle Tests"]
    Tests --> Harness["helpers.py (Devcontainer CLI Harness)"]
    Tests --> PackTest["test_packaging.py (Offline wheel & CLI test)"]
    Tests --> SmokeTest["test_binary_smoke.py (Bare-container binary test)"]
    Tests --> ReadyTest["test_release_readiness.py (Static release guards)"]

    GH --> WFTests["workflows/run-tests.yaml"]
    GH --> WFRel["workflows/release-binaries.yaml"]
    GH --> WFLife["workflows/lifecycle-watch.yaml"]
    GH --> WFPin["workflows/pinact.yaml"]
    GH --> Dep["dependabot.yml"]
```

---

## 3. Core `nanolayer` Package Architecture

### 3.1 CLI Layer (`nanolayer/__main__.py` & `nanolayer/cli/install.py`)

- **`__main__.py`** defines the root `typer.Typer` application (`pretty_exceptions_show_locals=False, pretty_exceptions_short=False`), mounts `install_app` under `nanolayer install`, and registers top-level helpers (`download`, `exec`, `env-export`) from `nanolayer/cli/helpers.py`.
- When running inside a frozen PyInstaller binary (`sys.frozen` or missing `__file__`), it sets `_TYPER_STANDARD_TRACEBACK=1` so tracebacks render cleanly without inspecting missing source files.
- Eager options `--version` and `--release-version` delegate to `nanolayer/utils/version.py` (`importlib.metadata.version` and GitHub tag/release lookup against `mamanakis/nanolayer`).
- **`cli/install.py`** maps each subcommand (`pkg`, `apt-get`, `apt`, `aptitude`, `apk`, `dnf`, `pacman`, `zypper`, `gh-release`, `devcontainer-feature`) directly to its installer class:
  - Package and binary arguments are comma-separated strings split with `.split(",")` (with `pkg_common.py` supporting `pkgA|pkgB` fallback candidates and `--ephemeral` temporary build helpers across all distro installers).
  - `gh-release` supports rootless `--dry-run` (and `--json`) via `GHReleaseInstaller.resolve()` to probe tag and asset selection without downloading or touching `/usr/local/bin`.
  - `devcontainer-feature` validates repeatable `--option` and `--env` flags via `_validate_args` (`key=value` required) and strips surrounding matching double quotes via `_key_val_arg_to_dict`.

### 3.2 Installer Modules (`nanolayer/installers/`)

| Installer | Target Environment | Key Mechanism | Why Structured This Way |
|---|---|---|---|
| **`pkg`** | Cross-distro Linux | Auto-dispatches via `LinuxInformationDesk` (`/etc/os-release` with logged `PATH` fallback) to `apt-get`, `apk`, `dnf`, `pacman`, or `zypper`, forwarding `|` candidate specs and `--ephemeral` helpers. | Lets Dockerfiles and Dev Container Features install OS prerequisites in a single distro-agnostic command. |
| **`apt`, `apt_get`, `aptitude`** | Debian / Ubuntu / Raspbian | Shares `apt_install_session()` / `AptInstallSession` (`apt_common.py`) to validate package/PPA tokens, resolve `|` fallbacks, snapshot `/var/lib/apt/lists`, track temporary PPA and `--ephemeral` packages, and roll back or remove newly created list directories in `finally`. | All three Debian frontends share identical cache and PPA lifecycle hazards; centralizing session state avoids drift and guarantees rollback on error. |
| **`apk`** | Alpine / Wolfi / Chainguard | Validates distro via `ApkInstaller.is_apk_based()`, resolves `|` fallbacks, runs `apk add --no-cache`, purges `--ephemeral` helpers, and preserves/restores `/var/cache/apk` (or removes it if newly created). | Supports both musl (`alpine`) and glibc (`wolfi`/`chainguard`) APK distros without leaving residual cache directories. |
| **`dnf`** | RHEL / Fedora / Alma / Rocky / Oracle / CentOS / Amazon Linux / Azure Linux / Mariner / Photon / Universal Blue | Validates distro via `DnfInstaller.is_rhel_or_fedora_like()`, resolves `dnf`, `dnf5`, `microdnf`, `tdnf`, or `yum`, disables weak dependencies (`--setopt=install_weak_deps=0`) and passes `--setopt=retries=<N>` on `dnf`/`dnf5`/`microdnf`, purges `--ephemeral` helpers, and executes `<pkg_manager> clean all` in `finally`. | Handles modern `dnf5` and minimal RPM container variants (`microdnf`, `tdnf`) uniformly and ensures failed installs never leave behind metadata caches. |
| **`pacman`** | Arch Linux / Manjaro | Validates distro via `PacmanInstaller.is_arch_like()`, snapshots/restores `/var/lib/pacman/sync`, runs `pacman -Sy --noconfirm --needed`, purges `--ephemeral` helpers, and cleans `/var/cache/pacman/pkg/*` in `finally`. | Keeps rolling-release Arch layers minimal while preserving any pre-existing sync database state. |
| **`zypper`** | openSUSE / SLES / SUSE BCI | Validates distro via `ZypperInstaller.is_suse_like()`, runs `zypper --non-interactive install --no-recommends`, purges `--ephemeral` helpers, and executes `zypper --non-interactive clean --all` in `finally`. | Provides non-interactive, minimal-layer parity for SUSE family images. |
| **`gh_release`** | Any Linux (`glibc` or `musl`) | Three-stage pipeline: `ReleaseResolver` -> `AssetResolver` (with `/etc/alpine-release` + `/lib/ld-musl-*.so*` target loader checks) -> `BinaryResolver` + `Archive` / `CompressedFile` utilities, plus rootless `resolve()` (`--dry-run [--json]`). | Separating tag resolution, filename filtering, and archive extraction makes complex heuristics independently testable offline and rootlessly inspectable. |
| **`devcontainer_feature`** | Any Linux container | `OCIFeature` downloads/extracts the OCI layer via `OCIRegistry`; `OCIFeatureInstaller` merges option defaults, resolves `_REMOTE_USER`, propagates `NANOLAYER_*` settings, verifies `bash` availability, runs `install.sh`, and writes `/etc/profile.d/nanolayer-<id>.sh`. | Allows Dev Container Features to be consumed standalone inside plain Dockerfiles without requiring the Node-based `@devcontainers/cli` at image build time. |

### 3.3 Key Installer Internals

#### APT Session & Rollback (`nanolayer/installers/apt_common.py`)

- **Snapshot & ephemeral retry config**: When `preserve_apt_list=True` (default), `apt_install_session()` backs up `/var/lib/apt/lists` (`cp -p -R`) into a `TemporaryDirectory` before yielding `AptInstallSession` and writes an ephemeral `/etc/apt/apt.conf.d/99nanolayer-retries` (`Acquire::Retries`) removed in `finally`. Restore is never attempted unless the backup succeeded, and is skipped when `--no-preserve-apt-list` is passed.
- **Idempotent temporary packages**: `ensure_temporary_package()` checks `dpkg -s` first so pre-installed packages are never purged during cleanup.
- **Safe PPA lifecycle**: `add_ppas()` warns and skips on non-Ubuntu distros unless `--force-ppas-on-non-ubuntu` is set; installs `software-properties-common` (plus `python3-launchpadlib` on Debian) as temporary packages; adds each PPA with `add-apt-repository -y --no-update`; and runs a single `apt-get update -y` afterward so a failed index refresh cannot lose tracked additions.
- **Reverse-order cleanup & error preservation**: `cleanup()` runs in `finally` to remove added PPAs in reverse order (unless `--no-clean-ppas`), execute `clean_command` (unless `--no-clean-cache`), always purge temporary helper packages (`apt-get -y purge ... --auto-remove`), and restore `/var/lib/apt/lists` or delete it if newly created when initially absent (unless `--no-preserve-apt-list`). Input helpers `clean_apt_packages()` and `add_ppas()` also reject empty or leading-`-` arguments before invoking shell commands. If installation succeeded and cleanup failed, it raises `ExceptionGroup("APT cleanup failed", failures)`; if installation failed and cleanup also failed, each cleanup error is attached via `install_error.add_note(...)` so the root cause is never masked.

#### `gh-release` Resolution Pipeline (`nanolayer/installers/gh_release/`)

1. **`ReleaseResolver` (`resolvers/release_resolver.py`)**: Resolves `latest` or explicit versions within the requested tag family (`--release-tag-regex`), using `git ls-remote --tags` when `git` is present and automatically falling back to the GitHub Releases HTTP API via `github_urlopen` in bare containers without `git`. Excludes drafts and prereleases by default (unless `--prerelease` is passed or no stable release exists in that family).
2. **`AssetResolver` (`resolvers/asset_resolver.py`)**: Filters release asset filenames using `LinuxInformationDesk` architecture/platform detection (`ARCH_REGEX_MAP`, bitness, OS/ABI rules). Rejects explicit GNU/glibc assets on musl targets (detected via `ID=alpine`, `/etc/alpine-release`, or `/lib/ld-musl-*.so*`), ranks glibc/neutral assets ahead of musl on glibc hosts, excludes sidecar/package/attestation files, preserves GitHub `sha256:` asset digests for download verification, and breaks format-only ties in order: `.tar.gz`/`.tgz` > `.zip` > `.tar.xz`/`.txz` > `.tar.bz2`/`.tbz2` > `.tar.zst`/`.tzst`.
3. **`BinaryResolver` (`resolvers/binary_resolver.py`) & `utils/`**: Uses `Archive` (`TarArchive`, `ZipArchive`, plus `.tar.zst`/`.tzst` support with zip-slip/tar path-traversal protection) and magic-byte `CompressedFile` (`ZIPFile`, `BZ2File`, `GZFile`, `XZFile`, `ZSTFile`) to inspect archive members or decompress standalone binaries, exclude non-binary paths (`etc`, `completions`, `man`, `docs`, `share`), match target-suffixed executables when exact names are absent, and install executables into `--bin-location` (and multi-file libraries into `--lib-location`).

#### Dev Container Feature Execution (`nanolayer/installers/devcontainer_feature/oci_feature_installer.py`)

- **Privilege & staging**: Checks `LinuxInformationDesk.has_root_privileges()` (raising `NoPremissions` if non-root), downloads and extracts the OCI feature into a `TemporaryDirectory`, and loads `devcontainer-feature.json` via `OCIFeature.load_metadata()`.
- **Remote user resolution**: Resolves `_REMOTE_USER` and `_REMOTE_USER_HOME` in priority order: explicit `--remote-user` -> `vscode` -> `node` -> `codespace` -> UID `1000` -> UID `0` -> current UID.
- **Settings & secret propagation**: Reads `NanolayerSettings` to forward `NANOLAYER_VERBOSE`, `NANOLAYER_FORCE_CLI_INSTALLATION`, `NANOLAYER_PROPAGATE_CLI_LOCATION`, and `NANOLAYER_CLI_LOCATION` (defaulting to `sys.executable` when running as a frozen PyInstaller binary so nested features reuse it). Passes `GITHUB_TOKEN`/`GH_TOKEN` via `Invoker.invoke(..., envs=secret_envs)` so tokens are not printed in the command line.
- **Shell execution & profile persistence**: Auto-bootstraps `bash` via `PkgInstaller` when absent in `PATH` on Linux (raising an actionable `FileNotFoundError` if automatic installation fails), marks staged files executable via POSIX/BusyBox-compatible `chmod -R +x .`, and runs `./install.sh` via `bash -i +H` (interactive so rc environment variables load, `+H` to disable history expansion, `-x` when verbose). Persists `feature.containerEnv` exports idempotently to `/etc/profile.d/nanolayer-<feature.id>.sh` (hooking `/etc/bash.bashrc` and `/etc/zsh/zshrc` via `ShellProfileManager`) and optionally executes `feature.entrypoint` when `--invoke-entrypoint` is set.

### 3.4 Shared Utilities (`nanolayer/utils/`)

| Module | Responsibility | Key Design Details |
|---|---|---|
| **`invoker.py`** | Shell command execution | Reconfigures `sys.stdout`/`sys.stderr` to UTF-8 (preventing `UnicodeEncodeError` in ASCII container locales), enforces root privileges (`SUDO_UID` or `os.geteuid() == 0`), sets `HISTFILE=/dev/null` and `DEBIAN_FRONTEND=noninteractive`, streams `stderr` live while attaching tail `stderr` lines to `InvokerException` on failure, and provides `invoke_with_transient_retry()` to self-heal transient distro mirror/DNS/`5xx` errors (`NANOLAYER_NETWORK_RETRIES`). |
| **`linux_information_desk.py`** | Host OS & hardware probing | Parses `/etc/os-release` (falling back to `/usr/lib/os-release`) (`EnvFile`) and `/proc` files (`ProcFile`) without requiring root; normalizes `Architecture`, `Bitness`, and `LinuxReleaseID` using whitespace-tokenized `ID` / `ID_LIKE` matching (falling back to `ID` when `ID_LIKE` is blank) across Debian/Ubuntu/Raspbian, Alpine/Wolfi, RHEL/Fedora/Amazon/Azure/Mariner/Photon, openSUSE/SLES, and Arch/Manjaro. |
| **`http.py` & `github.py`** | Resilient HTTP & GitHub auth | `urlopen_with_retry()` restricts schemes to `http://`/`https://`, validates IDNA hostnames, honors `NANOLAYER_HTTP_TIMEOUT` / `NANOLAYER_HTTP_RETRIES`, and retries HTTP `429, 500, 502, 503, 504` (plus `403` with `Retry-After`) and transient network errors with exponential backoff (`0.5 * 2**attempt`, respecting numeric or HTTP-date `Retry-After` up to 5s). `github.py` resolves tokens from `GITHUB_TOKEN`/`GH_TOKEN` or `/run/secrets/*` and retries unauthenticated on HTTP `401`. |
| **`oci_registry.py`** | OCI Registry v2 client | Parses tag and `@sha256:` OCI refs (`parse_oci`), handles `401` `WWW-Authenticate: Bearer` token exchange (authenticating `ghcr.io` token requests when `GITHUB_TOKEN`/`GH_TOKEN` is set with anonymous fallback), resolves multi-arch OCI Image Indexes, filters non-feature attestation layers, and chunk-streams layer blobs with incremental `sha256:` verification. |
| **`settings.py` & `version.py`** | Runtime settings & self-version reporting | `NanolayerSettings` loads `NANOLAYER_*` environment overrides (`pydantic-settings`); `version.py` resolves package version via `importlib.metadata.version("nanolayer")` and queries GitHub tags/releases against `NANOLAYER_REPO` (defaulting to `mamanakis/nanolayer`). |

### 3.5 Runtime Execution Sequence

```mermaid
sequenceDiagram
    actor User as Dockerfile / Shell
    participant CLI as nanolayer/__main__.py
    participant Inst as Installer (pkg / apt / apk / dnf / pacman / zypper / gh_release / feature)
    participant Desk as LinuxInformationDesk
    participant Net as github.py / http.py / oci_registry.py
    participant Sys as Invoker / Filesystem

    User->>CLI: nanolayer install <installer> <args>
    CLI->>Inst: Dispatch subcommand

    alt Package Manager (pkg / apt-get / apt / aptitude / apk / dnf / pacman / zypper)
        Inst->>Desk: Detect distro (OS_RELEASE_PATH)
        Inst->>Sys: Snapshot cache state (e.g., AptInstallSession)
        Inst->>Sys: Execute package install via Invoker
        Inst->>Sys: Restore cache, purge temp PPAs/packages, clean all
    else GitHub Release (gh-release)
        Inst->>Desk: Detect arch, bitness, libc/platform
        Inst->>Net: ReleaseResolver -> resolve tag (retry + 401 fallback)
        Inst->>Net: AssetResolver -> filter & rank release assets
        Inst->>Net: Download selected asset
        Inst->>Sys: BinaryResolver + Archive -> extract & install binaries
    else Dev Container Feature (devcontainer-feature)
        Inst->>Net: OCIRegistry -> Bearer auth, manifest, SHA-256 layer
        Inst->>Sys: Parse devcontainer-feature.json, resolve user & options
        Inst->>Sys: Run install.sh (bash -i +H) & write /etc/profile.d
    end

    Inst-->>CLI: Exit status
    CLI-->>User: Clean container layer
```

---

## 4. Test Harness Architecture (`tests/`)

The repository uses a **four-tier pytest strategy** controlled by explicit markers in `pyproject.toml`:

| Tier | Pytest Marker / Command | Docker? | Network? | Purpose |
|---|---|---|---|---|
| **1. Offline Unit & Readiness** | `-m "not (integration or packaging or binary)"` | No | No | Fast logic tests for CLI, resolvers, HTTP retries, OS parity (`test_os_parity.py`), `AptInstallSession`, `ApkInstaller`, `DnfInstaller`, `PacmanInstaller`, `ZypperInstaller`, `OCIFeatureInstaller`, and `test_release_readiness.py` static guards. |
| **2. Packaging** | `-m packaging` (`tests/test_packaging.py`) | No | No | Builds a wheel offline (`--no-isolation`) into `tmp_path`, verifies `LICENSE` and `py.typed` bundling, installs the wheel into an isolated venv without network access, and runs `nanolayer --version`. Also verifies clean prerelease tag versions (`0.0.0rc1`). |
| **3. Live & Container Integration** | `-m integration` (`tests/installers/**`, `tests/utils`) | Yes (installers) | Yes | Runs real installers inside target Linux images (`debian`, `ubuntu`, `alpine`, `almalinux`, `rockylinux`, `archlinux`, `opensuse`) across `linux/amd64` and `linux/arm64`, plus live OCI registry, `devcontainer-feature`, and GitHub `401` fallback checks. |
| **4. Standalone Binary Smoke** | `-m binary` (`tests/test_binary_smoke.py`) | Yes | Yes | Mounts the frozen PyInstaller binary read-only into a bare container (no Python installed) and runs `--version`, distro package install (`apk`/`dnf`/`pacman`/`zypper`/`apt`), `gh-release` (`upx/upx`), and `devcontainer-feature` (`bash-command`). |

### 4.1 Why the Container Harness Uses `@devcontainers/cli` (`tests/helpers.py`)

Instead of maintaining static Dockerfiles for every test case, `execute_current_python_in_container()` dynamically synthesizes a temporary Dev Container Feature (`nanolayer-test-harness`) in a `TemporaryDirectory` and invokes `devcontainer features test`:

1. **Fast path (host site-packages bind mount)**: When the target container image matches the host's Python minor version, host architecture, and is not Alpine (`_needs_native_deps() == False`), the harness bind-mounts both the repo working tree and the host's `site-packages` into `/mnt/<hostname>/...` and sets `PYTHONPATH`. Tests run immediately against local edits with zero `pip install` overhead.
2. **Native/cross-arch path (`_needs_native_deps() == True`)**: For non-Linux hosts, Alpine (musl), non-matching Python images (e.g., `almalinux:9`, `rockylinux:9`, `archlinux`, `opensuse`), or cross-architecture runs (`linux/arm64` on `amd64`), host binary wheels are incompatible. In CI (`NANOLAYER_DOCKER_CACHE_SCOPE`), `_prepare_cached_base_image()` prebuilds and deduplicates a bootstrapped Python 3.12+ and runtime-wheel image via `docker buildx build --load` backed by GitHub Actions layer caching (`type=gha`); otherwise, the generated `install.sh` bootstraps Python 3.12+ and `pip` directly from `pyproject.toml`.
3. **Safe `GITHUB_TOKEN` forwarding**: To prevent GitHub API rate limits without baking tokens into Docker layers, the harness writes `GITHUB_TOKEN` to a temporary `.github_token` file in the bind-mounted repo, exports it inside the container's `test_.sh`, and removes it in a `finally` block.

```mermaid
sequenceDiagram
    participant Pytest as pytest (Host)
    participant Helper as tests/helpers.py
    participant Temp as Temp Feature Dir
    participant DevCLI as @devcontainers/cli
    participant Docker as Target Container (amd64 / arm64)

    Pytest->>Helper: execute_current_python_in_container(cmd, image, platform)
    Helper->>Helper: _needs_native_deps(image, platform)
    Helper->>Temp: Generate devcontainer-feature.json, install.sh, scenarios.json, test_.sh
    opt GITHUB_TOKEN present
        Helper->>Helper: Write temporary .github_token in repo mount
    end
    Helper->>DevCLI: DOCKER_DEFAULT_PLATFORM=<plat> devcontainer features test
    DevCLI->>Docker: Start image & bind-mount repo (+ host site-packages if compatible)
    opt Native deps required (Alpine / mismatched Python / cross-arch)
        Docker->>Docker: install.sh bootstraps Python 3.12+ & pip installs pyproject.toml deps
    end
    Docker->>Docker: Execute test_.sh (python3 -m nanolayer install ... && assertions)
    Docker-->>DevCLI: Exit code
    DevCLI-->>Helper: Return code
    Helper->>Helper: finally: unlink .github_token & delete Temp Dir
    Helper-->>Pytest: Assert returncode == 0
```

---

## 5. Standalone Binary Build Architecture (`scripts/build_binary.sh`)

`scripts/build_binary.sh` is the single entry point used by local developers, `run-tests.yaml`, and `release-binaries.yaml` to build standalone binaries inside a clean container:

- **Target compatibility**:
  - `glibc` targets build inside `quay.io/pypa/manylinux_2_28_{x86_64,aarch64}` (using `uv` to provision a managed Python 3.14 venv) so the resulting binary links against an older `glibc` baseline and runs across modern Debian, Ubuntu, RHEL/Fedora, SUSE, Arch, and Wolfi distros.
  - `musl` targets build inside `python:3.14-alpine` for native Alpine compatibility.
- **Isolated PyInstaller install**: Builds the wheel (`python -m build --wheel`), installs `"${whl}[binary]"` (pulling only runtime deps + `pyinstaller` from `pyproject.toml`), and runs `pyinstaller --onefile --collect-all nanolayer --copy-metadata nanolayer --hidden-import compression.zstd --specpath build` so `.zst` / `.tar.zst` decompression works out-of-the-box.
- **Clean-tag guard**: When `GITHUB_REF_TYPE=tag`, the script executes `./dist/$BINARY_NAME --version` and aborts if the version contains `.dev` or `+` (preventing dirty or untagged builds from being published).

---

## 6. GitHub Actions Workflows & CI/CD Architecture

The repository consolidates automation into four focused workflows under `.github/workflows/`, backed by `ci-targets.json` and `.github/dependabot.yml` (with PyPI publishing deliberately excluded in favor of verified GitHub Release binaries).

### 6.1 Workflow Responsibilities

| Workflow | Triggers | Purpose & Key Design Choices |
|---|---|---|
| **`run-tests.yaml`** (`Tests`) | `pull_request`, `push` (`main`), `workflow_dispatch` (`stage`) | Primary CI gate. Uses `dorny/paths-filter` (`changes` job) so docs-only PRs skip heavy test runs, caches Python `pip` wheels across all 7 `setup-python` steps, runs a Trivy `CRITICAL --ignore-unfixed` gate against an isolated runtime venv (`security-scan`), splits `linux/amd64` (`ubuntu-latest`) and `linux/arm64` (`ubuntu-24.04-arm`) integration suites onto native runners without QEMU, and caches bootstrapped test-container layers via Buildx (`type=gha`). |
| **`release-binaries.yaml`** (`Release Binaries`) | `push` (`tags: v*`), `workflow_dispatch` | Builds all 4 Linux target triples on **native** `ubuntu-24.04` (`x86_64`) and `ubuntu-24.04-arm` (`aarch64`) runners, smoke-tests every archive in a matching bare container (`ubuntu:24.04`, `debian:bookworm-slim`, `alpine:3.21`), generates and verifies `SHA256SUMS` (`sha256sum -c SHA256SUMS`), attests build provenance (`actions/attest-build-provenance`), and publishes the `.tgz` archives + `SHA256SUMS` to GitHub Releases (`softprops/action-gh-release`, auto-flagging prereleases when the tag contains `-`). |
| **`lifecycle-watch.yaml`** (`Lifecycle & LTS Watchdog`) | Monthly `schedule`, `workflow_dispatch` (`upgrade_newer`) | Runs `scripts/check_eol.py --apply-upgrades` against `endoflife.date` (`ci-targets.json`), auto-bumping approaching-EOL container tags across synced workflow/test files in a `chore/lifecycle-target-update` PR or opening/updating a deduplicated tracking issue. Honors `vars.ENABLE_SCHEDULED_MAINTENANCE != 'false'`. |
| **`pinact.yaml`** (`Pin GitHub Actions`) | `pull_request` (`.github/workflows/**`), monthly `schedule`, `workflow_dispatch` | Enforces SHA-pinned actions (`pinact run --check`) on PRs and opens/updates an automated `chore/pinact-update` PR monthly (`pinact run -u`) using `PINACT_TOKEN` (honoring `ENABLE_SCHEDULED_MAINTENANCE`). |
| **`dependabot.yml`** | Monthly schedule | Opens grouped monthly PRs separating `runtime-dependencies` (`pydantic*`, `typer*`, `natsort*`), `dev-dependencies`, and `github-actions`. |

### 6.2 CI & Release Pipeline Flow

```mermaid
flowchart TB
    subgraph CI ["run-tests.yaml (PR / push main / manual stage)"]
        direction TB
        TrigCI["Trigger: PR / push main / workflow_dispatch"] --> Filter["changes (dorny/paths-filter)"]
        Filter -->|"relevant_files or stage=lint-unit"| Lint["lint-and-typecheck (Py 3.12: ruff + mypy)"]
        Filter -->|"relevant_files or stage=security"| SecJ["security-scan (Trivy CRITICAL runtime venv gate)"]
        Filter -->|"relevant_files or stage=lint-unit"| UnitJ["unit-tests (Py 3.12, 3.13, 3.14)"]
        Filter -->|"relevant_files or stage=packaging-registry"| PackJ["packaging-test (Offline wheel & CLI: Py 3.12, 3.14)"]
        Filter -->|"relevant_files or stage=packaging-registry"| RegJ["registry-integration (tests/utils)"]
        Filter -->|"relevant_files or stage=integration"| IntJ["run-tests (Native amd64 & ubuntu-24.04-arm + GHA layer cache:<br/>pkg-managers & gh-release-and-feature)"]
        Filter -->|"main / packaging_files / stage=binary"| BinJ["binary-smoke-test (Bookworm build + bare-container smoke)"]
    end

    subgraph REL ["release-binaries.yaml (v* tag / manual)"]
        direction TB
        TrigRel["Trigger: push tag v* / workflow_dispatch"] --> BuildM["build matrix (4 native runners:<br/>x86_64 & aarch64 x gnu & musl)"]
        BuildM -->|"upload binary-*.tgz"| SmokeM["smoke-test matrix (4 bare containers:<br/>ubuntu, debian, alpine x2)"]
        SmokeM -->|"all 4 pass & refs/tags/*"| PubRel["publish-release (SHA256SUMS + actions/attest-build-provenance + softprops/action-gh-release)<br/>prerelease if tag contains '-'"]
    end

    subgraph SEC ["pinact.yaml & lifecycle-watch.yaml (Maintenance & Supply-Chain)"]
        direction TB
        TrigPin["PR on .github/workflows/**"] --> CheckPin["check-pinned (pinact run --check)"]
        SchedPin["Monthly cron / manual"] --> UpdPin["update-pinned (pinact run -u -> PR)"]
        SchedEol["Monthly cron / manual"] --> CheckEolJob["check-lifecycle (scripts/check_eol.py -> PR / issue)"]
    end
```

---

## 7. Versioning, Packaging & Cross-Platform Conventions

- **Dynamic versioning & GitHub-only distribution**: `pyproject.toml` declares `dynamic = ["version"]` backed by `setuptools-scm`. Clean Git tags (e.g., `v0.6.0`, `v0.0.0-rc1`) resolve to PEP 440 versions (`0.6.0`, `0.0.0rc1`) without hardcoded version strings, and `tests/test_packaging.py` verifies wheel builds and CLI entry points completely offline.
- **Type safety & packaging**: `nanolayer/py.typed` is included via `[tool.setuptools.package-data]` and verified by `tests/test_release_readiness.py`; `mypy` runs with `python_version = "3.12"` and `platform = "linux"` even on Windows hosts.
- **Line-ending discipline**: Because contributors may work on Windows, `tests/test_release_readiness.py` explicitly asserts that `scripts/build_binary.sh` and `.devcontainer/setup.sh` retain LF (`\n`) line endings, and `scripts/check_eol.py` writes LF-normalized files (`_write_lf_text()`).
- **Fork relocation & upstream lineage**: `nanolayer/utils/version.py` tracks `OWN_REPO` alongside `UPSTREAM_LINEAGE`. Running `python3 scripts/relocate_repo.py <owner>/<repo>` updates active repository and release URLs across `version.py`, `pyproject.toml`, `README.md`, `.github/ISSUE_TEMPLATE/config.yml`, `.agents/skills/`, and docs while appending the previous `OWN_REPO` to `UPSTREAM_LINEAGE` to preserve provenance (enforced zero-mutation in CI via `--check`).

---

## 8. AI Agent Context & Portable Skills (`AGENTS.md` & `.agents/skills/`)

To support both external Dev Container Feature / Dockerfile authors and internal repository maintainers with minimal token overhead, guidance is split into a root router and four focused skill playbooks:

| File | Audience | Scope |
|---|---|---|
| **`AGENTS.md`** | All agents | Entry-point routing table, repository map, non-negotiable invariants, and Linux/Windows verification commands. |
| **`docs/templates/`** | Feature authors | Canonical `library_scripts.sh` POSIX `sh` bootstrap helper plus 15 reference starter templates (`gh-release`, `apt-packages`, `apt-get-packages`, `aptitude-packages`, `homebrew-package`, `npm-package`, `pipx-package`, `pipenv-package`, `uv-package`, `asdf-package`, `mise-package`, `sdkman-package`, `cargo-package`, `go-package`, `conda-package`). |
| **`.agents/skills/use-nanolayer-cli/SKILL.md`** | External consumers | Single-layer Dockerfile bootstrap + `SHA256SUMS` verification, subcommand flags, `gh-release` tie-breaking, and `NANOLAYER_*` env vars. |
| **`.agents/skills/develop-installers-and-resolvers/SKILL.md`** | Internal contributors | Distro installer contract (input sanitization, transient retries, `add_note` error preservation), `gh-release` 3-stage pipeline, and `OCIFeatureInstaller`. |
| **`.agents/skills/verify-and-release/SKILL.md`** | QA & release engineers | 4-tier `pytest` suite, `ruff`/`mypy` gates, containerized PyInstaller builds, and `v*` GitHub Release procedures. |
| **`.agents/skills/maintain-targets-and-ci/SKILL.md`** | Maintainers | `ci-targets.json` + `scripts/check_eol.py` updates, `test_release_readiness.py` static workflow assertions, `pinact` SHA pinning, and Dependabot/Trivy upkeep. |
