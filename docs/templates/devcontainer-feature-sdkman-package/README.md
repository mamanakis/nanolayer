# Dev Container Feature Starter Template (`sdkman-package`)

This directory provides a copy-ready starter template for authoring [SDKMAN!](https://sdkman.io/) JVM SDK and build-tool [Dev Container Features](https://containers.dev/implementors/features/) powered by [`nanolayer`](https://github.com/mamanakis/nanolayer).

---

## Upstream Issues Resolved by This Template

| Upstream Failure Mode | Template Resolution |
|---|---|
| **`/root/.sdkman` permission & cross-user UID conflicts** | Installs into shared `/usr/local/sdkman` (`SDKMAN_DIR`), reuses the existing non-root owner across chained features, and runs `sdk install` via sanitized `nanolayer_exec`. |
| **200+ MB leftover JDK `.zip`/`.tar.gz` archives in layer** | Purges `$SDKMAN_DIR/tmp` and `$SDKMAN_DIR/archives` on both success and failure without clobbering `ensure_nanolayer`'s `EXIT` cleanup trap. |
| **`java` / `mvn` / `gradle` missing in non-interactive shells** | Persists `$SDKMAN_DIR/candidates/<candidate>/current/bin` (plus `JAVA_HOME`, `MAVEN_HOME`, `GRADLE_HOME`, `KOTLIN_HOME`) via `nanolayer_env_export` while wiring `sdkman-init.sh` for interactive `sdk` commands. |
| **`set -u` crashes & interactive self-update prompts** | Enforces `sdkman_auto_answer=true` and `sdkman_selfupdate_feature=false` in `$SDKMAN_DIR/etc/config`, bootstraps via `nanolayer_download` (`?rcupdate=false`), and isolates `sdkman-init.sh` from `nounset` shell traps. |
| **Floating Java vendor tags (`21-tem`, `17-tem`, `21`)** | Resolves partial Java version/vendor selectors against `sdk list java` identifiers automatically before falling back to exact version strings. |
| **3-feature JVM chains (`java` + `ebaskoro/sdkman` + `bash-command`)** | Supports `jdkVersion` (`"none"`, `"latest"`, `"21-tem"`, `"17-tem"`) to provision a missing or pinned JDK alongside `maven`/`gradle`/`kotlin`/`sbt`/`ant` in a single OCI pull. |

---

## Usage in `devcontainer.json`

Copy this folder into `src/sdkman-package/` in your Dev Container Features repository:

```json
{
    "features": {
        "ghcr.io/your-org/features/sdkman-package:1": {
            "candidate": "java",
            "version": "21-tem"
        }
    }
}
```
