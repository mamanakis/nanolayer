# Dev Container Feature Starter Template (`apt-get-packages`)

This directory provides a copy-ready starter template for authoring script-stable Debian/Ubuntu `apt-get` [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Why `apt-get-packages`?

- Uses `apt-get -y install --no-install-recommends` for deterministic, non-interactive CLI scripting across Debian, Ubuntu, Raspbian, and Kali containers.
- Supports `pkgA|pkgB` fallback candidates and `--ephemeral` temporary build helpers purged in the same `RUN` layer.
- Automatically snapshots/restores `/var/lib/apt/lists` and cleans temporary PPA helper packages (`software-properties-common`, `python3-launchpadlib`).

---

## Usage in `devcontainer.json`

Copy this folder into `src/apt-get-packages/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/apt-get-packages:1": {
            "packages": "ca-certificates,curl,netcat-openbsd|netcat-traditional",
            "ephemeral": "gcc,make"
        }
    }
}
```
