import urllib.request
from unittest.mock import MagicMock

import pytest

import nanolayer.utils.http as http_mod
from nanolayer.utils.http import urlopen_with_retry


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://.example.com/resource",
        "https://example..com/resource",
        "https:///resource",
        "ftp://example.com/resource",
    ],
)
def test_urlopen_with_retry_rejects_malformed_urls(
    monkeypatch: pytest.MonkeyPatch, bad_url: str
) -> None:
    called = False

    def fail_if_called(*_args: object, **_kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("urlopen should not be called for invalid URLs")

    monkeypatch.setattr(urllib.request, "urlopen", fail_if_called)

    with pytest.raises(ValueError):
        urlopen_with_retry(bad_url)

    assert called is False


def test_urlopen_with_retry_wraps_idna_unicode_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_idna(*_args: object, **_kwargs: object) -> object:
        raise UnicodeEncodeError("idna", ".bad", 0, 1, "label empty")

    monkeypatch.setattr(urllib.request, "urlopen", raise_idna)

    with pytest.raises(ValueError, match="invalid URL or redirect target"):
        urlopen_with_retry("https://example.com/redirect")


def test_urlopen_with_retry_allows_valid_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_resp = MagicMock()
    monkeypatch.setattr(http_mod.urllib.request, "urlopen", lambda *_a, **_kw: fake_resp)

    assert urlopen_with_retry("https://api.github.com/rate_limit") is fake_resp
