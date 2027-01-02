import io
import json
import logging
import shlex
import tarfile
from pathlib import Path
from types import SimpleNamespace
from typing import Optional, Union

import pytest

pytest.importorskip("pydantic")

from nanolayer.installers.devcontainer_feature.models.devcontainer_feature import (
    Feature,
)
from nanolayer.installers.devcontainer_feature.oci_feature import OCIFeature
from nanolayer.installers.devcontainer_feature.oci_feature_installer import (
    OCIFeatureInstaller,
)
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk

SAMPLE_FEATURE_JSON = {
    "id": "sample-feature",
    "version": "1.2.3",
    "name": "Sample Feature",
    "options": {
        "greeting": {
            "type": "string",
            "default": "hello",
            "proposals": ["hello", "hi"],
        },
        "choice": {
            "type": "string",
            "default": "alpha",
            "enum": ["alpha", "beta"],
        },
        "enabled": {
            "type": "boolean",
            "default": True,
        },
    },
    "containerEnv": {
        "SAMPLE_ENV": "sample_val",
    },
    "entrypoint": "/usr/local/share/sample-init.sh",
}


def test_installer_reads_and_runs_the_same_staged_feature(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    feature_ref = "registry.example.invalid/example/features/demo:1.0.0"
    calls: list[Path] = []
    profile_dir = tmp_path / "profile.d"
    script = "#!/bin/sh\necho stored artifact\n"

    def download_and_extract(oci_feature_ref: str, output_dir: str) -> None:
        assert oci_feature_ref == feature_ref
        stage = Path(output_dir)
        calls.append(stage)
        assert len(calls) == 1, "The feature must not be fetched again after parsing"
        (stage / "devcontainer-feature.json").write_text(
            json.dumps(
                {
                    "id": "demo",
                    "version": "1.0.0",
                    "options": {"enabled": {"type": "boolean", "default": True}},
                    "containerEnv": {"NANOLAYER_FIXTURE": "staged"},
                    "entrypoint": "echo fixture-entrypoint",
                }
            ),
            encoding="utf-8",
        )
        (stage / "install.sh").write_text(script, encoding="utf-8")

    invoked: list[str] = []

    def invoke(command: str, envs: Optional[dict[str, str]] = None) -> int:
        if not invoked:
            assert shlex.split(command)[:2] == ["cd", str(calls[0])]
            assert (calls[0] / "install.sh").read_text(encoding="utf-8") == script
            assert 'ENABLED="true"' in command and command.endswith("./install.sh")
        invoked.append(command)
        return 0

    monkeypatch.setattr(
        OCIFeature, "download_and_extract", staticmethod(download_and_extract)
    )
    monkeypatch.setattr(
        LinuxInformationDesk, "has_root_privileges", staticmethod(lambda: True)
    )
    monkeypatch.setattr(
        OCIFeatureInstaller,
        "_resolve_remote_user",
        classmethod(lambda cls, name: SimpleNamespace(pw_name="root", pw_dir="/root")),
    )
    monkeypatch.setattr(OCIFeatureInstaller, "_PROFILE_DIR", profile_dir)
    monkeypatch.setattr(Invoker, "invoke", staticmethod(invoke))

    OCIFeatureInstaller.install(feature_ref, invoke_entrypoint=True)

    assert len(calls) == 1 and not calls[0].exists()
    assert len(invoked) == 2 and invoked[1] == "echo fixture-entrypoint"
    assert "export NANOLAYER_FIXTURE=staged" in (
        profile_dir / "nanolayer-demo.sh"
    ).read_text(encoding="utf-8")


def test_oci_feature_loads_json_and_resolves_default_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fake_extract(oci_feature_ref: str, output_dir: Union[str, Path]) -> None:
        Path(output_dir, OCIFeature.DEVCONTAINER_JSON_FILENAME).write_text(
            json.dumps(SAMPLE_FEATURE_JSON), encoding="utf-8"
        )

    monkeypatch.setattr(OCIFeature, "download_and_extract", staticmethod(_fake_extract))

    feature_obj = OCIFeature.get_devcontainer_feature_obj(
        "ghcr.io/example/features/sample-feature:1"
    )
    assert isinstance(feature_obj, Feature)
    assert feature_obj.id == "sample-feature"

    resolved = OCIFeatureInstaller._resolve_options(
        feature_obj=feature_obj,
        options={"choice": "beta", "greeting": ""},
    )
    assert resolved == {
        "greeting": "hello",
        "choice": "beta",
        "enabled": True,
    }


def test_oci_feature_installer_writes_profile_env_and_invokes_entrypoint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    profile_dir = tmp_path / "profile.d"
    invoked_commands: list[str] = []
    invoked_envs: list[Optional[dict[str, str]]] = []

    def _fake_extract(oci_feature_ref: str, output_dir: Union[str, Path]) -> None:
        stage = Path(output_dir)
        (stage / OCIFeature.DEVCONTAINER_JSON_FILENAME).write_text(
            json.dumps(SAMPLE_FEATURE_JSON), encoding="utf-8"
        )
        (stage / "install.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    def _fake_invoke(command: str, envs: Optional[dict[str, str]] = None) -> int:
        invoked_commands.append(command)
        invoked_envs.append(envs)
        return 0

    monkeypatch.setenv("GITHUB_TOKEN", "tok-secret")
    monkeypatch.setattr(OCIFeatureInstaller, "_PROFILE_DIR", str(profile_dir))
    monkeypatch.setattr(
        LinuxInformationDesk, "has_root_privileges", staticmethod(lambda: True)
    )
    monkeypatch.setattr(OCIFeature, "download_and_extract", staticmethod(_fake_extract))
    monkeypatch.setattr(
        OCIFeatureInstaller,
        "_resolve_remote_user",
        classmethod(
            lambda cls, remote_user_name=None: SimpleNamespace(
                pw_name="vscode", pw_dir="/home/vscode"
            )
        ),
    )
    monkeypatch.setattr(Invoker, "invoke", staticmethod(_fake_invoke))

    OCIFeatureInstaller.install(
        feature_ref="ghcr.io/example/features/sample-feature:1",
        options={},
        remote_user="vscode",
        invoke_entrypoint=True,
    )

    assert len(invoked_commands) == 2
    assert 'GREETING="hello"' in invoked_commands[0]
    assert 'ENABLED="true"' in invoked_commands[0]
    assert '_REMOTE_USER="vscode"' in invoked_commands[0]
    assert invoked_envs[0] == {"GITHUB_TOKEN": "tok-secret", "GH_TOKEN": "tok-secret"}
    assert invoked_commands[1] == "/usr/local/share/sample-init.sh"

    profile_script = profile_dir / "nanolayer-sample-feature.sh"
    assert profile_script.is_file()
    assert "export SAMPLE_ENV=sample_val" in profile_script.read_text(encoding="utf-8")


def test_oci_feature_handles_omitted_defaults_and_escapes_shell_metacharacters(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    feature_meta = Feature.model_validate(
        {
            "id": "drift-feature",
            "version": "2.0.0",
            "options": {
                "flag_without_default": {"type": "boolean"},
                "str_without_default": {"type": "string"},
                "enum_null_default": {
                    "type": "string",
                    "enum": ["a", "b"],
                    "default": None,
                },
            },
            "containerEnv": {
                "SIMPLE_VAR": "/usr/local/bin",
                "SPACED_VAR": "hello world $HOME",
            },
        }
    )

    resolved = OCIFeatureInstaller._resolve_options(feature_meta, options={})
    assert resolved == {
        "flag_without_default": False,
        "str_without_default": "",
        "enum_null_default": "",
    }

    escaped = OCIFeatureInstaller._escape_quotes('a\\b "quoted" $VAR `id`')
    assert escaped == 'a\\\\b \\"quoted\\" \\$VAR \\`id\\`'

    profile_dir = tmp_path / "profile.d"
    monkeypatch.setattr(OCIFeatureInstaller, "_PROFILE_DIR", str(profile_dir))
    OCIFeatureInstaller._set_envs(feature_meta)
    profile_text = (profile_dir / "nanolayer-drift-feature.sh").read_text(
        encoding="utf-8"
    )
    assert "export SIMPLE_VAR=/usr/local/bin" in profile_text
    assert f"export SPACED_VAR={shlex.quote('hello world $HOME')}" in profile_text


def test_oci_feature_selects_payload_layer_when_attestation_layers_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from nanolayer.utils.oci_registry import OCIRegistry

    manifest = {
        "layers": [
            {
                "mediaType": "application/vnd.in-toto+json",
                "digest": "sha256:att",
            },
            {
                "mediaType": "application/vnd.devcontainers.layer.v1+tar",
                "digest": "sha256:feat",
            },
        ]
    }
    assert OCIFeature._select_feature_layer_index(manifest) == 1

    captured_download: dict[str, object] = {}

    def _fake_download_layer(
        oci_input: str, layer_num: int, output_file: str | Path, *,
        layer_digest: str | None = None,
    ) -> None:
        captured_download["layer_num"] = layer_num
        captured_download["layer_digest"] = layer_digest
        captured_download["output_file"] = Path(output_file).name
        Path(output_file).write_bytes(b"tar")

    monkeypatch.setattr(
        OCIRegistry, "get_manifest", staticmethod(lambda _ref: manifest)
    )
    monkeypatch.setattr(
        OCIRegistry, "download_layer", staticmethod(_fake_download_layer)
    )

    downloaded_path = OCIFeature.download(
        "ghcr.io/devcontainers/features/go:1", tmp_path
    )
    assert captured_download == {
        "layer_num": 1,
        "layer_digest": "sha256:feat",
        "output_file": "devcontainer-feature.tgz",
    }
    assert Path(downloaded_path).is_file()


def test_feature_metadata_tolerates_x_thin_deprecated_legacy_and_depends_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = {
        "id": "ripgrep",
        "version": "1.0.0",
        "deprecatedIds": ["rg-legacy"],
        "legacyIds": ["ripgrep-old"],
        "dependsOn": {
            "ghcr.io/devcontainers/features/common-utils:2": {"installZsh": False}
        },
        "x-thin": {
            "target": "ghcr.io/devcontainers-extra/features/gh-release:1",
            "repo": "BurntSushi/ripgrep",
        },
        "x-custom-vendor": {"note": "extension"},
        "options": {
            "version": {"type": "string", "default": "latest"},
        },
    }
    with caplog.at_level(logging.WARNING):
        feature_meta = Feature.model_validate(payload)

    assert caplog.records == []
    assert feature_meta.id == "ripgrep"
    assert feature_meta.deprecatedIds == ["rg-legacy"]
    assert feature_meta.legacyIds == ["ripgrep-old"]
    assert feature_meta.dependsOn == {
        "ghcr.io/devcontainers/features/common-utils:2": {"installZsh": False}
    }
    assert feature_meta.x_thin == {
        "target": "ghcr.io/devcontainers-extra/features/gh-release:1",
        "repo": "BurntSushi/ripgrep",
    }


def test_feature_extraction_uses_explicit_payload_without_refetching_manifest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from nanolayer.utils.oci_registry import OCIRegistry

    manifest_calls = []
    payload = b'{"id": "demo", "version": "1.0.0"}'

    def manifest(ref: str) -> dict[str, list[dict[str, str]]]:
        manifest_calls.append(ref)
        return {"layers": [
            {"mediaType": "application/vnd.oci.image.layer.v1.tar+gzip", "digest": "sha256:other"},
            {"mediaType": "application/vnd.devcontainers.layer.v1+tar", "digest": "sha256:feat"},
        ]}

    def blob(ref: str, digest: str, output: Path) -> None:
        assert digest == "sha256:feat"
        with tarfile.open(output, "w:gz") as archive:
            member = tarfile.TarInfo(OCIFeature.DEVCONTAINER_JSON_FILENAME)
            member.size = len(payload)
            archive.addfile(member, io.BytesIO(payload))

    monkeypatch.setattr(OCIRegistry, "get_manifest", staticmethod(manifest))
    monkeypatch.setattr(OCIRegistry, "_stream_blob_to_file", staticmethod(blob))
    ref = "ghcr.io/example/features/demo:1"
    OCIFeature.download_and_extract(ref, tmp_path)
    assert manifest_calls == [ref]
    assert (tmp_path / OCIFeature.DEVCONTAINER_JSON_FILENAME).read_bytes() == payload
