"""
Credit: adapted from https://stackoverflow.com/a/13045892
"""

import bz2
import gzip
import lzma
import zipfile
from pathlib import Path
from typing import Any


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


def get_compressed_file(filename: str | Path) -> CompressedFile | None:
    with open(filename, "rb") as f:
        start_of_file = f.read(1024)
        for cls in (ZIPFile, BZ2File, GZFile, XZFile):
            if cls.is_magic(start_of_file):
                return cls(filename)

        return None
