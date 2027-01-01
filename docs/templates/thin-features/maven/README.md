# Thin Dev Container Feature Template (`maven`)

Reference thin JVM feature delegating to in-repo `sdkman-package:1` with `jdkVersion` support (`"latest"`, `"21-tem"`, `"none"`).

## Changes vs. Legacy Feature

- Collapses **three** legacy OCI pulls (`devcontainers/features/java:1.2.1` + `ebaskoro/devcontainer-features/sdkman:1.0.0` + `bash-command:1.0.6`) into **one** in-repo `sdkman-package:1` call.
- Retires the third-party `ebaskoro` OCI dependency completely.
- Preserves full backwards compatibility with `jdkVersion` (`"latest"` skips redundant JDK downloads when `java` is already installed, `"21-tem"` provisions a specific JDK via SDKMAN!, and `"none"` skips JDK checks).
