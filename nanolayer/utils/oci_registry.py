import base64
import hashlib
import http.client
import json
import logging
import re
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, PrivateAttr

from nanolayer.utils.github import resolve_github_token
from nanolayer.utils.http import urlopen_with_retry
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

logger = logging.getLogger(__name__)


class OCIRegistry:
    class HashException(Exception):
        pass

    ACCEPT_HEADER = {
        "Accept": ", ".join(
            (
                "application/vnd.docker.distribution.manifest.v1+json",
                "application/vnd.docker.distribution.manifest.v2+json",
                "application/vnd.docker.distribution.manifest.list.v2+json",
                "application/vnd.oci.image.manifest.v1+json",
                "application/vnd.oci.image.index.v1+json",
            )
        )
    }

    class WWWAthenticate(BaseModel):
        realm: str
        service: str
        scope: str

    class ParsedOCIRef(BaseModel):
        version: str
        owner: str
        namespace: str
        registry: str
        resource: str
        path: str
        _id: str = PrivateAttr(default="")

    BEARER_CHALLENGE_REGEX = re.compile(
        r"^(?:www-authenticate:\s*)?bearer\s+(.+)$", re.IGNORECASE
    )
    AUTH_PARAM_REGEX = re.compile(r'([A-Za-z_][A-Za-z0-9_-]*)="([^"]*)"')
    AUX_LAYER_MEDIATYPE_REGEX = re.compile(
        r"(?i)(?:in-toto|sigstore|dsse|spdx|cyclonedx|attestation|cosign)"
    )

    @staticmethod
    def parse_oci(oci_input: str) -> "OCIRegistry.ParsedOCIRef":
        """
        following code was adapted from:
        https://github.com/devcontainers/cli/blob/a1bf89bdef26a9ebfee5dbd0ed60b008e636de18/src/spec-configuration/containerCollectionsOCI.ts#L83
        """
        oci_input = oci_input.replace("http://", "")
        oci_input = oci_input.replace("https://", "")

        if "@" in oci_input:
            resource_part, version = oci_input.split("@", 1)
            slash_idx = resource_part.find("/")
            colon_idx = resource_part.rfind(":")
            if colon_idx != -1 and (slash_idx == -1 or colon_idx > slash_idx):
                resource = resource_part[:colon_idx]
            else:
                resource = resource_part
        else:
            index_of_last_colon = oci_input.rfind(":")

            if index_of_last_colon == -1 or index_of_last_colon < oci_input.index("/"):
                resource = oci_input
                version = "latest"
            else:
                resource = oci_input[:index_of_last_colon]
                version = oci_input[index_of_last_colon + 1 :]

        split_on_slash = resource.split("/")

        _id = split_on_slash[-1]
        owner = split_on_slash[1]
        registry = split_on_slash[0]
        namespace = "/".join(split_on_slash[1:-1])
        path = f"{namespace}/{_id}"

        parsed = OCIRegistry.ParsedOCIRef(
            version=version,
            owner=owner,
            namespace=namespace,
            registry=registry,
            resource=resource,
            path=path,
        )
        parsed._id = _id
        return parsed

    @staticmethod
    def _parse_www_authenticate(
        response_headers: str | list[str] | dict[str, str],
    ) -> WWWAthenticate:
        if isinstance(response_headers, str):
            response_headers = response_headers.splitlines()

        elif isinstance(response_headers, dict):
            response_headers = [
                f"{key}: {value}" for key, value in response_headers.items()
            ]

        for line in response_headers:
            challenge = OCIRegistry.BEARER_CHALLENGE_REGEX.match(line.strip())
            if challenge is None:
                continue
            params = {
                m.group(1).lower(): m.group(2)
                for m in OCIRegistry.AUTH_PARAM_REGEX.finditer(challenge.group(1))
            }
            if "realm" in params:
                return OCIRegistry.WWWAthenticate(
                    realm=params["realm"],
                    service=params.get("service", ""),
                    scope=params.get("scope", ""),
                )
        raise ValueError(
            f"failed to parse www-authenticate from the given string: {str(response_headers)}"
        )

    @staticmethod
    def _generate_token(raw_response_header: str) -> str:
        www_authenticate = OCIRegistry._parse_www_authenticate(raw_response_header)

        query_parts: list[str] = []
        if www_authenticate.service:
            query_parts.append(f"service={www_authenticate.service}")
        if www_authenticate.scope:
            query_parts.append(f"scope={www_authenticate.scope}")
        separator = "&" if "?" in www_authenticate.realm else "?"
        token_request_link = (
            f"{www_authenticate.realm}{separator}{'&'.join(query_parts)}"
            if query_parts
            else www_authenticate.realm
        )
        if not token_request_link.startswith(("http://", "https://")):
            raise ValueError("only http/https links are permitted")

        hostname = (urllib.parse.urlsplit(token_request_link).hostname or "").lower()
        gh_token = (
            resolve_github_token()
            if hostname == "ghcr.io" or hostname.endswith(".ghcr.io")
            else None
        )

        def _fetch_token_payload(
            req_or_url: str | urllib.request.Request,
        ) -> dict[str, Any]:
            with urlopen_with_retry(req_or_url) as response:
                return dict(json.loads(response.read()))

        if gh_token:
            encoded = base64.b64encode(f"token:{gh_token}".encode("utf-8")).decode(
                "ascii"
            )
            auth_req = urllib.request.Request(
                url=token_request_link,
                headers={
                    "Authorization": f"Basic {encoded}",
                    "User-Agent": "nanolayer",
                },
            )
            try:
                payload = _fetch_token_payload(auth_req)
            except urllib.error.HTTPError as exc:
                if exc.code not in (401, 403):
                    raise
                exc.close()
                logger.warning(
                    "GHCR token exchange rejected credentials (HTTP %s); "
                    "retrying anonymously.",
                    exc.code,
                )
                payload = _fetch_token_payload(token_request_link)
        else:
            payload = _fetch_token_payload(token_request_link)

        token = payload.get("token") or payload.get("access_token")
        if not token:
            raise ValueError("OCI token response missing 'token'")
        return str(token)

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

    @staticmethod
    def _attempt_request(
        url: str, headers: dict[str, str] | None = None
    ) -> http.client.HTTPResponse:
        if not url.startswith(("http://", "https://")):
            raise ValueError("only http/https links are permitted")

        req_headers = dict(headers) if headers is not None else {}
        req_headers.setdefault("User-Agent", "nanolayer")

        request = urllib.request.Request(url=url, headers=req_headers)

        try:
            return urlopen_with_retry(request)
        except urllib.error.HTTPError as e:
            if e.code != 401:
                raise
            raw_headers = e.headers.as_string()
            e.close()
            token = OCIRegistry._generate_token(raw_headers)
            request.add_header("Authorization", f"Bearer {token}")
            return urlopen_with_retry(request)

    @staticmethod
    def _stream_blob_to_file(
        oci_input: str, digest: str, output_file: Path
    ) -> None:
        parsed_oci = OCIRegistry.parse_oci(oci_input=oci_input)
        url = f"https://{parsed_oci.registry}/v2/{parsed_oci.path}/blobs/{digest}"
        hasher = hashlib.sha256()
        try:
            with (
                OCIRegistry._attempt_request(url) as response,
                open(output_file, "wb") as f,
            ):
                for chunk in OCIRegistry._iter_response_chunks(response):
                    hasher.update(chunk)
                    f.write(chunk)
        except BaseException:
            output_file.unlink(missing_ok=True)
            raise

        calculated_digest = f"sha256:{hasher.hexdigest()}"
        if calculated_digest != digest:
            output_file.unlink(missing_ok=True)
            raise OCIRegistry.HashException(
                f"bad calculated digest: {calculated_digest} (expected {digest})"
            )

    @staticmethod
    def download_layer(
        oci_input: str,
        layer_num: int,
        output_file: str | Path,
        *,
        layer_digest: str | None = None,
    ) -> None:
        if isinstance(output_file, str):
            output_file = Path(output_file)

        if output_file.exists():
            raise ValueError(f"{output_file.as_posix()} already exists")

        output_file.parent.mkdir(parents=True, exist_ok=True)
        # The caller may have selected a layer from an already-fetched manifest.
        if layer_digest is not None:
            OCIRegistry._stream_blob_to_file(oci_input, layer_digest, output_file)
            return

        manifest = OCIRegistry.get_manifest(oci_input)
        layers = manifest["layers"]
        effective_layer = layer_num
        if (
            layer_num == 0
            and len(layers) > 1
            and OCIRegistry.AUX_LAYER_MEDIATYPE_REGEX.search(
                str(layers[0].get("mediaType", ""))
            )
        ):
            non_aux = [
                idx
                for idx, layer in enumerate(layers)
                if not OCIRegistry.AUX_LAYER_MEDIATYPE_REGEX.search(
                    str(layer.get("mediaType", ""))
                )
            ]
            if len(non_aux) == 1:
                effective_layer = non_aux[0]

        blob_digest = layers[effective_layer]["digest"]
        OCIRegistry._stream_blob_to_file(oci_input, blob_digest, output_file)

    @staticmethod
    def download_and_extract_layer(
        oci_input: str,
        output_dir: str | Path,
        layer_num: int,
        *,
        layer_digest: str | None = None,
    ) -> None:
        if isinstance(output_dir, str):
            output_dir = Path(output_dir)

        if output_dir.is_file():
            raise ValueError(f"{output_dir} is a file (should be an empty directory)")

        output_dir.mkdir(parents=True, exist_ok=True)

        if any(output_dir.iterdir()):
            raise ValueError(f"{output_dir} is not empty ")

        with tempfile.TemporaryDirectory() as download_dir:
            layer_file = Path(download_dir).joinpath("layer_file.tgz")
            OCIRegistry.download_layer(
                oci_input=oci_input,
                layer_num=layer_num,
                output_file=layer_file,
                layer_digest=layer_digest,
            )
            with tarfile.open(layer_file, "r") as tar:
                OCIRegistry._extract_tar_safely(tar, output_dir)

    @staticmethod
    def _validate_tar_member(member: tarfile.TarInfo, dest_root: Path) -> None:
        posix_name = PurePosixPath(member.name)
        if (
            posix_name.is_absolute()
            or Path(member.name).is_absolute()
            or ".." in posix_name.parts
            or ".." in Path(member.name).parts
        ):
            raise ValueError(f"Unsafe tar archive member path: {member.name!r}")

        dest_path = dest_root / member.name
        resolved_dest = dest_path.resolve()
        if not resolved_dest.is_relative_to(dest_root):
            raise ValueError(f"Unsafe tar archive member path: {member.name!r}")

        if resolved_dest == dest_root:
            if not member.isdir():
                raise ValueError(
                    f"Unsafe tar archive root member: {member.name!r}"
                )
            return

        resolved_parent = dest_path.parent.resolve()
        if not resolved_parent.is_relative_to(dest_root):
            raise ValueError(f"Unsafe tar archive member path: {member.name!r}")

        if member.isdev():
            raise ValueError(f"Unsupported special tar member: {member.name!r}")

        if member.islnk():
            posix_link = PurePosixPath(member.linkname)
            if (
                posix_link.is_absolute()
                or Path(member.linkname).is_absolute()
                or ".." in posix_link.parts
                or ".." in Path(member.linkname).parts
            ):
                raise ValueError(
                    f"Unsafe tar hardlink target: {member.linkname!r}"
                )
            resolved_link = (dest_root / member.linkname).resolve()
            if not resolved_link.is_relative_to(dest_root):
                raise ValueError(
                    f"Unsafe tar hardlink target: {member.linkname!r}"
                )
        elif member.issym():
            posix_link = PurePosixPath(member.linkname)
            if posix_link.is_absolute() or Path(member.linkname).is_absolute():
                raise ValueError(
                    f"Unsafe tar symlink target: {member.linkname!r}"
                )
            resolved_link = (resolved_parent / member.linkname).resolve()
            if not resolved_link.is_relative_to(dest_root):
                raise ValueError(
                    f"Unsafe tar symlink target: {member.linkname!r}"
                )

    @staticmethod
    def _extract_tar_safely(tar: tarfile.TarFile, output_dir: Path) -> None:
        dest_root = output_dir.resolve()
        members = tar.getmembers()
        for member in members:
            OCIRegistry._validate_tar_member(member, dest_root)
        if hasattr(tarfile, "tar_filter"):
            tar.extractall(output_dir, members=members, filter="tar")
        else:
            for member in members:
                OCIRegistry._validate_tar_member(member, dest_root)
                if member.isfile() or member.isdir():
                    member.mode &= 0o777
                tar.extract(member, output_dir)

    @staticmethod
    def _select_manifest_from_index(manifest_index: dict[str, Any]) -> str:
        arch = LinuxInformationDesk.get_architecture()
        arch_aliases: dict[LinuxInformationDesk.Architecture, tuple[str, ...]] = {
            LinuxInformationDesk.Architecture.x86_64: ("amd64", "x86_64"),
            LinuxInformationDesk.Architecture.ARM64: ("arm64", "aarch64"),
            LinuxInformationDesk.Architecture.ARMV7: ("arm", "armv7"),
            LinuxInformationDesk.Architecture.ARMHF: ("arm", "armhf"),
        }
        target_archs = arch_aliases.get(arch, (arch.value,))

        candidates = [
            entry
            for entry in manifest_index.get("manifests", [])
            if isinstance(entry, dict)
            and entry.get("digest")
            and (entry.get("annotations") or {}).get("vnd.docker.reference.type")
            != "attestation-manifest"
            and (entry.get("platform") or {}).get("os") != "unknown"
        ]
        if not candidates:
            raise ValueError("OCI manifest index contains no usable manifests")

        for entry in candidates:
            plat = entry.get("platform") or {}
            if (
                str(plat.get("os", "")).lower() == "linux"
                and str(plat.get("architecture", "")).lower() in target_archs
            ):
                return str(entry["digest"])

        for entry in candidates:
            plat = entry.get("platform")
            if not plat or (not plat.get("os") and not plat.get("architecture")):
                return str(entry["digest"])

        raise ValueError(
            f"No compatible Linux/{arch.value} manifest found in OCI index"
        )

    @staticmethod
    def get_manifest(oci_input: str) -> dict[str, Any]:
        parsed_oci = OCIRegistry.parse_oci(oci_input=oci_input)
        url = f"https://{parsed_oci.registry}/v2/{parsed_oci.path}/manifests/{parsed_oci.version}"
        with OCIRegistry._attempt_request(
            url, headers=OCIRegistry.ACCEPT_HEADER
        ) as response:
            raw_manifest = response.read()
        if parsed_oci.version.startswith("sha256:"):
            calculated_digest = f"sha256:{hashlib.sha256(raw_manifest).hexdigest()}"
            if calculated_digest != parsed_oci.version.lower():
                raise OCIRegistry.HashException(
                    f"bad calculated manifest digest: {calculated_digest} "
                    f"(expected {parsed_oci.version})"
                )
        manifest_data: dict[str, Any] = json.loads(raw_manifest.decode("utf-8"))
        if "layers" not in manifest_data and isinstance(
            manifest_data.get("manifests"), list
        ):
            child_digest = OCIRegistry._select_manifest_from_index(manifest_data)
            return OCIRegistry.get_manifest(f"{parsed_oci.resource}@{child_digest}")
        return manifest_data

    @staticmethod
    def get_blob(oci_input: str, digest: str) -> bytes:
        parsed_oci = OCIRegistry.parse_oci(oci_input=oci_input)
        url = f"https://{parsed_oci.registry}/v2/{parsed_oci.path}/blobs/{digest}"
        with OCIRegistry._attempt_request(url) as response:
            blob = response.read()

        calculated_digest = f"sha256:{hashlib.sha256(blob).hexdigest()}"
        if not calculated_digest == digest:
            raise OCIRegistry.HashException(
                f"bad calculated digest: {calculated_digest} (expected {digest})"
            )

        return blob
