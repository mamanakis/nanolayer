import bz2
import email.message
import gzip
import io
import json
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import pytest

from nanolayer.installers.gh_release.utils.archive import Archive
from nanolayer.installers.gh_release.utils.compressed_file import (
    BZ2File,
    GZFile,
    ZIPFile,
    get_compressed_file,
)
from nanolayer.utils import http as http_mod
from nanolayer.utils.http import DEFAULT_HTTP_TIMEOUT, urlopen_with_retry


class _DummyResponse:
    def __init__(self, body: bytes) -> None:
        self._stream = io.BytesIO(body)
        self.closed = False

    def read(self, size: int | None = -1) -> bytes:
        return self._stream.read(size)

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> "_DummyResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def _make_http_error(
    url: str, code: int, headers: dict[str, str] | None = None
) -> urllib.error.HTTPError:
    msg = email.message.Message()
    for key, value in (headers or {}).items():
        msg[key] = value
    return urllib.error.HTTPError(
        url=url, code=code, msg=f"HTTP {code}", hdrs=msg, fp=io.BytesIO(b"")
    )


def test_urlopen_with_retry_passes_timeout_and_rejects_non_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _fake_urlopen(req: Any, timeout: float | None = None) -> _DummyResponse:
        captured["req"] = req
        captured["timeout"] = timeout
        return _DummyResponse(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    with urlopen_with_retry("https://example.com/file") as resp:
        assert resp.read() == b"ok"
    assert captured["timeout"] == DEFAULT_HTTP_TIMEOUT

    with pytest.raises(ValueError, match="only http/https links are permitted"):
        urlopen_with_retry("file:///etc/passwd")


def test_urlopen_with_retry_retries_transient_errors_and_not_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0
    sleeps: list[float] = []

    def _fake_urlopen(req: Any, timeout: float | None = None) -> _DummyResponse:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise _make_http_error("https://example.com/a", 429, {"Retry-After": "0"})
        if attempts == 2:
            raise urllib.error.URLError("temporary dns failure")
        return _DummyResponse(b"recovered")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr(http_mod.time, "sleep", sleeps.append)

    with urlopen_with_retry(
        "https://example.com/a", max_retries=3, backoff_seconds=0.1
    ) as resp:
        assert resp.read() == b"recovered"
    assert attempts == 3
    assert len(sleeps) == 2

    not_found_attempts = 0

    def _fake_404(req: Any, timeout: float | None = None) -> _DummyResponse:
        nonlocal not_found_attempts
        not_found_attempts += 1
        raise _make_http_error("https://example.com/missing", 404)

    monkeypatch.setattr(urllib.request, "urlopen", _fake_404)
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urlopen_with_retry("https://example.com/missing", max_retries=3)
    assert exc_info.value.code == 404
    assert not_found_attempts == 1


def test_urlopen_with_retry_retries_403_only_with_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secondary_attempts = 0
    sleeps: list[float] = []

    def _fake_secondary_rate_limit(
        req: Any, timeout: float | None = None
    ) -> _DummyResponse:
        nonlocal secondary_attempts
        secondary_attempts += 1
        if secondary_attempts == 1:
            raise _make_http_error(
                "https://api.github.com/repos/org/repo/releases",
                403,
                {"Retry-After": "0"},
            )
        return _DummyResponse(b"ok-after-403")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_secondary_rate_limit)
    monkeypatch.setattr(http_mod.time, "sleep", sleeps.append)

    with urlopen_with_retry(
        "https://api.github.com/repos/org/repo/releases",
        max_retries=2,
        backoff_seconds=0.1,
    ) as resp:
        assert resp.read() == b"ok-after-403"
    assert secondary_attempts == 2
    assert len(sleeps) == 1

    plain_403_attempts = 0

    def _fake_plain_403(req: Any, timeout: float | None = None) -> _DummyResponse:
        nonlocal plain_403_attempts
        plain_403_attempts += 1
        raise _make_http_error("https://api.github.com/repos/org/private", 403)

    monkeypatch.setattr(urllib.request, "urlopen", _fake_plain_403)
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urlopen_with_retry("https://api.github.com/repos/org/private", max_retries=2)
    assert exc_info.value.code == 403
    assert plain_403_attempts == 1


