import json
import os
from importlib.metadata import version

from nanolayer.utils.github import github_urlopen

ENV_REPO = "NANOLAYER_REPO"
OWN_REPO = "mamanakis/nanolayer"
UPSTREAM_LINEAGE: tuple[str, ...] = ("devcontainers-extra/nanolayer",)
OWN_PACKAGE = "nanolayer"


def resolve_own_repo() -> str:
    env_repo = os.environ.get(ENV_REPO, "").strip()
    if env_repo:
        return env_repo
    try:
        from nanolayer.utils.settings import DEFAULT_REPO, NanolayerSettings

        configured = NanolayerSettings().repo.strip()
        if configured and configured != DEFAULT_REPO:
            return configured
    except Exception:
        pass
    return OWN_REPO


def _resolve_package_version(package: str) -> str:
    return version(package)


def _get_latest_release(repo: str) -> str:
    with github_urlopen(
        f"https://api.github.com/repos/{repo}/releases/latest"
    ) as response:
        response_json = json.loads(response.read())
    return str(response_json.get("tag_name") or response_json["name"])


def _get_github_tags(repo: str) -> list[str]:
    with github_urlopen(f"https://api.github.com/repos/{repo}/tags") as response:
        return [tag["name"] for tag in json.loads(response.read())]


def resolve_own_package_version() -> str:
    return _resolve_package_version(OWN_PACKAGE)


def resolve_own_release_version() -> str:
    repo = resolve_own_repo()
    package_version = _resolve_package_version(OWN_PACKAGE)
    tags = _get_github_tags(repo)
    if f"v{package_version}" in tags:
        return f"v{package_version}"

    return _get_latest_release(repo)
