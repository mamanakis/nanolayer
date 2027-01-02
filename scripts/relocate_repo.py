#!/usr/bin/env python3
"""Relocate nanolayer repository references to a new GitHub owner/repo slug.

Reads ``OWN_REPO`` and ``UPSTREAM_LINEAGE`` from ``nanolayer/utils/version.py``,
appends the previous ``OWN_REPO`` to ``UPSTREAM_LINEAGE`` for upstream
traceability, and updates active repository/release references across metadata
and documentation while keeping the ``nanolayer`` CLI binary name intact.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent
VERSION_REL_PATH = Path("nanolayer/utils/version.py")
SETTINGS_REL_PATH = Path("nanolayer/utils/settings.py")
PYPROJECT_REL_PATH = Path("pyproject.toml")
README_REL_PATH = Path("README.md")
AGENTS_REL_PATH = Path("AGENTS.md")
ROOT_DOC_REL_PATHS = (
    AGENTS_REL_PATH,
    Path("MAINTAINING.md"),
    Path("SUPPORT.md"),
    Path("CHANGELOG.md"),
)
ISSUE_CONFIG_REL_PATH = Path(".github/ISSUE_TEMPLATE/config.yml")
CLI_SKILL_REL_PATH = Path(".agents/skills/use-nanolayer-cli/SKILL.md")
ARCHITECTURE_DOC_REL_PATH = Path("docs/architecture.md")
TEMPLATE_LIB_SCRIPT_REL_PATH = Path(
    "docs/templates/devcontainer-feature-gh-release/library_scripts.sh"
)
TEMPLATE_LIB_SCRIPT_REL_PATHS = (
    TEMPLATE_LIB_SCRIPT_REL_PATH,
    Path("docs/templates/devcontainer-feature-apt-packages/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-apt-get-packages/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-aptitude-packages/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-homebrew-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-npm-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-pipx-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-pipenv-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-asdf-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-sdkman-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-uv-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-mise-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-cargo-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-go-package/library_scripts.sh"),
    Path("docs/templates/devcontainer-feature-conda-package/library_scripts.sh"),
    Path("docs/templates/thin-features/elixir/library_scripts.sh"),
    Path("docs/templates/thin-features/grype/library_scripts.sh"),
    Path("docs/templates/thin-features/maven/library_scripts.sh"),
    Path("docs/templates/thin-features/netcat/library_scripts.sh"),
    Path("docs/templates/thin-features/renovate-cli/library_scripts.sh"),
    Path("docs/templates/thin-features/worktrunk/library_scripts.sh"),
    Path("docs/templates/thin-features/xmrig/library_scripts.sh"),
    Path("docs/templates/thin-features/yamllint/library_scripts.sh"),
)

LINEAGE_START_MARKER = "<!-- nanolayer:lineage:start -->"
LINEAGE_END_MARKER = "<!-- nanolayer:lineage:end -->"

REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SCAN_DIRS = ("nanolayer", "docs", "scripts", ".github", ".devcontainer", ".agents")
SCAN_SUFFIXES = {".py", ".md", ".sh", ".yaml", ".yml", ".json", ".toml"}

_GITHUB_RELEASES_URL_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/releases\b"
)
_GITHUB_ADVISORIES_URL_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/security/advisories\b"
)
_NANOLAYER_GITHUB_URL_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/nanolayer)(?![A-Za-z0-9_.-])"
)
_NANOLAYER_DOWNLOAD_URL_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/releases/"
    r"(?:latest/download|download/[^\s\"')`]+)/nanolayer\b"
)

_OWN_REPO_ASSIGN_RE = re.compile(r'^OWN_REPO\s*=\s*".*"$', re.MULTILINE)
_LINEAGE_ASSIGN_RE = re.compile(
    r"^UPSTREAM_LINEAGE(?:\s*:\s*[^=]+)?\s*=\s*\([\s\S]*?\)$", re.MULTILINE
)
_UPSTREAM_URL_LINE_RE = re.compile(r'^Upstream\s*=\s*".*"\n?', re.MULTILINE)
_ISSUES_URL_LINE_RE = re.compile(r'^(Issues\s*=\s*".*")$', re.MULTILINE)


@dataclass(frozen=True)
class RelocationResult:
    previous_repo: str
    target_repo: str
    previous_lineage: tuple[str, ...]
    updated_lineage: tuple[str, ...]
    changed_files: tuple[Path, ...]
    dry_run: bool


def validate_repo_slug(slug: str) -> str:
    cleaned = slug.strip()
    if not REPO_SLUG_RE.match(cleaned):
        raise ValueError(
            f"Invalid GitHub repository slug {slug!r}; expected 'owner/repo'."
        )
    owner, repo = cleaned.split("/", 1)
    if owner in {".", ".."} or repo in {".", ".."} or repo.endswith(".git"):
        raise ValueError(
            f"Invalid GitHub repository slug {slug!r}; pass 'owner/repo' without '.git'."
        )
    return cleaned


def read_version_lineage(version_path: Path) -> tuple[str, tuple[str, ...]]:
    source = version_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(version_path))

    own_repo: str | None = None
    lineage: tuple[str, ...] = ()

    for node in tree.body:
        target_name: str | None = None
        value_node: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                target_name = node.targets[0].id
                value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value

        if target_name == "OWN_REPO" and value_node is not None:
            val = ast.literal_eval(value_node)
            if not isinstance(val, str):
                raise ValueError("OWN_REPO in version.py must be a string literal")
            own_repo = val
        elif target_name == "UPSTREAM_LINEAGE" and value_node is not None:
            val = ast.literal_eval(value_node)
            if not isinstance(val, tuple) or not all(
                isinstance(item, str) for item in val
            ):
                raise ValueError(
                    "UPSTREAM_LINEAGE in version.py must be a tuple of string literals"
                )
            lineage = val

    if own_repo is None:
        raise ValueError(f"Could not find OWN_REPO assignment in {version_path}")

    return own_repo, lineage


def compute_updated_lineage(
    current_repo: str,
    current_lineage: tuple[str, ...],
    target_repo: str,
) -> tuple[str, ...]:
    ordered: list[str] = []
    for slug in (*current_lineage, current_repo):
        if slug != target_repo and slug not in ordered:
            ordered.append(slug)
    return tuple(ordered)


def _format_lineage_assignment(lineage: tuple[str, ...]) -> str:
    if not lineage:
        return "UPSTREAM_LINEAGE: tuple[str, ...] = ()"
    if len(lineage) == 1:
        single = f'UPSTREAM_LINEAGE: tuple[str, ...] = ("{lineage[0]}",)'
        if len(single) <= 100:
            return single
    items = "\n".join(f'    "{slug}",' for slug in lineage)
    return f"UPSTREAM_LINEAGE: tuple[str, ...] = (\n{items}\n)"


def _render_version_py(
    content: str, target_repo: str, updated_lineage: tuple[str, ...]
) -> str:
    own_line = f'OWN_REPO = "{target_repo}"'
    lineage_block = _format_lineage_assignment(updated_lineage)

    if not _OWN_REPO_ASSIGN_RE.search(content):
        raise ValueError("Could not locate OWN_REPO line in version.py")
    updated = _OWN_REPO_ASSIGN_RE.sub(own_line, content, count=1)

    if _LINEAGE_ASSIGN_RE.search(updated):
        updated = _LINEAGE_ASSIGN_RE.sub(lineage_block, updated, count=1)
    else:
        updated = updated.replace(own_line, f"{own_line}\n{lineage_block}", 1)
    return updated


def _render_pyproject_toml(
    content: str,
    current_repo: str,
    target_repo: str,
    updated_lineage: tuple[str, ...],
) -> str:
    updated = content.replace(
        f"https://github.com/{current_repo}",
        f"https://github.com/{target_repo}",
    )
    if updated_lineage:
        upstream_line = f'Upstream = "https://github.com/{updated_lineage[-1]}"'
        if _UPSTREAM_URL_LINE_RE.search(updated):
            updated = _UPSTREAM_URL_LINE_RE.sub(f"{upstream_line}\n", updated, count=1)
        elif _ISSUES_URL_LINE_RE.search(updated):
            updated = _ISSUES_URL_LINE_RE.sub(
                rf"\1\n{upstream_line}", updated, count=1
            )
    else:
        updated = _UPSTREAM_URL_LINE_RE.sub("", updated)
    return updated


def _render_lineage_markdown_block(
    target_repo: str, updated_lineage: tuple[str, ...]
) -> str:
    chain = (*updated_lineage, target_repo)
    chain_links = " -> ".join(
        f"[{slug}](https://github.com/{slug})" for slug in chain
    )
    lines = [
        LINEAGE_START_MARKER,
        f"- **Current repository**: [{target_repo}](https://github.com/{target_repo})",
        f"- **Upstream lineage**: {chain_links}",
        LINEAGE_END_MARKER,
    ]
    return "\n".join(lines)


def _render_readme(
    content: str,
    current_repo: str,
    target_repo: str,
    updated_lineage: tuple[str, ...],
) -> str:
    lineage_section = _render_lineage_markdown_block(target_repo, updated_lineage)
    if LINEAGE_START_MARKER in content and LINEAGE_END_MARKER in content:
        before, remainder = content.split(LINEAGE_START_MARKER, 1)
        _inside, after = remainder.split(LINEAGE_END_MARKER, 1)
        return (
            before.replace(current_repo, target_repo)
            + lineage_section
            + after.replace(current_repo, target_repo)
        )
    replaced = content.replace(current_repo, target_repo).rstrip("\n")
    return f"{replaced}\n\n{lineage_section}\n"


def _write_lf(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def relocate_repository(
    target_repo: str,
    *,
    repo_root: Path = DEFAULT_REPO_ROOT,
    dry_run: bool = False,
) -> RelocationResult:
    validated_target = validate_repo_slug(target_repo)
    root = repo_root.resolve()
    version_path = root / VERSION_REL_PATH
    current_repo, current_lineage = read_version_lineage(version_path)

    if validated_target == current_repo:
        return RelocationResult(
            previous_repo=current_repo,
            target_repo=validated_target,
            previous_lineage=current_lineage,
            updated_lineage=current_lineage,
            changed_files=(),
            dry_run=dry_run,
        )

    updated_lineage = compute_updated_lineage(
        current_repo=current_repo,
        current_lineage=current_lineage,
        target_repo=validated_target,
    )

    planned_updates: dict[Path, str] = {}

    version_old = version_path.read_text(encoding="utf-8")
    version_new = _render_version_py(version_old, validated_target, updated_lineage)
    if version_new != version_old:
        planned_updates[version_path] = version_new

    pyproject_path = root / PYPROJECT_REL_PATH
    if pyproject_path.is_file():
        pyproject_old = pyproject_path.read_text(encoding="utf-8")
        pyproject_new = _render_pyproject_toml(
            pyproject_old, current_repo, validated_target, updated_lineage
        )
        if pyproject_new != pyproject_old:
            planned_updates[pyproject_path] = pyproject_new

    readme_path = root / README_REL_PATH
    if readme_path.is_file():
        readme_old = readme_path.read_text(encoding="utf-8")
        readme_new = _render_readme(
            readme_old, current_repo, validated_target, updated_lineage
        )
        if readme_new != readme_old:
            planned_updates[readme_path] = readme_new

    excluded = {
        version_path.resolve(),
        pyproject_path.resolve(),
        readme_path.resolve(),
        (root / "scripts" / "relocate_repo.py").resolve(),
    }
    for candidate in _iter_scanned_files(root, excluded):
        old_text = candidate.read_text(encoding="utf-8")
        if current_repo in old_text:
            planned_updates[candidate] = old_text.replace(
                current_repo, validated_target
            )

    changed_rel_paths = tuple(
        path.relative_to(root) for path in sorted(planned_updates)
    )

    if not dry_run:
        for file_path, new_content in planned_updates.items():
            _write_lf(file_path, new_content)

    return RelocationResult(
        previous_repo=current_repo,
        target_repo=validated_target,
        previous_lineage=current_lineage,
        updated_lineage=updated_lineage,
        changed_files=changed_rel_paths,
        dry_run=dry_run,
    )


def _iter_scanned_files(root: Path, excluded: set[Path]) -> list[Path]:
    discovered: list[Path] = []
    for rel_md in ROOT_DOC_REL_PATHS:
        md_path = root / rel_md
        if md_path.is_file() and md_path.resolve() not in excluded:
            discovered.append(md_path)
    for dir_name in SCAN_DIRS:
        scan_dir = root / dir_name
        if not scan_dir.is_dir():
            continue
        for candidate in sorted(scan_dir.rglob("*")):
            if (
                not candidate.is_file()
                or "__pycache__" in candidate.parts
                or candidate.suffix.lower() not in SCAN_SUFFIXES
                or candidate.resolve() in excluded
            ):
                continue
            discovered.append(candidate)
    return discovered


def _read_default_repo(settings_path: Path) -> str | None:
    source = settings_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(settings_path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name) and node.targets[0].id == "DEFAULT_REPO":
                val = ast.literal_eval(node.value)
                return val if isinstance(val, str) else None
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "DEFAULT_REPO" and node.value is not None:
                val = ast.literal_eval(node.value)
                return val if isinstance(val, str) else None
    return None


def check_repository_lineage(*, repo_root: Path = DEFAULT_REPO_ROOT) -> tuple[str, ...]:
    root = repo_root.resolve()
    version_path = root / VERSION_REL_PATH
    if not version_path.is_file():
        return (f"Missing {VERSION_REL_PATH.as_posix()}",)

    errors: list[str] = []
    try:
        own_repo, lineage = read_version_lineage(version_path)
        validate_repo_slug(own_repo)
    except (SyntaxError, ValueError) as exc:
        return (f"{VERSION_REL_PATH.as_posix()}: {exc}",)

    for slug in lineage:
        try:
            validate_repo_slug(slug)
        except ValueError as exc:
            errors.append(f"{VERSION_REL_PATH.as_posix()}: {exc}")

    if own_repo in lineage:
        errors.append(
            f"{VERSION_REL_PATH.as_posix()}: OWN_REPO ({own_repo}) must not appear in UPSTREAM_LINEAGE"
        )
    if len(set(lineage)) != len(lineage):
        errors.append(
            f"{VERSION_REL_PATH.as_posix()}: UPSTREAM_LINEAGE contains duplicate entries"
        )

    settings_path = root / SETTINGS_REL_PATH
    if settings_path.is_file():
        try:
            default_repo = _read_default_repo(settings_path)
        except (SyntaxError, ValueError) as exc:
            errors.append(f"{SETTINGS_REL_PATH.as_posix()}: {exc}")
        else:
            if default_repo != own_repo:
                errors.append(
                    f"{SETTINGS_REL_PATH.as_posix()}: DEFAULT_REPO is {default_repo!r}, expected {own_repo!r}"
                )

    pyproject_path = root / PYPROJECT_REL_PATH
    if not pyproject_path.is_file():
        errors.append(f"Missing {PYPROJECT_REL_PATH.as_posix()}")
    else:
        try:
            pyproject_data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            errors.append(f"{PYPROJECT_REL_PATH.as_posix()}: invalid TOML ({exc})")
        else:
            urls = pyproject_data.get("project", {}).get("urls", {})
            expected_urls = {
                "Homepage": f"https://github.com/{own_repo}",
                "Repository": f"https://github.com/{own_repo}",
                "Issues": f"https://github.com/{own_repo}/issues",
            }
            for key, expected_val in expected_urls.items():
                if urls.get(key) != expected_val:
                    errors.append(
                        f"{PYPROJECT_REL_PATH.as_posix()}: project.urls.{key} is "
                        f"{urls.get(key)!r}, expected {expected_val!r}"
                    )
            if lineage:
                expected_upstream = f"https://github.com/{lineage[-1]}"
                if urls.get("Upstream") != expected_upstream:
                    errors.append(
                        f"{PYPROJECT_REL_PATH.as_posix()}: project.urls.Upstream is "
                        f"{urls.get('Upstream')!r}, expected {expected_upstream!r}"
                    )
            elif "Upstream" in urls:
                errors.append(
                    f"{PYPROJECT_REL_PATH.as_posix()}: unexpected project.urls.Upstream when UPSTREAM_LINEAGE is empty"
                )

    readme_path = root / README_REL_PATH
    if not readme_path.is_file():
        errors.append(f"Missing {README_REL_PATH.as_posix()}")
    else:
        readme_text = readme_path.read_text(encoding="utf-8")
        expected_lineage_block = _render_lineage_markdown_block(own_repo, lineage)
        if expected_lineage_block not in readme_text:
            errors.append(
                f"{README_REL_PATH.as_posix()}: missing or drifted lineage block for {own_repo}"
            )
        if LINEAGE_START_MARKER in readme_text and LINEAGE_END_MARKER in readme_text:
            before, remainder = readme_text.split(LINEAGE_START_MARKER, 1)
            _inside, after = remainder.split(LINEAGE_END_MARKER, 1)
            readme_outside = before + after
        else:
            readme_outside = readme_text

        if f"https://github.com/{own_repo}/releases" not in readme_outside:
            errors.append(
                f"{README_REL_PATH.as_posix()}: missing release URL for {own_repo}"
            )
        for match in _GITHUB_RELEASES_URL_RE.finditer(readme_outside):
            if match.group(1) != own_repo:
                errors.append(
                    f"{README_REL_PATH.as_posix()}: release URL references {match.group(1)} instead of {own_repo}"
                )
        for upstream_slug in lineage:
            if upstream_slug in readme_outside:
                errors.append(
                    f"{README_REL_PATH.as_posix()}: stale upstream reference {upstream_slug} outside lineage block"
                )

    issue_cfg_path = root / ISSUE_CONFIG_REL_PATH
    if issue_cfg_path.is_file():
        issue_text = issue_cfg_path.read_text(encoding="utf-8")
        expected_advisory = f"https://github.com/{own_repo}/security/advisories/new"
        if expected_advisory not in issue_text:
            errors.append(
                f"{ISSUE_CONFIG_REL_PATH.as_posix()}: missing advisory URL {expected_advisory}"
            )
        for match in _GITHUB_ADVISORIES_URL_RE.finditer(issue_text):
            if match.group(1) != own_repo:
                errors.append(
                    f"{ISSUE_CONFIG_REL_PATH.as_posix()}: advisory URL references {match.group(1)} instead of {own_repo}"
                )

    cli_skill_path = root / CLI_SKILL_REL_PATH
    if cli_skill_path.is_file():
        skill_text = cli_skill_path.read_text(encoding="utf-8")
        if f"https://github.com/{own_repo}/releases" not in skill_text:
            errors.append(
                f"{CLI_SKILL_REL_PATH.as_posix()}: missing release URL for {own_repo}"
            )
        if f"`{own_repo}`" not in skill_text:
            errors.append(
                f"{CLI_SKILL_REL_PATH.as_posix()}: missing `{own_repo}` default reference"
            )
        for match in _GITHUB_RELEASES_URL_RE.finditer(skill_text):
            if match.group(1) != own_repo:
                errors.append(
                    f"{CLI_SKILL_REL_PATH.as_posix()}: release URL references {match.group(1)} instead of {own_repo}"
                )

    for doc_rel_path in (ARCHITECTURE_DOC_REL_PATH, AGENTS_REL_PATH):
        doc_path = root / doc_rel_path
        if doc_path.is_file() and f"`{own_repo}`" not in doc_path.read_text(encoding="utf-8"):
            errors.append(
                f"{doc_rel_path.as_posix()}: missing `{own_repo}` reference"
            )

    for rel_lib_path in TEMPLATE_LIB_SCRIPT_REL_PATHS:
        template_lib_path = root / rel_lib_path
        if template_lib_path.is_file():
            lib_text = template_lib_path.read_text(encoding="utf-8")
            if f"NANOLAYER_REPO:-{own_repo}" not in lib_text:
                errors.append(
                    f"{rel_lib_path.as_posix()}: missing default "
                    f"NANOLAYER_REPO:-{own_repo} fallback"
                )

    excluded = {
        version_path.resolve(),
        pyproject_path.resolve(),
        readme_path.resolve(),
        (root / "scripts" / "relocate_repo.py").resolve(),
    }
    for candidate in _iter_scanned_files(root, excluded):
        rel_str = candidate.relative_to(root).as_posix()
        text = candidate.read_text(encoding="utf-8")
        for upstream_slug in lineage:
            if upstream_slug in text:
                errors.append(
                    f"{rel_str}: stale upstream reference {upstream_slug} (expected {own_repo})"
                )
        for pattern in (_NANOLAYER_GITHUB_URL_RE, _NANOLAYER_DOWNLOAD_URL_RE):
            for match in pattern.finditer(text):
                if match.group(1) != own_repo:
                    errors.append(
                        f"{rel_str}: GitHub URL references {match.group(1)} instead of {own_repo}"
                    )

    return tuple(dict.fromkeys(errors))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Relocate OWN_REPO across nanolayer metadata and docs while "
            "preserving UPSTREAM_LINEAGE."
        )
    )
    parser.add_argument(
        "target_repo",
        nargs="?",
        help="Target GitHub repository slug in 'owner/repo' format (e.g. newguy/nlayer).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned repository and lineage changes without modifying files.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Display current OWN_REPO and UPSTREAM_LINEAGE and exit.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "Verify active URLs, skills, docs, and issue templates match "
            "OWN_REPO and UPSTREAM_LINEAGE without modifying files."
        ),
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="Path to the repository root (defaults to parent of scripts/).",
    )
    args = parser.parse_args(argv)

    if args.check:
        if args.status or args.dry_run or args.target_repo:
            parser.error(
                "--check cannot be combined with target_repo, --status, or --dry-run."
            )
        drift_errors = check_repository_lineage(repo_root=args.root)
        if drift_errors:
            print(
                f"Repository lineage drift detected ({len(drift_errors)} issue(s)):",
                file=sys.stderr,
            )
            for issue in drift_errors:
                print(f"  - {issue}", file=sys.stderr)
            return 1
        version_path = args.root.resolve() / VERSION_REL_PATH
        current_repo, _ = read_version_lineage(version_path)
        print(
            f"OK: repository references match OWN_REPO ({current_repo}) and UPSTREAM_LINEAGE."
        )
        return 0

    version_path = args.root.resolve() / VERSION_REL_PATH
    if args.status:
        current_repo, current_lineage = read_version_lineage(version_path)
        print(f"OWN_REPO: {current_repo}")
        print(
            f"UPSTREAM_LINEAGE: {' -> '.join(current_lineage) if current_lineage else '(none)'}"
        )
        return 0

    if not args.target_repo:
        parser.error("target_repo is required unless --status or --check is specified.")

    try:
        result = relocate_repository(
            args.target_repo,
            repo_root=args.root,
            dry_run=args.dry_run,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if not result.changed_files:
        print(f"No changes needed: OWN_REPO is already {result.target_repo}.")
        return 0

    mode_prefix = "[DRY RUN] " if result.dry_run else ""
    print(f"{mode_prefix}OWN_REPO: {result.previous_repo} -> {result.target_repo}")
    print(
        f"{mode_prefix}UPSTREAM_LINEAGE: "
        f"{' -> '.join(result.updated_lineage) if result.updated_lineage else '(none)'}"
    )
    for rel_path in result.changed_files:
        print(f"{mode_prefix}updated: {rel_path.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
