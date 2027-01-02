# Dev Container Feature Starter Template (`go-package`)

This directory provides a copy-ready starter template for compiling and installing Go module CLI tools (`go install`) in [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|---|---|
| **300+ MB leftover `GOMODCACHE` & `GOCACHE` layer bloat (and read-only `0555` cleanup failures)** | Isolates `GOPATH`, `GOMODCACHE`, and `GOCACHE` inside an ephemeral `mktemp -d` directory, runs `chmod -R u+w` on read-only module directories, and deletes all caches on both success and failure. |
| **Unstripped Go binaries & root module execution** | Compiles as a non-root user via `nanolayer_exec` with `CGO_ENABLED=0` and `-trimpath -ldflags="-s -w"` by default (~30% smaller static executables), then installs finished binaries into `gobin`. |
| **Distro Go package naming differences (`golang` vs `go`)** | Bootstraps `ca-certificates,git,golang\|go` via cross-distro `nanolayer_install_pkg` with automatic OS package-list restoration. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/go-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/go-package:1": {
            "package": "mvdan.cc/sh/v3/cmd/shfmt,golang.org/x/tools/gopls",
            "version": "latest"
        }
    }
}
```