def test_retry_delay_parses_http_date_and_caps_duration() -> None:
    import email.utils
    from datetime import datetime, timedelta, timezone

    future_date = email.utils.format_datetime(
        datetime.now(timezone.utc) + timedelta(seconds=60), usegmt=True
    )
    future_err = _make_http_error(
        "https://api.github.com/rate_limit", 429, {"Retry-After": future_date}
    )
    assert http_mod._retry_delay(0, 0.5, future_err) == http_mod.MAX_RETRY_AFTER_SECONDS
    future_err.close()

    past_date = email.utils.format_datetime(
        datetime.now(timezone.utc) - timedelta(seconds=5), usegmt=True
    )
    past_err = _make_http_error(
        "https://api.github.com/rate_limit", 429, {"Retry-After": past_date}
    )
    assert http_mod._retry_delay(2, 0.5, past_err) == 0.0
    past_err.close()


def test_archive_extract_blocks_zip_slip_and_extracts_safe_archives(
    tmp_path: Path,
) -> None:
    unsafe_zip = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe_zip, "w") as zf:
        zf.writestr("../escape.txt", "bad")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    with Archive(str(unsafe_zip)) as archive:
        assert isinstance(archive, Archive)
        with pytest.raises(ValueError, match="Unsafe zip archive member path"):
            archive.extractall(str(out_dir))
        with pytest.raises(ValueError, match="Unsafe zip archive member path"):
            archive.extract("../escape.txt", str(out_dir))

    safe_zip = tmp_path / "safe.zip"
    with zipfile.ZipFile(safe_zip, "w") as zf:
        zf.writestr("bin/tool", "#!/bin/sh\necho ok\n")

    safe_out = tmp_path / "safe_out"
    safe_out.mkdir()
    with Archive(str(safe_zip)) as archive:
        archive.extractall(str(safe_out))
    assert (safe_out / "bin" / "tool").is_file()

    safe_tar = tmp_path / "safe.tar.gz"
    with tarfile.open(safe_tar, "w:gz") as tf:
        payload = b"hello tar"
        info = tarfile.TarInfo(name="dir/file.txt")
        info.size = len(payload)
        tf.addfile(info, io.BytesIO(payload))

    tar_out = tmp_path / "tar_out"
    tar_out.mkdir()
    with Archive(str(safe_tar)) as archive:
        archive.extractall(str(tar_out))
    assert (tar_out / "dir" / "file.txt").read_bytes() == b"hello tar"


def test_compressed_file_magic_detection(tmp_path: Path) -> None:
    gz_path = tmp_path / "sample.gz"
    gz_path.write_bytes(gzip.compress(b"gzip-payload"))
    cf_gz = get_compressed_file(gz_path)
    assert isinstance(cf_gz, GZFile)
    with cf_gz:
        assert cf_gz.accessor.read() == b"gzip-payload"

    bz2_path = tmp_path / "sample.bz2"
    bz2_path.write_bytes(bz2.compress(b"bz2-payload"))
    cf_bz2 = get_compressed_file(bz2_path)
    assert isinstance(cf_bz2, BZ2File)
    with cf_bz2:
        assert cf_bz2.accessor.read() == b"bz2-payload"

    zip_path = tmp_path / "sample.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("a.txt", "zip-payload")
    cf_zip = get_compressed_file(zip_path)
    assert isinstance(cf_zip, ZIPFile)
    with cf_zip:
        assert cf_zip.file_type == "zip"

    plain_path = tmp_path / "plain.bin"
    plain_path.write_bytes(b"\x7fELFnot-compressed")
    assert get_compressed_file(plain_path) is None


