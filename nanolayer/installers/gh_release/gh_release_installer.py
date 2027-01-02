import hashlib
import hmac
import http.client
import logging
import os
import platform
import shutil
import tempfile
import urllib.parse
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nanolayer.installers.gh_release.resolvers.asset_resolver import AssetResolver
from nanolayer.installers.gh_release.resolvers.binary_resolver import BinaryResolver
from nanolayer.installers.gh_release.resolvers.release_resolver import ReleaseResolver
from nanolayer.installers.gh_release.utils.archive import Archive
from nanolayer.utils.github import github_urlopen
from nanolayer.utils.http import urlopen_with_retry
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

logger = logging.getLogger(__name__)


class GHReleaseInstaller:
    DEFAULT_BIN_LOCATION = "/usr/local/bin"
    DEFAULT_LIB_LOCATION = "/usr/local/lib"

    BIN_PERMISSIONS = "755"

    SUPPORTED_ARCH = (
        LinuxInformationDesk.Architecture.ARM64.value,
        LinuxInformationDesk.Architecture.x86_64.value,
    )

    class GHReleaseInstallerError(Exception):
        pass

    @dataclass(frozen=True)
    class ResolutionResult:
        repo: str
        binary_names: tuple[str, ...]
        tag: str
        asset_name: str
        browser_download_url: str
        size: int
        digest: str | None = None

        def to_dict(self) -> dict[str, Any]:
            return {
                "repo": self.repo,
                "binary_names": list(self.binary_names),
                "tag": self.tag,
                "asset_name": self.asset_name,
                "browser_download_url": self.browser_download_url,
                "size": self.size,
                "digest": self.digest,
            }

    @classmethod
    def _open_asset_stream(
        cls, url: str, headers: dict[str, str] | None = None
    ) -> http.client.HTTPResponse:
        if not url.startswith(("http://", "https://")):
            raise ValueError("only http/https links are permitted")

        req_headers = dict(headers) if headers is not None else {}
        hostname = (urllib.parse.urlparse(url).hostname or "").lower()

        if hostname == "api.github.com":
            req_headers.setdefault("Accept", "application/octet-stream")
            return github_urlopen(url, extra_headers=req_headers)

        req_headers.setdefault("User-Agent", "nanolayer")
        request = urllib.request.Request(url=url, headers=req_headers)
        return urlopen_with_retry(request)

    @classmethod
    def _get_asset(cls, url: str, headers: dict[str, str] | None = None) -> bytes:
        with cls._open_asset_stream(url, headers=headers) as response:
            return response.read()

    @staticmethod
    def _iter_response_chunks(
        response: Any, chunk_size: int = 65536
    ) -> Iterator[bytes]:
        try:
            chunk = response.read(chunk_size)
        except TypeError:
            data = response.read()
            if data:
                yield data
            return
        while chunk:
            yield chunk
            chunk = response.read(chunk_size)

    @classmethod
    def _stream_asset_to_path(cls, url: str, target: Path) -> None:
        try:
            with cls._open_asset_stream(url) as response, open(target, "wb") as f:
                for chunk in cls._iter_response_chunks(response):
                    f.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    @classmethod
    def _download_asset(cls, url: str, target: Path) -> None:
        target = Path(target)
        if target.exists():
            raise ValueError(f"{target} already exists.")

        target.parent.mkdir(parents=True, exist_ok=True)

        if cls.__dict__.get("_get_asset") is not _DEFAULT_GET_ASSET_DESCRIPTOR:
            with open(target, "wb") as f:
                f.write(cls._get_asset(url))
            return

        cls._stream_asset_to_path(url, target)

    @classmethod
    def _verify_asset_digest(
        cls, asset_path: Path, expected_digest: str | None, asset_name: str
    ) -> None:
        if not expected_digest:
            return
        algo, sep, expected_hex = expected_digest.strip().partition(":")
        if not sep or algo.lower() != "sha256":
            logger.debug(
                "Skipping unsupported digest format %r for %s",
                expected_digest,
                asset_name,
            )
            return
        expected_hex = expected_hex.strip().lower()
        hasher = hashlib.sha256()
        with open(asset_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                hasher.update(chunk)
        actual_hex = hasher.hexdigest().lower()
        if not hmac.compare_digest(actual_hex, expected_hex):
            raise cls.GHReleaseInstallerError(
                f"SHA-256 digest mismatch for {asset_name!r}: "
                f"expected sha256:{expected_hex}, got sha256:{actual_hex}"
            )

    @classmethod
    def _resolve_and_validate_dir(
        cls, dir_location: str | Path | None, default: str
    ) -> Path:
        # todo: return based on linux distro
        resolved = Path(default if dir_location is None else dir_location)

        assert (
            not resolved.is_file()
        ), f"{resolved} should be a folder - got file"

        resolved.mkdir(parents=True, exist_ok=True)

        return resolved

    @classmethod
    def _recursive_chmod(cls, dir_location: str | Path, permissions: str) -> None:
        octal_permissions = int(permissions, base=8)
        os.chmod(dir_location, octal_permissions)
        if os.path.isdir(dir_location):
            for root, dirs, files in os.walk(dir_location):
                for f in files:
                    os.chmod(os.path.join(root, f), octal_permissions)
                for d in dirs:
                    os.chmod(os.path.join(root, d), octal_permissions)

    @classmethod
    def _resolve_release_and_asset(
        cls,
        repo: str,
        binary_names: list[str],
        asset_regex: str | None = None,
        version: str = "latest",
        release_tag_regex: str | None = None,
        filter_assets_by_architecture: bool = True,
        filter_assets_by_platform: bool = True,
        filter_assets_by_misc: bool = True,
        filter_assets_by_bitness: bool = True,
        prerelease: bool = False,
    ) -> tuple[str, AssetResolver.ReleaseAsset]:
        release_version = ReleaseResolver.resolve(
            asked_version=version,
            repo=repo,
            release_tag_regex=release_tag_regex,
            prerelease=prerelease,
        )

        try:
            resolved_asset = AssetResolver.resolve(
                repo=repo,
                release_version=release_version,
                asset_regex=asset_regex,
                binary_names=binary_names,
                filter_assets_by_architecture=filter_assets_by_architecture,
                filter_assets_by_bitness=filter_assets_by_bitness,
                filter_assets_by_platform=filter_assets_by_platform,
                filter_assets_by_misc=filter_assets_by_misc,
                stable_only=version == "latest" and not prerelease,
            )
        except AssetResolver.NoReleaseError:
            release_version = ReleaseResolver.resolve(
                asked_version=version,
                repo=repo,
                release_tag_regex=release_tag_regex,
                use_github_api=True,
                prerelease=prerelease,
            )
            resolved_asset = AssetResolver.resolve(
                repo=repo,
                release_version=release_version,
                asset_regex=asset_regex,
                binary_names=binary_names,
                filter_assets_by_architecture=filter_assets_by_architecture,
                filter_assets_by_bitness=filter_assets_by_bitness,
                filter_assets_by_platform=filter_assets_by_platform,
                filter_assets_by_misc=filter_assets_by_misc,
                stable_only=False,
            )

        return release_version, resolved_asset

    @classmethod
    def resolve(
        cls,
        repo: str,
        binary_names: list[str],
        asset_regex: str | None = None,
        version: str = "latest",
        release_tag_regex: str | None = None,
        filter_assets_by_architecture: bool = True,
        filter_assets_by_platform: bool = True,
        filter_assets_by_misc: bool = True,
        filter_assets_by_bitness: bool = True,
        prerelease: bool = False,
    ) -> "GHReleaseInstaller.ResolutionResult":
        release_version, resolved_asset = cls._resolve_release_and_asset(
            repo=repo,
            binary_names=binary_names,
            asset_regex=asset_regex,
            version=version,
            release_tag_regex=release_tag_regex,
            filter_assets_by_architecture=filter_assets_by_architecture,
            filter_assets_by_platform=filter_assets_by_platform,
            filter_assets_by_misc=filter_assets_by_misc,
            filter_assets_by_bitness=filter_assets_by_bitness,
            prerelease=prerelease,
        )
        return cls.ResolutionResult(
            repo=repo,
            binary_names=tuple(binary_names),
            tag=release_version,
            asset_name=resolved_asset.name,
            browser_download_url=resolved_asset.browser_download_url,
            size=getattr(resolved_asset, "size", 0),
            digest=getattr(resolved_asset, "digest", None),
        )

    @classmethod
    def install(
        cls,
        repo: str,
        binary_names: list[str],
        lib_name: str | None = None,
        bin_location: str | Path | None = None,
        lib_location: str | Path | None = None,
        asset_regex: str | None = None,
        version: str = "latest",
        force: bool = False,
        release_tag_regex: str | None = None,
        filter_assets_by_architecture: bool = True,
        filter_assets_by_platform: bool = True,
        filter_assets_by_misc: bool = True,
        filter_assets_by_bitness: bool = True,
        prerelease: bool = False,
        dry_run: bool = False,
    ) -> None:
        if dry_run:
            cls.resolve(
                repo=repo,
                binary_names=binary_names,
                asset_regex=asset_regex,
                version=version,
                release_tag_regex=release_tag_regex,
                filter_assets_by_architecture=filter_assets_by_architecture,
                filter_assets_by_platform=filter_assets_by_platform,
                filter_assets_by_misc=filter_assets_by_misc,
                filter_assets_by_bitness=filter_assets_by_bitness,
                prerelease=prerelease,
            )
            return

        if lib_name is None or lib_name == "":
            lib_name = binary_names[0]

        if "linux" not in platform.system().lower():
            raise ValueError(
                f"Currently only the Linux platform is supported (got {platform.system().lower()})"
            )

        target_bin_dir = Path(
            cls.DEFAULT_BIN_LOCATION if bin_location is None else bin_location
        )
        if not target_bin_dir.is_file() and not LinuxInformationDesk.is_writable_target_dir(
            target_bin_dir
        ):
            raise PermissionError(
                f"Cannot write to '{target_bin_dir}'. "
                "Run with sudo/root or pass a writable --bin-location (e.g., ~/.local/bin)."
            )

        # will raise an exception if bin_location is given and is not a directory
        resolved_bin_location = cls._resolve_and_validate_dir(
            bin_location, cls.DEFAULT_BIN_LOCATION
        )

        resolved_lib_location: Path | None = None
        if lib_location is not None:
            target_lib_dir = Path(lib_location)
            if not target_lib_dir.is_file() and not LinuxInformationDesk.is_writable_target_dir(
                target_lib_dir
            ):
                raise PermissionError(
                    f"Cannot write to '{target_lib_dir}'. "
                    "Run with sudo/root or pass a writable --lib-location."
                )
            resolved_lib_location = cls._resolve_and_validate_dir(
                lib_location, cls.DEFAULT_LIB_LOCATION
            )
        elif LinuxInformationDesk.is_writable_target_dir(cls.DEFAULT_LIB_LOCATION):
            resolved_lib_location = cls._resolve_and_validate_dir(
                None, cls.DEFAULT_LIB_LOCATION
            )

        final_binary_locations: list[Path] = []
        for binary_name in binary_names:
            final_binary_location = resolved_bin_location.joinpath(binary_name)
            if final_binary_location.exists() and not force:
                raise cls.GHReleaseInstallerError(
                    f"target {final_binary_location} already exists"
                )
            final_binary_locations.append(final_binary_location)

        _release_version, resolved_asset = cls._resolve_release_and_asset(
            repo=repo,
            binary_names=binary_names,
            asset_regex=asset_regex,
            version=version,
            release_tag_regex=release_tag_regex,
            filter_assets_by_architecture=filter_assets_by_architecture,
            filter_assets_by_platform=filter_assets_by_platform,
            filter_assets_by_misc=filter_assets_by_misc,
            filter_assets_by_bitness=filter_assets_by_bitness,
            prerelease=prerelease,
        )

        logger.info("resolved asset: %s", resolved_asset.name)

        with tempfile.TemporaryDirectory() as tempdir:
            tempdir_path = Path(tempdir)

            temp_asset_path = tempdir_path.joinpath("temp_asset")
            temp_extraction_path = tempdir_path.joinpath("temp_extraction")
            cls._download_asset(
                url=resolved_asset.browser_download_url, target=temp_asset_path
            )
            cls._verify_asset_digest(
                temp_asset_path,
                getattr(resolved_asset, "digest", None),
                resolved_asset.name,
            )
            if not Archive.is_archive(str(temp_asset_path)):
                if len(binary_names) > 1:
                    raise cls.GHReleaseInstallerError(
                        f"Asset {resolved_asset.name!r} is not an archive; "
                        "install separate assets in separate commands."
                    )
                from nanolayer.installers.gh_release.utils.compressed_file import (
                    get_compressed_file,
                )

                compressed_file = get_compressed_file(temp_asset_path)
                if compressed_file is None:
                    logger.info("asset recognized as a binary")
                    shutil.move(str(temp_asset_path), str(final_binary_locations[0]))
                else:
                    logger.info(
                        "asset recognized as a %s file", compressed_file.mime_type
                    )
                    destination = final_binary_locations[0]
                    fd, staged_name = tempfile.mkstemp(
                        prefix=f".{destination.name}.", dir=destination.parent
                    )
                    staged = Path(staged_name)
                    try:
                        with os.fdopen(fd, "wb") as f, compressed_file:
                            shutil.copyfileobj(compressed_file.accessor, f)
                        cls._recursive_chmod(staged, cls.BIN_PERMISSIONS)
                        staged.replace(destination)
                    finally:
                        staged.unlink(missing_ok=True)
                    return

                cls._recursive_chmod(final_binary_locations[0], cls.BIN_PERMISSIONS)

            else:
                logger.info("asset recognized as an archive file")

                archive_member_names = BinaryResolver.resolve(
                    str(temp_asset_path), binary_names
                )
                assert len(archive_member_names) == len(
                    binary_names
                ), "amount of resolved archive members does not match the amount of binary names given"
                logger.info(
                    "binary members found in archive are: %s", str(archive_member_names)
                )

                with Archive(str(temp_asset_path)) as archive_file:
                    is_library = len(archive_file.get_file_members()) > len(
                        binary_names
                    )
                    if is_library:
                        logger.info(
                            "archive recognized as library (contains additional files outside of requested binaries)"
                        )
                        if resolved_lib_location is None:
                            if not LinuxInformationDesk.is_writable_target_dir(
                                cls.DEFAULT_LIB_LOCATION
                            ):
                                raise PermissionError(
                                    f"Cannot write library files to '{cls.DEFAULT_LIB_LOCATION}'. "
                                    "Run with sudo/root or pass a writable --lib-location."
                                )
                            resolved_lib_location = cls._resolve_and_validate_dir(
                                None, cls.DEFAULT_LIB_LOCATION
                            )
                        target_lib_location = resolved_lib_location.joinpath(lib_name)

                        logger.info(
                            "extracting %s into %s",
                            resolved_asset.name,
                            target_lib_location,
                        )

                        if target_lib_location.exists() and not force:
                            raise cls.GHReleaseInstallerError(
                                f"{target_lib_location} already exists"
                            )

                        archive_file.extractall(str(temp_extraction_path))
                    else:
                        for archive_member_name in archive_member_names:
                            archive_file.extract(
                                archive_member_name, str(temp_extraction_path)
                            )

                # Remove the downloaded archive immediately after extraction to
                # minimize peak disk usage before copying into the final target.
                temp_asset_path.unlink(missing_ok=True)

                if is_library:
                    try:
                        if not target_lib_location.exists():
                            shutil.move(
                                str(temp_extraction_path), str(target_lib_location)
                            )
                        else:
                            shutil.copytree(
                                temp_extraction_path,
                                target_lib_location,
                                dirs_exist_ok=force,
                            )
                            shutil.rmtree(temp_extraction_path, ignore_errors=True)
                    except FileExistsError as exc:
                        raise cls.GHReleaseInstallerError(
                            f"{target_lib_location} already exists"
                        ) from exc

                    # execute permissions
                    cls._recursive_chmod(target_lib_location, cls.BIN_PERMISSIONS)
                    for (
                        _binary_name,
                        final_binary_location,
                        archive_member_name,
                    ) in zip(
                        binary_names, final_binary_locations, archive_member_names
                    ):
                        lib_binary_location = target_lib_location.joinpath(
                            archive_member_name
                        )
                        logger.info(
                            "linking %s to %s",
                            lib_binary_location,
                            final_binary_location,
                        )
                        try:
                            os.symlink(lib_binary_location, final_binary_location)
                        except FileExistsError:
                            os.remove(final_binary_location)
                            os.symlink(lib_binary_location, final_binary_location)
                else:
                    for (
                        binary_name,
                        final_binary_location,
                        archive_member_name,
                    ) in zip(
                        binary_names, final_binary_locations, archive_member_names
                    ):
                        if archive_member_name != binary_name:
                            logger.info(
                                "renaming %s to %s",
                                archive_member_name,
                                binary_name,
                            )
                        shutil.move(
                            str(temp_extraction_path.joinpath(archive_member_name)),
                            str(final_binary_location),
                        )
                        cls._recursive_chmod(
                            final_binary_location, cls.BIN_PERMISSIONS
                        )


_DEFAULT_GET_ASSET_DESCRIPTOR = GHReleaseInstaller.__dict__["_get_asset"]
