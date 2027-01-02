import gzip
import hashlib
import io
import os
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("pydantic")

from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller
from nanolayer.installers.gh_release.resolvers.asset_resolver import AssetResolver
from nanolayer.installers.gh_release.resolvers.release_resolver import ReleaseResolver
from nanolayer.installers.gh_release.utils import compressed_file as cf_mod
from nanolayer.installers.gh_release.utils.archive import Archive
from nanolayer.installers.gh_release.utils.compressed_file import (
    ZSTD_MAGIC,
    ZSTFile,
    get_compressed_file,
)


def test_archive_rejects_unsupported_format(tmp_path: Path) -> None:
    plain_file = tmp_path / "not-an-archive.bin"
    plain_file.write_bytes(b"plain binary payload")

    assert Archive.is_archive(str(plain_file)) is False
    with pytest.raises(ValueError, match="unsupported archive"):
        Archive(str(plain_file))


def _build_library_tar_gz(version_marker: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel_name, content, mode in (
            (
                "mytool/bin/mytool",
                f"#!/bin/sh\necho {version_marker}\n".encode("utf-8"),
                0o755,
            ),
            (
                "mytool/README.md",
                f"readme {version_marker}\n".encode("utf-8"),
                0o644,
            ),
        ):
            info = tarfile.TarInfo(name=rel_name)
            info.size = len(content)
            info.mode = mode
            tar.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def test_gh_release_force_overwrites_existing_binary_and_lib(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    probe_target = tmp_path / "_symlink_target"
    probe_link = tmp_path / "_symlink_probe"
    probe_target.write_text("ok", encoding="utf-8")
    try:
        os.symlink(probe_target, probe_link)
        probe_link.unlink()
        probe_target.unlink()
    except OSError:
        pytest.skip("Symbolic link privileges are not available in this environment")

    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr(
        ReleaseResolver,
        "resolve",
        classmethod(
            lambda cls, asked_version, repo, release_tag_regex=None, use_github_api=False, prerelease=False: "v1.0.0"
        ),
    )
    monkeypatch.setattr(
        AssetResolver,
        "resolve",
        classmethod(
            lambda cls, **kwargs: SimpleNamespace(
                name="mytool-linux-x86_64.tar.gz",
                browser_download_url="https://example.com/mytool-linux-x86_64.tar.gz",
            )
        ),
    )

    bin_dir = tmp_path / "bin"
    lib_dir = tmp_path / "lib"

    payload_v1 = _build_library_tar_gz("v1")
    monkeypatch.setattr(
        GHReleaseInstaller,
        "_get_asset",
        classmethod(lambda cls, url, headers=None: payload_v1),
    )

    GHReleaseInstaller.install(
        repo="example/mytool",
        binary_names=["mytool"],
        bin_location=bin_dir,
        lib_location=lib_dir,
    )
    assert "v1" in (bin_dir / "mytool").read_text(encoding="utf-8")

    with pytest.raises(
        GHReleaseInstaller.GHReleaseInstallerError, match="already exists"
    ):
        GHReleaseInstaller.install(
            repo="example/mytool",
            binary_names=["mytool"],
            bin_location=bin_dir,
            lib_location=lib_dir,
            force=False,
        )

    payload_v2 = _build_library_tar_gz("v2")
    monkeypatch.setattr(
        GHReleaseInstaller,
        "_get_asset",
        classmethod(lambda cls, url, headers=None: payload_v2),
    )

    GHReleaseInstaller.install(
        repo="example/mytool",
        binary_names=["mytool"],
        bin_location=bin_dir,
        lib_location=lib_dir,
        force=True,
    )
    assert "v2" in (bin_dir / "mytool").read_text(encoding="utf-8")


def test_gh_release_verifies_sha256_asset_digest_and_installs_zst_archives(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr(
        ReleaseResolver, "resolve", classmethod(lambda cls, **kw: "v1.0.0")
    )

    # Deterministic mock zstd framing so offline tests pass across Python 3.12-3.14.
    monkeypatch.setattr(cf_mod, "_stdlib_zstd", None)
    monkeypatch.setattr(
        cf_mod,
        "_decompress_zstd_bytes",
        lambda raw: raw[len(ZSTD_MAGIC) :],
    )

    raw_bin = b"#!/bin/sh\necho zst-bin\n"
    zst_bin_payload = ZSTD_MAGIC + raw_bin
    zst_bin_file = tmp_path / "tool.zst"
    zst_bin_file.write_bytes(zst_bin_payload)
    detected = get_compressed_file(zst_bin_file)
    assert isinstance(detected, ZSTFile)
    with detected:
        assert detected.accessor.read() == raw_bin
    assert Archive.is_archive(str(zst_bin_file)) is False

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w") as tf:
        script = b"#!/bin/sh\necho tar-zst-ok\n"
        info = tarfile.TarInfo(name="ztool")
        info.size = len(script)
        info.mode = 0o755
        tf.addfile(info, io.BytesIO(script))
    tar_zst_payload = ZSTD_MAGIC + tar_buf.getvalue()
    valid_digest = f"sha256:{hashlib.sha256(tar_zst_payload).hexdigest()}"

    bin_dir = tmp_path / "bin"
    lib_dir = tmp_path / "lib"

    monkeypatch.setattr(
        GHReleaseInstaller,
        "_get_asset",
        classmethod(lambda cls, url, headers=None: tar_zst_payload),
    )

    # Mismatched digest must fail closed before installing anything.
    monkeypatch.setattr(
        AssetResolver,
        "resolve",
        classmethod(
            lambda cls, **kw: SimpleNamespace(
                name="ztool-linux-x86_64.tar.zst",
                browser_download_url="https://example.com/ztool.tar.zst",
                digest="sha256:" + ("0" * 64),
            )
        ),
    )
    with pytest.raises(
        GHReleaseInstaller.GHReleaseInstallerError, match="SHA-256 digest mismatch"
    ):
        GHReleaseInstaller.install(
            repo="example/ztool",
            binary_names=["ztool"],
            bin_location=bin_dir,
            lib_location=lib_dir,
        )
    assert not (bin_dir / "ztool").exists()

    # Matching digest installs cleanly from the .tar.zst archive.
    monkeypatch.setattr(
        AssetResolver,
        "resolve",
        classmethod(
            lambda cls, **kw: SimpleNamespace(
                name="ztool-linux-x86_64.tar.zst",
                browser_download_url="https://example.com/ztool.tar.zst",
                digest=valid_digest,
            )
        ),
    )
    GHReleaseInstaller.install(
        repo="example/ztool",
        binary_names=["ztool"],
        bin_location=bin_dir,
        lib_location=lib_dir,
    )
    assert (bin_dir / "ztool").read_bytes() == b"#!/bin/sh\necho tar-zst-ok\n"


def test_gh_release_streams_asset_chunks_and_cleans_partial_file_on_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import nanolayer.installers.gh_release.gh_release_installer as gh_inst_mod

    payload = b"chunk-1-" * 16384 + b"end"
    monkeypatch.setattr(
        gh_inst_mod,
        "urlopen_with_retry",
        lambda req, **kw: io.BytesIO(payload),
    )

    target = tmp_path / "streamed.bin"
    GHReleaseInstaller._download_asset(
        "https://objects.githubusercontent.com/a", target
    )
    assert target.read_bytes() == payload

    class _BrokenStream:
        def __enter__(self) -> "_BrokenStream":
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def read(self, _size: int = -1) -> bytes:
            raise OSError("socket reset mid-stream")

    monkeypatch.setattr(
        gh_inst_mod, "urlopen_with_retry", lambda req, **kw: _BrokenStream()
    )
    broken_target = tmp_path / "broken.bin"
    with pytest.raises(OSError, match="socket reset mid-stream"):
        GHReleaseInstaller._download_asset(
            "https://objects.githubusercontent.com/b", broken_target
        )
    assert not broken_target.exists()


@pytest.mark.parametrize("corrupt", [False, True])
def test_compressed_release_upgrade_is_atomic(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, corrupt: bool
) -> None:
    if os.name == "nt":
        pytest.skip("POSIX executable permissions are required")
    monkeypatch.setattr("platform.system", lambda: "Linux")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    binary = bin_dir / "tool"
    binary.write_bytes(b"previous executable")
    binary.chmod(0o700)
    new_contents = b"replacement executable" * 4000
    gz = bytearray(gzip.compress(new_contents))
    if corrupt:
        gz[-8] ^= 1  # Bad CRC; the stream can fail after bytes have been written.

    monkeypatch.setattr(
        GHReleaseInstaller, "_resolve_release_and_asset",
        lambda **kwargs: ("v2", SimpleNamespace(
            name="tool.gz", browser_download_url="https://example.invalid/tool.gz", digest=None
        )),
    )

    def download(*, url: str, target: Path) -> None:
        target.write_bytes(gz)

    monkeypatch.setattr(GHReleaseInstaller, "_download_asset", download)

    def upgrade() -> None:
        GHReleaseInstaller.install(
            "example/tool", ["tool"], bin_location=bin_dir,
            lib_location=tmp_path / "lib", force=True,
        )

    if corrupt:
        with pytest.raises(gzip.BadGzipFile):
            upgrade()
        assert binary.read_bytes() == b"previous executable"
        assert binary.stat().st_mode & 0o777 == 0o700
    else:
        upgrade()
        assert binary.read_bytes() == new_contents
        assert binary.stat().st_mode & 0o777 == 0o755
    assert list(bin_dir.iterdir()) == [binary]
