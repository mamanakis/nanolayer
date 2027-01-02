# Thin Dev Container Feature Template (`netcat`)

Reference thin OS-package feature replacing Debian-only `apt-get-packages:1.0.12` delegation with direct cross-distro `nanolayer_install_pkg` and `|` fallback candidates.

## Changes vs. Legacy Feature

- Replaces `devcontainer-feature "ghcr.io/.../apt-get-packages:1.0.12"` with direct `nanolayer_install_pkg "netcat-openbsd|nmap-ncat|openbsd-netcat"`, skipping the GHCR OCI pull entirely.
- Works across Debian/Ubuntu/Alpine/openSUSE (`netcat-openbsd`), RHEL/Fedora/AlmaLinux/Rocky (`nmap-ncat`), and Arch/Manjaro (`openbsd-netcat`) while restoring OS package caches in the same layer.
