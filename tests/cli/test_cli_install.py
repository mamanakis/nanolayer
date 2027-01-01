import json
import re
from typing import Any

import pytest

pytest.importorskip("typer")
pytest.importorskip("pydantic")

from typer.testing import CliRunner

from nanolayer.__main__ import app
from nanolayer.cli.install import app as install_app
from nanolayer.installers.apk.apk_installer import ApkInstaller
from nanolayer.installers.apt.apt_installer import AptInstaller
from nanolayer.installers.apt_get.apt_get_installer import AptGetInstaller
from nanolayer.installers.aptitude.aptitude_installer import AptitudeInstaller
from nanolayer.installers.devcontainer_feature.oci_feature_installer import (
    OCIFeatureInstaller,
)
from nanolayer.installers.dnf.dnf_installer import DnfInstaller
from nanolayer.installers.gh_release.gh_release_installer import GHReleaseInstaller
from nanolayer.installers.pacman.pacman_installer import PacmanInstaller
from nanolayer.installers.pkg.pkg_installer import PkgInstaller
from nanolayer.installers.zypper.zypper_installer import ZypperInstaller

runner = CliRunner()


def test_cli_devcontainer_feature_accepts_remote_user_options_and_envs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _fake_install(**kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(OCIFeatureInstaller, "install", _fake_install)

    result = runner.invoke(
        app,
        [
            "install",
            "devcontainer-feature",
            "ghcr.io/devcontainers/features/common-utils:2",
            "--remote-user",
            "vscode",
            "--option",
            "installZsh=true",
            "--env",
            "MY_VAR=hello=world",
            "--verbose",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured == {
        "feature_ref": "ghcr.io/devcontainers/features/common-utils:2",
        "options": {"installZsh": "true"},
        "envs": {"MY_VAR": "hello=world"},
        "remote_user": "vscode",
        "verbose": True,
        "invoke_entrypoint": False,
    }


def test_cli_devcontainer_feature_rejects_malformed_option() -> None:
    result = runner.invoke(
        app,
        [
            "install",
            "devcontainer-feature",
            "ghcr.io/devcontainers/features/common-utils:2",
            "--option",
            "not-a-key-value-pair",
        ],
    )
    assert result.exit_code != 0
    assert "Must be formatted as 'key=value'" in result.output


def test_cli_gh_release_rejects_empty_binary_names() -> None:
    result = runner.invoke(app, ["install", "gh-release", "cli/cli", ""])
    assert result.exit_code != 0
    assert "binary names cannot be empty string" in result.output


def test_cli_gh_release_passes_prerelease_and_splits_binaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _fake_install(**kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(GHReleaseInstaller, "install", _fake_install)

    result = runner.invoke(
        app,
        [
            "install",
            "gh-release",
            "bufbuild/buf",
            "buf,protoc-gen-buf-lint",
            "--prerelease",
            "--force",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured["repo"] == "bufbuild/buf"
    assert captured["binary_names"] == ["buf", "protoc-gen-buf-lint"]
    assert captured["prerelease"] is True
    assert captured["force"] is True


def test_cli_version_and_release_version_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "nanolayer.__main__.resolve_own_package_version", lambda: "0.6.0"
    )
    monkeypatch.setattr(
        "nanolayer.__main__.resolve_own_release_version", lambda: "v0.6.0"
    )

    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert res_ver.output.strip() == "0.6.0"

    res_rel = runner.invoke(app, ["--release-version"])
    assert res_rel.exit_code == 0
    assert res_rel.output.strip() == "v0.6.0"


def test_cli_apk_dnf_and_pacman_forward_packages_and_cache_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    apk_calls: list[dict[str, Any]] = []
    dnf_calls: list[dict[str, Any]] = []
    pacman_calls: list[dict[str, Any]] = []
    zypper_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        ApkInstaller,
        "install",
        classmethod(lambda cls, **kwargs: apk_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        DnfInstaller,
        "install",
        classmethod(lambda cls, **kwargs: dnf_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        PacmanInstaller,
        "install",
        classmethod(lambda cls, **kwargs: pacman_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        ZypperInstaller,
        "install",
        classmethod(lambda cls, **kwargs: zypper_calls.append(kwargs)),
    )

    res_apk = runner.invoke(
        app, ["install", "apk", "jq,curl", "--no-preserve-apk-cache"]
    )
    assert res_apk.exit_code == 0, res_apk.output
    assert apk_calls == [{"packages": ["jq", "curl"], "preserve_apk_cache": False}]

    res_dnf = runner.invoke(app, ["install", "dnf", "jq,curl", "--no-clean-cache"])
    assert res_dnf.exit_code == 0, res_dnf.output
    assert dnf_calls == [{"packages": ["jq", "curl"], "clean_cache": False}]

    res_pacman_default = runner.invoke(app, ["install", "pacman", "jq,curl"])
    assert res_pacman_default.exit_code == 0, res_pacman_default.output
    res_pacman_flags = runner.invoke(
        app,
        ["install", "pacman", "--no-clean-cache", "--no-preserve-sync-db"],
    )
    assert res_pacman_flags.exit_code == 0, res_pacman_flags.output
    assert pacman_calls == [
        {
            "packages": ["jq", "curl"],
            "clean_cache": True,
            "preserve_sync_db": True,
        },
        {
            "packages": [],
            "clean_cache": False,
            "preserve_sync_db": False,
        },
    ]

    res_zypper = runner.invoke(
        app, ["install", "zypper", "jq,curl", "--no-clean-cache"]
    )
    assert res_zypper.exit_code == 0, res_zypper.output
    assert zypper_calls == [{"packages": ["jq", "curl"], "clean_cache": False}]


def test_cli_pkg_and_ephemeral_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pkg_calls: list[dict[str, Any]] = []
    apt_get_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        PkgInstaller,
        "install",
        classmethod(lambda cls, **kwargs: pkg_calls.append(kwargs)),
    )
    monkeypatch.setattr(
        AptGetInstaller,
        "install",
        classmethod(lambda cls, **kwargs: apt_get_calls.append(kwargs)),
    )

    res_pkg = runner.invoke(
        app,
        [
            "install",
            "pkg",
            "netcat-openbsd|netcat,curl",
            "--ephemeral",
            "gcc,make",
            "--no-clean-cache",
        ],
    )
    assert res_pkg.exit_code == 0, res_pkg.output
    assert pkg_calls == [
        {
            "packages": ["netcat-openbsd|netcat", "curl"],
            "clean_cache": False,
            "ephemeral": ["gcc", "make"],
        }
    ]

    res_apt_ephemeral = runner.invoke(
        app,
        ["install", "apt-get", "jq", "--ephemeral", "gcc,python3-dev"],
    )
    assert res_apt_ephemeral.exit_code == 0, res_apt_ephemeral.output
    assert apt_get_calls[0]["packages"] == ["jq"]
    assert apt_get_calls[0]["ephemeral"] == ["gcc", "python3-dev"]


def test_cli_gh_release_dry_run_and_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = runner.invoke(app, ["install", "gh-release", "cli/cli", "gh", "--json"])
    assert bad.exit_code != 0
    assert "--json requires --dry-run" in re.sub(r"\x1b\[[0-9;]*m", "", bad.output)

    monkeypatch.setattr(
        GHReleaseInstaller,
        "resolve",
        classmethod(
            lambda cls, **kwargs: GHReleaseInstaller.ResolutionResult(
                repo=kwargs["repo"],
                binary_names=tuple(kwargs["binary_names"]),
                tag="v2.65.0",
                asset_name="gh_2.65.0_linux_amd64.tar.gz",
                browser_download_url="https://github.com/cli/cli/releases/download/v2.65.0/gh_2.65.0_linux_amd64.tar.gz",
                size=2048,
                digest="sha256:abc123",
            )
        ),
    )

    res_text = runner.invoke(
        app, ["install", "gh-release", "cli/cli", "gh", "--dry-run"]
    )
    assert res_text.exit_code == 0, res_text.output
    assert "tag: v2.65.0" in res_text.output
    assert "asset: gh_2.65.0_linux_amd64.tar.gz" in res_text.output

    res_json = runner.invoke(
        app, ["install", "gh-release", "cli/cli", "gh", "--dry-run", "--json"]
    )
    assert res_json.exit_code == 0, res_json.output
    payload = json.loads(res_json.output)
    assert payload == {
        "repo": "cli/cli",
        "binary_names": ["gh"],
        "tag": "v2.65.0",
        "asset_name": "gh_2.65.0_linux_amd64.tar.gz",
        "browser_download_url": "https://github.com/cli/cli/releases/download/v2.65.0/gh_2.65.0_linux_amd64.tar.gz",
        "size": 2048,
        "digest": "sha256:abc123",
    }


def test_cli_v1_subcommand_and_option_contract_freeze(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registered = {cmd.name for cmd in install_app.registered_commands}
    assert registered == {
        "pkg",
        "apt-get",
        "apt",
        "aptitude",
        "apk",
        "dnf",
        "pacman",
        "zypper",
        "gh-release",
        "devcontainer-feature",
    }

    apt_calls: list[tuple[str, dict[str, Any]]] = []
    for label, cls in (
        ("apt-get", AptGetInstaller),
        ("apt", AptInstaller),
        ("aptitude", AptitudeInstaller),
    ):
        monkeypatch.setattr(
            cls,
            "install",
            classmethod(
                lambda _cls, _lbl=label, **kw: apt_calls.append((_lbl, kw))
            ),
        )
        res = runner.invoke(
            app,
            [
                "install",
                label,
                "git,curl",
                "--ppas",
                "ppa:git-core/ppa",
                "--force-ppas-on-non-ubuntu",
                "--no-clean-ppas",
                "--no-clean-cache",
                "--no-preserve-apt-list",
                "--ephemeral",
                "gcc",
            ],
        )
        assert res.exit_code == 0, res.output

    assert len(apt_calls) == 3
    for _lbl, kwargs in apt_calls:
        assert kwargs == {
            "packages": ["git", "curl"],
            "ppas": ["ppa:git-core/ppa"],
            "force_ppas_on_non_ubuntu": True,
            "clean_ppas": False,
            "clean_cache": False,
            "preserve_apt_list": False,
            "ephemeral": ["gcc"],
        }

    gh_captured: dict[str, Any] = {}
    monkeypatch.setattr(
        GHReleaseInstaller,
        "install",
        classmethod(lambda _cls, **kw: gh_captured.update(kw)),
    )
    res_gh = runner.invoke(
        app,
        [
            "install",
            "gh-release",
            "owner/tool",
            "tool",
            "--version",
            "v1.2.3",
            "--lib-name",
            "tool-lib",
            "--asset-regex",
            "^tool-linux",
            "--bin-location",
            "/custom/bin",
            "--lib-location",
            "/custom/lib",
            "--force",
            "--release-tag-regex",
            "^v",
            "--no-filter-assets-by-architecture",
            "--no-filter-assets-by-platform",
            "--no-filter-assets-by-misc",
            "--no-filter-assets-by-bitness",
            "--prerelease",
        ],
    )
    assert res_gh.exit_code == 0, res_gh.output
    assert gh_captured == {
        "repo": "owner/tool",
        "binary_names": ["tool"],
        "lib_name": "tool-lib",
        "bin_location": "/custom/bin",
        "lib_location": "/custom/lib",
        "version": "v1.2.3",
        "asset_regex": "^tool-linux",
        "force": True,
        "release_tag_regex": "^v",
        "filter_assets_by_architecture": False,
        "filter_assets_by_platform": False,
        "filter_assets_by_misc": False,
        "filter_assets_by_bitness": False,
        "prerelease": True,
    }