def test_oci_registry_only_refreshes_token_on_401_and_closes_responses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("pydantic")
    from nanolayer.utils import oci_registry as oci_mod
    from nanolayer.utils.oci_registry import OCIRegistry

    def _fail_404(req: Any, **kwargs: Any) -> _DummyResponse:
        raise _make_http_error(req.full_url, 404)

    monkeypatch.setattr(oci_mod, "urlopen_with_retry", _fail_404)
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        OCIRegistry._attempt_request("https://ghcr.io/v2/org/repo/manifests/latest")
    assert exc_info.value.code == 404

    responses: list[_DummyResponse] = []
    call_count = 0

    def _auth_flow(req_or_url: Any, **kwargs: Any) -> _DummyResponse:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise _make_http_error(
                req_or_url.full_url,
                401,
                {
                    "WWW-Authenticate": (
                        'Bearer realm="https://ghcr.io/token",'
                        'service="ghcr.io",'
                        'scope="repository:org/repo:pull"'
                    )
                },
            )
        if call_count == 2:
            resp = _DummyResponse(json.dumps({"token": "tok123"}).encode())
            responses.append(resp)
            return resp
        assert req_or_url.get_header("Authorization") == "Bearer tok123"
        resp = _DummyResponse(json.dumps({"layers": []}).encode())
        responses.append(resp)
        return resp

    monkeypatch.setattr(oci_mod, "urlopen_with_retry", _auth_flow)
    accept_before = dict(OCIRegistry.ACCEPT_HEADER)
    manifest = OCIRegistry.get_manifest("ghcr.io/org/repo:latest")
    assert manifest == {"layers": []}
    assert OCIRegistry.ACCEPT_HEADER == accept_before
    assert len(responses) == 2
    assert all(r.closed for r in responses)


