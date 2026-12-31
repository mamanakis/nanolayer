import email.utils
import http.client
import logging
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

DEFAULT_HTTP_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def resolve_http_timeout() -> float:
    raw = os.environ.get("NANOLAYER_HTTP_TIMEOUT", "").strip()
    if raw:
        try:
            parsed = float(raw)
            if math.isfinite(parsed) and parsed > 0:
                return parsed
        except ValueError:
            pass
    return DEFAULT_HTTP_TIMEOUT


def resolve_http_retries() -> int:
    raw = os.environ.get("NANOLAYER_HTTP_RETRIES", "").strip()
    if raw:
        try:
            parsed = int(raw)
            if parsed >= 0:
                return parsed
        except ValueError:
            pass
    return DEFAULT_MAX_RETRIES


def _is_rate_limit_403(exc: urllib.error.HTTPError) -> bool:
    if exc.code != 403 or exc.headers is None:
        return False
    if exc.headers.get("Retry-After") is not None:
        return True
    return exc.headers.get("X-RateLimit-Remaining") == "0"


def _is_retryable_http_error(exc: urllib.error.HTTPError) -> bool:
    return exc.code in RETRYABLE_STATUS_CODES or _is_rate_limit_403(exc)


def _retry_delay(
    attempt: int,
    backoff_seconds: float,
    exc: Exception | None = None,
) -> float:
    if isinstance(exc, urllib.error.HTTPError) and exc.headers is not None:
        retry_after = exc.headers.get("Retry-After")
        if retry_after is not None:
            try:
                parsed = float(retry_after)
                if math.isfinite(parsed) and parsed >= 0:
                    return min(parsed, MAX_RETRY_AFTER_SECONDS)
            except ValueError:
                try:
                    dt = email.utils.parsedate_to_datetime(retry_after)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    delta = (dt - datetime.now(timezone.utc)).total_seconds()
                    return min(max(delta, 0.0), MAX_RETRY_AFTER_SECONDS)
                except (TypeError, ValueError, OverflowError):
                    pass
        if exc.headers.get("X-RateLimit-Remaining") == "0":
            reset_raw = exc.headers.get("X-RateLimit-Reset")
            if reset_raw is not None:
                try:
                    parsed_reset = float(reset_raw)
                    if math.isfinite(parsed_reset):
                        wait = max(0.0, parsed_reset - time.time())
                        return min(wait, MAX_RETRY_AFTER_SECONDS)
                except ValueError:
                    pass
    return backoff_seconds * (2**attempt)


def _validate_http_url(url: str) -> None:
    if not url.startswith(("http://", "https://")):
        raise ValueError("only http/https links are permitted")
    parsed = urllib.parse.urlsplit(url)
    hostname = parsed.hostname
    if not hostname:
        raise ValueError(f"invalid URL {url!r}: missing hostname")
    if hostname.startswith(".") or ".." in hostname:
        raise ValueError(f"invalid URL {url!r}: malformed hostname {hostname!r}")
    try:
        hostname.encode("idna")
    except UnicodeError as exc:
        raise ValueError(
            f"invalid URL {url!r}: invalid hostname {hostname!r} ({exc})"
        ) from exc


def urlopen_with_retry(
    url_or_request: str | urllib.request.Request,
    *,
    timeout: float | None = None,
    max_retries: int | None = None,
    backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
) -> http.client.HTTPResponse:
    effective_timeout = resolve_http_timeout() if timeout is None else timeout
    effective_retries = resolve_http_retries() if max_retries is None else max_retries
    url = (
        url_or_request.full_url
        if isinstance(url_or_request, urllib.request.Request)
        else url_or_request
    )
    _validate_http_url(url)

    for attempt in range(effective_retries + 1):
        try:
            return urllib.request.urlopen(  # nosec
                url_or_request, timeout=effective_timeout
            )
        except UnicodeError as exc:
            raise ValueError(
                f"invalid URL or redirect target for {url!r}: {exc}"
            ) from exc
        except urllib.error.HTTPError as exc:
            if not _is_retryable_http_error(exc) or attempt == effective_retries:
                raise
            delay = _retry_delay(attempt, backoff_seconds, exc)
            exc.close()
            logger.warning(
                "HTTP %s from %s (attempt %d/%d); retrying in %.2fs",
                exc.code,
                url,
                attempt + 1,
                effective_retries + 1,
                delay,
            )
            time.sleep(delay)
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ) as exc:
            if attempt == effective_retries:
                raise
            delay = _retry_delay(attempt, backoff_seconds)
            logger.warning(
                "Network error for %s (%s, attempt %d/%d); retrying in %.2fs",
                url,
                exc,
                attempt + 1,
                effective_retries + 1,
                delay,
            )
            time.sleep(delay)

    raise AssertionError("unreachable")
