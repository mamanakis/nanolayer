#!/usr/bin/env python3
"""Sync canonical library_scripts.sh and enforce LF line endings across templates."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_LIB_REL_PATH = Path(
    "docs/templates/devcontainer-feature-gh-release/library_scripts.sh"
)
EXTRA_LF_SCRIPT_REL_PATHS = (
    Path("scripts/build_binary.sh"),
    Path(".devcontainer/setup.sh"),
)


def _iter_template_dirs(repo_root: Path) -> list[Path]:
    templates_root = repo_root / "docs" / "templates"
    if not templates_root.is_dir():
        return []
    base_dirs = [
        path
        for path in templates_root.glob("devcontainer-feature-*")
        if path.is_dir()
    ]
    thin_root = templates_root / "thin-features"
    thin_dirs = (
        [path for path in thin_root.iterdir() if path.is_dir()]
        if thin_root.is_dir()
        else []
    )
    return sorted([*base_dirs, *thin_dirs])


def sync_templates(*, repo_root: Path = DEFAULT_REPO_ROOT, check: bool = False) -> list[str]:
    root = repo_root.resolve()
    canonical_lib = root / CANONICAL_LIB_REL_PATH
    if not canonical_lib.is_file():
        return [f"Missing canonical library script: {CANONICAL_LIB_REL_PATH.as_posix()}"]

    canonical_bytes = canonical_lib.read_bytes().replace(b"\r\n", b"\n")
    issues: list[str] = []

    if canonical_lib.read_bytes() != canonical_bytes:
        if check:
            issues.append(f"{CANONICAL_LIB_REL_PATH.as_posix()}: contains CRLF line endings")
        else:
            canonical_lib.write_bytes(canonical_bytes)

    template_dirs = _iter_template_dirs(root)
    if not template_dirs:
        issues.append("No devcontainer-feature-* directories found under docs/templates/")
        return issues

    for template_dir in template_dirs:
        target_lib = template_dir / "library_scripts.sh"
        rel_target_lib = target_lib.relative_to(root).as_posix()
        if not target_lib.is_file():
            if check:
                issues.append(f"{rel_target_lib}: missing library_scripts.sh")
            else:
                target_lib.write_bytes(canonical_bytes)
        elif target_lib.read_bytes() != canonical_bytes:
            if check:
                issues.append(
                    f"{rel_target_lib}: drifted from {CANONICAL_LIB_REL_PATH.as_posix()}"
                )
            else:
                target_lib.write_bytes(canonical_bytes)

        for sh_file in sorted(template_dir.glob("*.sh")):
            raw = sh_file.read_bytes()
            normalized = raw.replace(b"\r\n", b"\n")
            if raw != normalized:
                if check:
                    issues.append(
                        f"{sh_file.relative_to(root).as_posix()}: contains CRLF line endings"
                    )
                else:
                    sh_file.write_bytes(normalized)

    for rel_script in EXTRA_LF_SCRIPT_REL_PATHS:
        script_path = root / rel_script
        if script_path.is_file():
            raw = script_path.read_bytes()
            normalized = raw.replace(b"\r\n", b"\n")
            if raw != normalized:
                if check:
                    issues.append(f"{rel_script.as_posix()}: contains CRLF line endings")
                else:
                    script_path.write_bytes(normalized)

    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify library_scripts.sh parity and LF line endings without modifying files.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="Path to the repository root.",
    )
    args = parser.parse_args(argv)

    issues = sync_templates(repo_root=args.root, check=args.check)
    if issues:
        for issue in issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1

    action = "Verified" if args.check else "Synced"
    count = len(_iter_template_dirs(args.root.resolve()))
    print(f"{action} {count} starter template(s) under docs/templates/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