def test_oci_registry_supports_digest_refs_and_reordered_bearer_params(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("pydantic")
    import hashlib

    from nanolayer.utils import oci_registry as oci_mod
    from nanolayer.utils.oci_registry import OCIRegistry

    challenge = OCIRegistry._parse_www_authenticate(
        {
            "WWW-Authenticate": (
                'Bearer scope="repository:devcontainers/features/go:pull", '
                'charset="UTF-8", service="ghcr.io", '
                'realm="https://ghcr.io/token"'
            )
        }
    )
    assert challenge.realm == "https://ghcr.io/token"
    assert challenge.service == "ghcr.io"
    assert challenge.scope == "repository:devcontainers/features/go:pull"

    minimal_challenge = OCIRegistry._parse_www_authenticate(
        'WWW-Authenticate: Bearer realm="https://registry.example.io/auth"'
    )
    assert minimal_challenge.realm == "https://registry.example.io/auth"
    assert minimal_challenge.service == ""
    assert minimal_challenge.scope == ""

    manifest_bytes = json.dumps({"layers": [{"digest": "sha256:abc"}]}).encode("utf-8")
    digest = f"sha256:{hashlib.sha256(manifest_bytes).hexdigest()}"
    ref = f"ghcr.io/devcontainers/features/go:1.2.0@{digest}"

    parsed = OCIRegistry.parse_oci(ref)
    assert parsed.registry == "ghcr.io"
    assert parsed.path == "devcontainers/features/go"
    assert parsed.version == digest

    monkeypatch.setattr(
        oci_mod.OCIRegistry,
        "_attempt_request",
        staticmethod(lambda url, headers=None: _DummyResponse(manifest_bytes)),
    )
    assert OCIRegistry.get_manifest(ref) == {"layers": [{"digest": "sha256:abc"}]}

    bad_ref = "ghcr.io/devcontainers/features/go@sha256:" + ("0" * 64)
    with pytest.raises(OCIRegistry.HashException, match="manifest digest"):
        OCIRegistry.get_manifest(bad_ref)


def test_http_env_overrides_and_oci_index_and_ghcr_token_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("pydantic")
    import hashlib

    from nanolayer.utils import github as gh_mod
    from nanolayer.utils import oci_registry as oci_mod
    from nanolayer.utils.linux_information_desk import LinuxInformationDesk
    from nanolayer.utils.oci_registry import OCIRegistry

    monkeypatch.setenv("NANOLAYER_HTTP_TIMEOUT", "47.5")
    monkeypatch.setenv("NANOLAYER_HTTP_RETRIES", "1")
    seen_timeouts: list[float | None] = []

    def _flaky_urlopen(req: Any, timeout: float | None = None) -> _DummyResponse:
        seen_timeouts.append(timeout)
        if len(seen_timeouts) == 1:
            raise urllib.error.URLError("transient network blip")
        return _DummyResponse(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", _flaky_urlopen)
    monkeypatch.setattr(http_mod.time, "sleep", lambda _s: None)
    with urlopen_with_retry("https://example.com/item") as resp:
        assert resp.read() == b"ok"
    assert seen_timeouts == [47.5, 47.5]

    monkeypatch.setattr(gh_mod, "resolve_github_token", lambda: "ghp_expired")
    monkeypatch.setattr(oci_mod, "resolve_github_token", lambda: "ghp_expired")
    token_auth_headers: list[str | None] = []

    def _token_urlopen(req_or_url: Any, **kwargs: Any) -> _DummyResponse:
        if isinstance(req_or_url, urllib.request.Request):
            token_auth_headers.append(req_or_url.get_header("Authorization"))
            raise _make_http_error(req_or_url.full_url, 401)
        token_auth_headers.append(None)
        return _DummyResponse(json.dumps({"token": "anon-tok"}).encode("utf-8"))

    monkeypatch.setattr(oci_mod, "urlopen_with_retry", _token_urlopen)
    tok = OCIRegistry._generate_token(
        'WWW-Authenticate: Bearer realm="https://ghcr.io/token",service="ghcr.io"'
    )
    assert tok == "anon-tok"
    assert len(token_auth_headers) == 2
    assert token_auth_headers[0] is not None and token_auth_headers[0].startswith(
        "Basic "
    )
    assert token_auth_headers[1] is None

    monkeypatch.setattr(
        LinuxInformationDesk,
        "get_architecture",
        classmethod(lambda cls: LinuxInformationDesk.Architecture.ARM64),
    )
    blob_bytes = b"streamed-layer-payload"
    blob_digest = f"sha256:{hashlib.sha256(blob_bytes).hexdigest()}"
    child_manifest = json.dumps(
        {
            "layers": [
                {"mediaType": "application/vnd.in-toto+json", "digest": "sha256:att"},
                {
                    "mediaType": "application/vnd.devcontainers.layer.v1+tar",
                    "digest": blob_digest,
                },
            ]
        }
    ).encode("utf-8")
    child_digest = f"sha256:{hashlib.sha256(child_manifest).hexdigest()}"
    index_manifest = json.dumps(
        {
            "manifests": [
                {
                    "digest": "sha256:" + ("1" * 64),
                    "annotations": {
                        "vnd.docker.reference.type": "attestation-manifest"
                    },
                    "platform": {"os": "unknown", "architecture": "unknown"},
                },
                {
                    "digest": "sha256:" + ("2" * 64),
                    "platform": {"os": "linux", "architecture": "amd64"},
                },
                {
                    "digest": child_digest,
                    "platform": {"os": "linux", "architecture": "arm64"},
                },
            ]
        }
    ).encode("utf-8")

    def _index_and_blob_request(
        url: str, headers: dict[str, str] | None = None
    ) -> io.BytesIO:
        if url.endswith("/manifests/latest"):
            return io.BytesIO(index_manifest)
        if url.endswith(f"/manifests/{child_digest}"):
            return io.BytesIO(child_manifest)
        if url.endswith(f"/blobs/{blob_digest}"):
            return io.BytesIO(blob_bytes)
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr(
        OCIRegistry, "_attempt_request", staticmethod(_index_and_blob_request)
    )
    out_blob = tmp_path / "layer.tgz"
    OCIRegistry.download_layer(
        "ghcr.io/org/feature:latest", layer_num=0, output_file=out_blob
    )
    assert out_blob.read_bytes() == blob_bytes


def test_oci_registry_extract_layer_fallback_without_tar_filter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("pydantic")
    import warnings

    from nanolayer.utils.oci_registry import OCIRegistry

    valid_tgz = tmp_path / "feature.tgz"
    install_bytes = b"#!/bin/sh\necho ok\n"
    with tarfile.open(valid_tgz, "w:gz") as tf:
        root_info = tarfile.TarInfo(name="./")
        root_info.type = tarfile.DIRTYPE
        root_info.mode = 0o755
        tf.addfile(root_info)

        script_info = tarfile.TarInfo(name="./install.sh")
        script_info.size = len(install_bytes)
        script_info.mode = 0o4755
        tf.addfile(script_info, io.BytesIO(install_bytes))

    def _fake_download_layer(
        oci_input: str, layer_num: int, output_file: str | Path, *,
        layer_digest: str | None = None,
    ) -> None:
        del oci_input, layer_num
        Path(output_file).write_bytes(valid_tgz.read_bytes())

    monkeypatch.setattr(
        OCIRegistry, "download_layer", staticmethod(_fake_download_layer)
    )
    monkeypatch.delattr(tarfile, "tar_filter", raising=False)

    out_dir = tmp_path / "extracted"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        OCIRegistry.download_and_extract_layer(
            "ghcr.io/org/feature:1", out_dir, layer_num=0
        )
    assert (out_dir / "install.sh").read_bytes() == install_bytes

    def _assert_rejected(info: tarfile.TarInfo, match: str) -> None:
        bad_tgz = tmp_path / "bad.tgz"
        with tarfile.open(bad_tgz, "w:gz") as tf:
            tf.addfile(info, io.BytesIO(b"x") if info.isfile() else None)
        dest = tmp_path / "bad_out"
        dest.mkdir(exist_ok=True)
        with (
            tarfile.open(bad_tgz, "r:gz") as tf,
            pytest.raises(ValueError, match=match),
        ):
            OCIRegistry._extract_tar_safely(tf, dest)

    traversal = tarfile.TarInfo(name="../escape.txt")
    traversal.size = 1
    _assert_rejected(traversal, "Unsafe tar archive member path")

    abs_member = tarfile.TarInfo(name="/etc/passwd")
    abs_member.size = 1
    _assert_rejected(abs_member, "Unsafe tar archive member path")

    fifo_member = tarfile.TarInfo(name="dev/pipe")
    fifo_member.type = tarfile.FIFOTYPE
    _assert_rejected(fifo_member, "Unsupported special tar member")

    sym_member = tarfile.TarInfo(name="sub/escape_link")
    sym_member.type = tarfile.SYMTYPE
    sym_member.linkname = "../../outside"
    _assert_rejected(sym_member, "Unsafe tar symlink target")


def test_urlopen_with_retry_handles_rate_limit_403_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0
    sleeps: list[float] = []

    def _rate_limited_403(req: Any, timeout: float | None = None) -> _DummyResponse:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise _make_http_error(
                "https://api.github.com/repos/x/y",
                403,
                {"X-RateLimit-Remaining": "0", "Retry-After": "0.25"},
            )
        return _DummyResponse(b"ok-after-403")

    monkeypatch.setattr(urllib.request, "urlopen", _rate_limited_403)
    monkeypatch.setattr(http_mod.time, "sleep", sleeps.append)

    with urlopen_with_retry("https://api.github.com/repos/x/y", max_retries=2) as resp:
        assert resp.read() == b"ok-after-403"
    assert attempts == 2
    assert sleeps == [0.25]

    perm_attempts = 0

    def _permission_403(req: Any, timeout: float | None = None) -> _DummyResponse:
        nonlocal perm_attempts
        perm_attempts += 1
        raise _make_http_error(
            "https://api.github.com/repos/x/private",
            403,
            {"X-RateLimit-Remaining": "59"},
        )

    monkeypatch.setattr(urllib.request, "urlopen", _permission_403)
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urlopen_with_retry("https://api.github.com/repos/x/private", max_retries=2)
    assert exc_info.value.code == 403
    exc_info.value.close()
    assert perm_attempts == 1


def test_invoker_preserves_stderr_in_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    from nanolayer.utils.invoker import Invoker

    monkeypatch.setattr(Invoker, "check_root_privileges", staticmethod(lambda: None))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0],
            100,
            stdout="",
            stderr="E: Unable to locate package neofetch\n",
        ),
    )

    with pytest.raises(Invoker.InvokerException) as exc_info:
        Invoker.invoke("apt-get install -y neofetch")

    assert "Return Code: 100" in str(exc_info.value)
    assert "E: Unable to locate package neofetch" in str(exc_info.value)
    assert exc_info.value.stderr == "E: Unable to locate package neofetch"


