# Dev Container Feature Starter Template (`apt-packages`)

This directory provides a copy-ready starter template for authoring Debian/Ubuntu `apt` [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Key Capabilities

| Capability | Behavior |
|:---|:---|
| **Single-layer `/var/lib/apt/lists` hygiene** | Snapshots pre-existing APT index lists and restores them (or deletes newly created lists) in `finally`, avoiding ~20+ MB layer bloat. |
| **Fallback candidates (`pkgA\|pkgB`)** | Probes candidate names across Debian/Ubuntu releases (for example `gpg\|gnupg2` or `netcat-openbsd\|netcat-traditional`). |
| **Ephemeral build helpers (`ephemeral`)** | Installs temporary build dependencies (`gcc,make`) and purges newly added helpers before the `RUN` layer completes. |
| **Temporary PPA lifecycle (`ppas`)** | Bootstraps `software-properties-common` temporarily, installs from the PPA, removes the PPA, and purges temporary PPA helpers. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/apt-packages/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/apt-packages:1": {
            "packages": "jq,gpg|gnupg2",
            "ppas": "ppa:git-core/ppa"
        }
    }
}
```
