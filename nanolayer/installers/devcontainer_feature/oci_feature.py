import tempfile
from pathlib import Path
from typing import Any, Union

from nanolayer.installers.devcontainer_feature.models.devcontainer_feature import (
    Feature,
)
from nanolayer.utils.oci_registry import OCIRegistry


class OCIFeature:
    DEVCONTAINER_JSON_FILENAME = "devcontainer-feature.json"
    DEVCONTAINER_FILE_NAME_ANNOTATION = "org.opencontainers.image.title"

    @classmethod
    def _select_feature_layer_index(cls, manifest: dict[str, Any]) -> int:
        layers = manifest.get("layers") or []
        if len(layers) == 1:
            return 0
        if not layers:
            raise AssertionError("feature oci should have 1 layer only")

        devcontainer_indices = [
            idx
            for idx, layer in enumerate(layers)
            if str(layer.get("mediaType", ""))
            .lower()
            .startswith("application/vnd.devcontainers")
        ]
        if len(devcontainer_indices) == 1:
            return devcontainer_indices[0]

        payload_indices = [
            idx
            for idx, layer in enumerate(layers)
            if not OCIRegistry.AUX_LAYER_MEDIATYPE_REGEX.search(
                str(layer.get("mediaType", ""))
            )
        ]
        assert len(payload_indices) == 1, "feature oci should have 1 layer only"
        return payload_indices[0]

    @staticmethod
    def download(oci_feature_ref: str, output_dir: Union[str, Path]) -> str:
        if isinstance(output_dir, str):
            output_dir = Path(output_dir)

        if output_dir.is_file():
            raise ValueError("output_dir is a file")

        output_dir.parent.mkdir(parents=True, exist_ok=True)

        manifest = OCIRegistry.get_manifest(oci_feature_ref)
        layer_idx = OCIFeature._select_feature_layer_index(manifest)
        layer = manifest["layers"][layer_idx]
        annotations = layer.get("annotations") or {}
        file_name = annotations.get(
            OCIFeature.DEVCONTAINER_FILE_NAME_ANNOTATION,
            "devcontainer-feature.tgz",
        )

        file_location = output_dir.joinpath(file_name)

        OCIRegistry.download_layer(
            oci_input=oci_feature_ref,
            layer_num=layer_idx,
            output_file=file_location,
            layer_digest=layer["digest"],
        )

        return file_location.as_posix()

    @staticmethod
    def download_and_extract(
        oci_feature_ref: str, output_dir: Union[str, Path]
    ) -> None:
        manifest = OCIRegistry.get_manifest(oci_feature_ref)
        layer_idx = OCIFeature._select_feature_layer_index(manifest)
        OCIRegistry.download_and_extract_layer(
            oci_input=oci_feature_ref,
            layer_num=layer_idx,
            output_dir=output_dir,
            layer_digest=manifest["layers"][layer_idx]["digest"],
        )

    @staticmethod
    def get_devcontainer_feature_obj(oci_feature_ref: str) -> Feature:
        with tempfile.TemporaryDirectory() as extraction_dir:
            OCIFeature.download_and_extract(
                oci_feature_ref=oci_feature_ref, output_dir=extraction_dir
            )
            return OCIFeature.load_metadata(extraction_dir)

    @staticmethod
    def load_metadata(extraction_dir: Union[str, Path]) -> Feature:
        feature_json_path = Path(extraction_dir) / OCIFeature.DEVCONTAINER_JSON_FILENAME
        return Feature.model_validate_json(
            feature_json_path.read_text(encoding="utf-8")
        )
