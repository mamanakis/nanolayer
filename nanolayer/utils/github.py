import http.client
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path

from nanolayer.utils.http import DEFAULT_HTTP_TIMEOUT, urlopen_with_retry

logger = logging.getLogger(__name__)

GITHUB_TOKEN_ENV_VARS = ("GITHUB_TOKEN", "GH_TOKEN")
GITHUB_TOKEN_SECRET_PATHS = (
    "/run/secrets/GITHUB_TOKEN",
    "/run/secrets/GH_TOKEN",
    "/run/secrets/github_token",
)


def resolve_github_token() -> str | None:
    for env_name in GITHUB_TOKEN_ENV_VARS:
        value = os.environ.get(env_name, "").strip()
        if value:
            return value

    for secret_file in GITHUB_TOKEN_SECRET_PATHS:
        secret_path = Path(secret_file)
        try:
            if secret_path.is_file():
                value = secret_path.read_text(encoding="utf-8").strip()
                if value:
                    return value
        except OSError:
            continue

    return None


def get_github_headers(
    extra_headers: dict[str, str] | None = None,
    include_auth: bool = True,
) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "nanolayer",
    }
    if include_auth:
        token = resolve_github_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
    if extra_headers:
        headers.update(extra_headers)
    return headers


def github_urlopen(
    url: str,
    extra_headers: dict[str, str] | None = None,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> http.client.HTTPResponse:
    headers = get_github_headers(extra_headers, include_auth=True)
    if "Authorization" not in headers:
        logger.warning(
            "Unauthenticated GitHub request to %s; set GITHUB_TOKEN or GH_TOKEN to avoid API rate limits.",
            url,
        )
    request = urllib.request.Request(url=url, headers=headers)
    try:
        return urlopen_with_retry(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 401 and "Authorization" in headers:
            logger.warning(
                "GitHub token was rejected with HTTP 401 for %s; retrying unauthenticated.",
                url,
            )
            exc.close()
            fallback_headers = get_github_headers(extra_headers, include_auth=False)
            fallback_req = urllib.request.Request(url=url, headers=fallback_headers)
            return urlopen_with_retry(fallback_req, timeout=timeout)
        if exc.code in (403, 429):
            logger.warning(
                "GitHub HTTP %s for %s; ensure a valid GITHUB_TOKEN or GH_TOKEN is configured to avoid rate limiting.",
                exc.code,
                url,
            )
        raise
