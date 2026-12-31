import datetime
import email.utils
import http.client
import logging
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

DEFAULT_HTTP_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def _is_rate_limit_403(exc: urllib.error.HTTPError) -> bool:
    if exc.code != 403 or exc.headers is None:
        return False
    if exc.headers.get("Retry-After") is not None:
        return True
    return exc.headers.get("X-RateLimit-Remaining") == "0"


def _parse_retry_after(value: str) -> float | None:
    try:
        parsed = float(value)
        if parsed >= 0:
            return parsed
    except ValueError:
        try:
            dt = email.utils.parsedate_to_datetime(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return max(0.0, dt.timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return None
    return None


def _retry_delay(
    attempt: int,
    backoff_seconds: float,
    exc: Exception | None = None,
) -> float:
    if isinstance(exc, urllib.error.HTTPError) and exc.headers is not None:
        retry_after = exc.headers.get("Retry-After")
        if retry_after is not None:
            parsed = _parse_retry_after(retry_after)
            if parsed is not None:
                return min(parsed, MAX_RETRY_AFTER_SECONDS)
        if exc.headers.get("X-RateLimit-Remaining") == "0":
            reset_raw = exc.headers.get("X-RateLimit-Reset")
            if reset_raw is not None:
                try:
                    wait = max(0.0, float(reset_raw) - time.time())
                    return min(wait, MAX_RETRY_AFTER_SECONDS)
                except ValueError:
                    pass
    return backoff_seconds * (2**attempt)


def urlopen_with_retry(
    url_or_request: str | urllib.request.Request,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
) -> http.client.HTTPResponse:
    url = (
        url_or_request.full_url
        if isinstance(url_or_request, urllib.request.Request)
        else url_or_request
    )
    if not url.startswith(("http://", "https://")):
        raise ValueError("only http/https links are permitted")

    for attempt in range(max_retries + 1):
        try:
            return urllib.request.urlopen(url_or_request, timeout=timeout)  # nosec
        except urllib.error.HTTPError as exc:
            retryable = exc.code in RETRYABLE_STATUS_CODES or _is_rate_limit_403(exc)
            if not retryable or attempt == max_retries:
                raise
            delay = _retry_delay(attempt, backoff_seconds, exc)
            exc.close()
            logger.warning(
                "HTTP %s from %s (attempt %d/%d); retrying in %.2fs",
                exc.code,
                url,
                attempt + 1,
                max_retries + 1,
                delay,
            )
            time.sleep(delay)
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ) as exc:
            if attempt == max_retries:
                raise
            delay = _retry_delay(attempt, backoff_seconds)
            logger.warning(
                "Network error for %s (%s, attempt %d/%d); retrying in %.2fs",
                url,
                exc,
                attempt + 1,
                max_retries + 1,
                delay,
            )
            time.sleep(delay)

    raise AssertionError("unreachable")
