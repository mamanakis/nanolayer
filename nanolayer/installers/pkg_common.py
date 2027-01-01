"""Shared package candidate parsing, probing, and ephemeral helper tracking."""

from collections.abc import Callable, Sequence


class PackageCandidateNotFoundError(RuntimeError):
    """Raised when none of the `|`-delimited fallback package candidates exist."""


def parse_package_specs(
    packages: Sequence[str] | None, *, allow_empty: bool = False
) -> list[tuple[str, ...]]:
    specs: list[tuple[str, ...]] = []
    for raw in packages or ():
        stripped = raw.strip()
        if not stripped:
            continue
        if "|" in stripped:
            parts = [part.strip() for part in stripped.split("|")]
            if any(not part for part in parts):
                raise ValueError(f"invalid package name: {stripped}")
            for part in parts:
                if part.startswith("-"):
                    raise ValueError(f"invalid package name: {part}")
            specs.append(tuple(parts))
        else:
            if stripped.startswith("-"):
                raise ValueError(f"invalid package name: {stripped}")
            specs.append((stripped,))

    if not specs and not allow_empty:
        raise ValueError("packages cannot be empty")
    return specs


def resolve_package_specs(
    specs: Sequence[tuple[str, ...]],
    probe_available: Callable[[str], bool],
) -> list[str]:
    resolved: list[str] = []
    for candidates in specs:
        if len(candidates) == 1:
            resolved.append(candidates[0])
            continue
        selected: str | None = None
        for candidate in candidates:
            if probe_available(candidate):
                selected = candidate
                break
        if selected is None:
            joined = "|".join(candidates)
            raise PackageCandidateNotFoundError(
                f"None of the fallback package candidates exist: {joined}"
            )
        resolved.append(selected)
    return resolved


def select_missing_ephemeral(
    ephemeral_packages: Sequence[str],
    permanent_packages: Sequence[str],
    is_installed: Callable[[str], bool],
) -> list[str]:
    permanent_set = set(permanent_packages)
    missing: list[str] = []
    seen: set[str] = set()
    for pkg in ephemeral_packages:
        if pkg in seen or pkg in permanent_set:
            continue
        seen.add(pkg)
        if not is_installed(pkg):
            missing.append(pkg)
    return missing
