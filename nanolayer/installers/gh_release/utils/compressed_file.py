"""
Credit: adapted from https://stackoverflow.com/a/13045892
"""

import bz2
import gzip
import importlib
import io
import lzma
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

try:
    from compression import zstd as _stdlib_zstd
except ImportError:
    _stdlib_zstd = None

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


def _decompress_zstd_bytes(raw_bytes: bytes) -> bytes:
    if _stdlib_zstd is not None:
        return bytes(_stdlib_zstd.decompress(raw_bytes))

    for mod_name in ("backports.zstd", "zstandard"):
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            continue
        if hasattr(mod, "decompress"):
            return bytes(mod.decompress(raw_bytes))
        if hasattr(mod, "ZstdDecompressor"):
            decompressor = mod.ZstdDecompressor()
            with decompressor.stream_reader(io.BytesIO(raw_bytes)) as reader:
                return bytes(reader.read())

    zstd_bin = shutil.which("zstd")
    if zstd_bin is not None:
        proc = subprocess.run(
            [zstd_bin, "-dc"],
            input=raw_bytes,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise ValueError(f"zstd decompression failed: {stderr or proc.returncode}")
        return proc.stdout

    raise ZSTFile.BackendUnavailableError(
        "Zstandard (.zst) decompression requires Python 3.14+, the 'zstandard' "
        "package, or the 'zstd' CLI in PATH."
    )


class CompressedFile:
    magic: bytes | None = None
    file_type: str | None = None
    mime_type: str | None = None
    proper_extension: str | None = None

    def __init__(self, f: str | Path) -> None:
        self.f = f
        self.accessor: Any = self.open()

    @classmethod
    def is_magic(cls, data: bytes) -> bool:
        return cls.magic is not None and data.startswith(cls.magic)

    def open(self) -> Any:
        return None

    def close(self) -> None:
        if self.accessor is not None:
            self.accessor.close()

    def __enter__(self) -> "CompressedFile":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


class ZIPFile(CompressedFile):
    magic = b"\x50\x4b\x03\x04"
    file_type = "zip"
    mime_type = "compressed/zip"

    def open(self) -> zipfile.ZipFile:
        return zipfile.ZipFile(self.f)


class BZ2File(CompressedFile):
    magic = b"\x42\x5a\x68"
    file_type = "bz2"
    mime_type = "compressed/bz2"

    def open(self) -> bz2.BZ2File:
        return bz2.BZ2File(self.f)


class GZFile(CompressedFile):
    magic = b"\x1f\x8b\x08"
    file_type = "gz"
    mime_type = "compressed/gz"

    def open(self) -> gzip.GzipFile:
        return gzip.GzipFile(self.f)


class XZFile(CompressedFile):
    magic = b"\xfd7zXZ\x00"
    file_type = "xz"
    mime_type = "compressed/xz"

    def open(self) -> lzma.LZMAFile:
        return lzma.LZMAFile(self.f)


class ZSTFile(CompressedFile):
    class BackendUnavailableError(RuntimeError):
        """Raised when no Zstandard decompression backend is available."""

    magic = ZSTD_MAGIC
    file_type = "zst"
    mime_type = "compressed/zst"

    def open(self) -> io.BytesIO:
        raw_bytes = Path(self.f).read_bytes()
        return io.BytesIO(_decompress_zstd_bytes(raw_bytes))


def get_compressed_file(filename: str | Path) -> CompressedFile | None:
    with open(filename, "rb") as f:
        start_of_file = f.read(1024)
        for cls in (ZIPFile, BZ2File, GZFile, XZFile, ZSTFile):
            if cls.is_magic(start_of_file):
                return cls(filename)

        return None