def test_gh_release_installer_unlinks_temp_archive_before_completing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("pydantic")
    import platform
    import tempfile
    from types import SimpleNamespace

    from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller
    from nanolayer.installers.gh_release.resolvers.asset_resolver import AssetResolver
    from nanolayer.installers.gh_release.resolvers.release_resolver import (
        ReleaseResolver,
    )

    archive_bytes = io.BytesIO()
    with tarfile.open(fileobj=archive_bytes, mode="w:gz") as tf:
        for rel_path, content in (
            ("bin/mytool", b"#!/bin/sh\necho hi\n"),
            ("share/extra.txt", b"library data\n"),
        ):
            info = tarfile.TarInfo(name=rel_path)
            info.size = len(content)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(content))

    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        ReleaseResolver, "resolve", classmethod(lambda *a, **k: "v1.0.0")
    )
    monkeypatch.setattr(
        AssetResolver,
        "resolve",
        classmethod(
            lambda *a, **k: SimpleNamespace(
                name="mytool-linux-amd64.tar.gz",
                browser_download_url="https://example.com/mytool.tar.gz",
            )
        ),
    )
    monkeypatch.setattr(
        GHReleaseInstaller,
        "_open_asset_stream",
        classmethod(
            lambda cls, url, headers=None: _DummyResponse(archive_bytes.getvalue())
        ),
    )

    observed_temp_asset_during_chmod: list[bool] = []
    orig_chmod = GHReleaseInstaller._recursive_chmod

    def _spy_chmod(cls: Any, dir_location: str | Path, permissions: str) -> None:
        observed_temp_asset_during_chmod.append(
            any(p.name == "temp_asset" for p in tmp_path.rglob("temp_asset"))
        )
        orig_chmod(dir_location, permissions)

    monkeypatch.setattr(
        GHReleaseInstaller, "_recursive_chmod", classmethod(_spy_chmod)
    )
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("TEMP", str(tmp_path))
    monkeypatch.setenv("TMP", str(tmp_path))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    bin_dir = tmp_path / "bin"
    lib_dir = tmp_path / "lib"
    symlink_created: list[tuple[Path, Path]] = []
    monkeypatch.setattr(
        "os.symlink", lambda src, dst: symlink_created.append((Path(src), Path(dst)))
    )

    GHReleaseInstaller.install(
        repo="example/mytool",
        binary_names=["mytool"],
        bin_location=bin_dir,
        lib_location=lib_dir,
    )

    assert observed_temp_asset_during_chmod == [False]
    assert (lib_dir / "mytool" / "bin" / "mytool").is_file()
    assert symlink_created == [
        (lib_dir / "mytool" / "bin" / "mytool", bin_dir / "mytool")
    ]
