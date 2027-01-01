# Dev Container Feature Starter Template (`aptitude-packages`)

This directory provides a copy-ready starter template for authoring **noninteractive** `aptitude` [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Noninteractive Hardening & Layer Hygiene

| Hazard in Automated Builds | Template Safeguard |
|:---|:---|
| **Interactive conflict-resolver or TTY prompts** | Exports `DEBIAN_FRONTEND=noninteractive`, `DEBCONF_NONINTERACTIVE_SEEN=true`, `APT_LISTCHANGES_FRONTEND=none`, `UCF_FORCE_CONFFOLD=1`, closes `stdin` (`</dev/null`), and sets `Aptitude::CmdLine::Assume-Yes` + `Aptitude::ProblemResolver::SolutionCost`. |
| **`dpkg` conffile prompts hanging builds** | Injects an ephemeral `/etc/apt/apt.conf.d/99nanolayer-aptitude-noninteractive` drop-in (`--force-confdef`, `--force-confold`, `Dpkg::Use-Pty "0"`) and removes it on both success and failure without clobbering `ensure_nanolayer`'s `EXIT` trap. |
| **`aptitude` missing on slim Debian/Ubuntu images** | `nanolayer install aptitude` bootstraps `aptitude` temporarily and purges it afterward unless `keepAptitude=true` is requested. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/aptitude-packages/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/aptitude-packages:1": {
            "packages": "jq,curl"
        }
    }
}
```
