import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any


def _load_check_eol_module() -> ModuleType:
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "check_eol.py"
    spec = importlib.util.spec_from_file_location("check_eol", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_lifecycle_watch_upgrades_eol_lts_and_codename_targets(
    tmp_path: Path,
) -> None:
    check_eol = _load_check_eol_module()

    wf_file = tmp_path / "release-binaries.yaml"
    wf_file.write_bytes(
        b'smoke_a: "ubuntu:24.04"\nsmoke_b: "debian:bookworm-slim"\n'
    )
    manifest_path = tmp_path / "ci-targets.json"
    manifest = {
        "policy": {"warn_days_before_eol": 90},
        "python": {"product": "python", "cycles": ["3.12", "3.14"]},
        "containers": {
            "ubuntu": {
                "product": "ubuntu",
                "cycle": "24.04",
                "lts_only": True,
                "image": "ubuntu:24.04",
                "image_template": "ubuntu:{cycle}",
                "sync_files": ["release-binaries.yaml"],
            },
            "debian": {
                "product": "debian",
                "cycle": "12",
                "codename": "bookworm",
                "lts_only": False,
                "image": "debian:bookworm-slim",
                "image_template": "debian:{codename_lower}-slim",
                "sync_files": ["release-binaries.yaml"],
            },
        },
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    fake_api: dict[str, list[dict[str, Any]]] = {
        "python": [
            {"cycle": "3.14", "eol": "2030-10-31"},
            {"cycle": "3.12", "eol": "2028-10-31"},
        ],
        "ubuntu": [
            # Non-LTS 25.10 must be skipped when lts_only=True.
            {"cycle": "26.04", "lts": True, "eol": "2031-05-31"},
            {"cycle": "25.10", "lts": False, "eol": "2029-07-15"},
            {"cycle": "24.04", "lts": True, "eol": "2027-02-01"},
        ],
        "debian": [
            {"cycle": "13", "codename": "Trixie", "eol": "2028-06-10"},
            {"cycle": "12", "codename": "Bookworm", "eol": "2026-06-10"},
        ],
    }

    report = check_eol.run_lifecycle_check(
        repo_root=tmp_path,
        manifest_path=manifest_path,
        today=date(2026, 12, 30),
        apply_upgrades=True,
        fetcher=lambda product: fake_api[product],
    )

    assert report["status"] == "upgraded"
    assert report["alerts"] == []
    assert len(report["upgraded"]) == 2

    updated_wf_bytes = wf_file.read_bytes()
    assert b"\r\n" not in updated_wf_bytes
    updated_wf = updated_wf_bytes.decode("utf-8")
    assert '"ubuntu:26.04"' in updated_wf
    assert '"debian:trixie-slim"' in updated_wf

    updated_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert updated_manifest["containers"]["ubuntu"]["image"] == "ubuntu:26.04"
    assert updated_manifest["containers"]["debian"]["codename"] == "trixie"
    assert updated_manifest["containers"]["debian"]["image"] == "debian:trixie-slim"

    md = check_eol.format_markdown_report(report)
    assert "ubuntu:26.04" in md
    assert "debian:trixie-slim" in md


def test_lifecycle_watch_reports_python_eol_alerts_without_mutating_healthy_targets(
    tmp_path: Path,
) -> None:
    check_eol = _load_check_eol_module()

    manifest_path = tmp_path / "ci-targets.json"
    manifest = {
        "policy": {"warn_days_before_eol": 90},
        "python": {"product": "python", "cycles": ["3.12", "3.14"]},
        "containers": {
            "alpine": {
                "product": "alpine",
                "cycle": "3.21",
                "lts_only": False,
                "image": "alpine:3.21",
                "image_template": "alpine:{cycle}",
                "sync_files": [],
            }
        },
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    fake_api: dict[str, list[dict[str, Any]]] = {
        "python": [
            {"cycle": "3.15", "eol": False},
            {"cycle": "3.14", "eol": "2030-10-31"},
            {"cycle": "3.12", "eol": "2027-01-15"},
        ],
        "alpine": [
            {"cycle": "3.22", "eol": "2028-05-01"},
            {"cycle": "3.21", "eol": "2028-01-01"},
        ],
    }

    report = check_eol.run_lifecycle_check(
        repo_root=tmp_path,
        manifest_path=manifest_path,
        today=date(2026, 12, 30),
        apply_upgrades=True,
        fetcher=lambda product: fake_api[product],
    )

    assert report["status"] == "attention_needed"
    assert report["upgraded"] == []
    assert len(report["alerts"]) == 1
    assert report["alerts"][0]["target"] == "python:3.12"
    assert "3.15" in report["alerts"][0]["recommendation"]


def test_fetch_product_cycles_retries_transient_errors(
    monkeypatch: Any,
) -> None:
    import email.message
    import io
    import urllib.error
    import urllib.request

    check_eol = _load_check_eol_module()
    monkeypatch.setattr(check_eol.time, "sleep", lambda _s: None)

    calls = 0

    class _Resp:
        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def read(self) -> bytes:
            return b'[{"cycle": "3.14", "eol": "2030-10-31"}]'

    def _flaky_urlopen(req: Any, timeout: float = 20.0) -> _Resp:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.HTTPError(
                req.full_url,
                503,
                "Service Unavailable",
                email.message.Message(),
                io.BytesIO(b""),
            )
        if calls == 2:
            raise urllib.error.URLError("temporary dns blip")
        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", _flaky_urlopen)
    cycles = check_eol.fetch_product_cycles("python", backoff_seconds=0.01)
    assert calls == 3
    assert cycles == [{"cycle": "3.14", "eol": "2030-10-31"}]


def test_check_eol_fail_on_eol_enforces_strict_non_eol_policy(
    tmp_path: Path, monkeypatch: Any
) -> None:
    check_eol = _load_check_eol_module()

    manifest_path = tmp_path / "ci-targets.json"
    manifest = {
        "policy": {"warn_days_before_eol": 90},
        "python": {"product": "python", "cycles": ["3.14"]},
        "containers": {
            "debian": {
                "product": "debian",
                "cycle": "11",
                "codename": "bullseye",
                "lts_only": False,
                "image": "debian:bullseye-slim",
                "image_template": "debian:{codename_lower}-slim",
                "sync_files": [],
            }
        },
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    fake_api: dict[str, list[dict[str, Any]]] = {
        "python": [{"cycle": "3.14", "eol": "2030-10-31"}],
        "debian": [
            {"cycle": "12", "codename": "Bookworm", "eol": "2030-06-10"},
            {"cycle": "11", "codename": "Bullseye", "eol": True},
        ],
    }
    monkeypatch.setattr(
        check_eol, "fetch_product_cycles", lambda product: fake_api[product]
    )

    # Dry-run without --fail-on-eol reports status but exits 0.
    assert check_eol.main(["--manifest", str(manifest_path)]) == 0
    # Strict --fail-on-eol exits 1 when an un-upgraded EOL target remains.
    assert (
        check_eol.main(["--manifest", str(manifest_path), "--fail-on-eol"]) == 1
    )
    # Applying the upgrade resolves the EOL container target and exits 0.
    assert (
        check_eol.main(
            [
                "--manifest",
                str(manifest_path),
                "--apply-upgrades",
                "--fail-on-eol",
            ]
        )
        == 0
    )


def test_lifecycle_unknown_and_drift_are_actionable_and_block_updates(
    tmp_path: Path, monkeypatch: Any
) -> None:
    check_eol = _load_check_eol_module()
    manifest_path = tmp_path / "ci-targets.json"
    manifest = {
        "python": {"cycles": ["3.12", "3.14"]},
        "containers": {
            "debian": {
                "product": "debian",
                "cycle": "12",
                "image": "debian:bookworm-slim",
                "image_template": "debian:{codename_lower}-slim",
                "sync_files": ["release.yaml", "build.sh"],
            }
        },
    }
    manifest_path.write_text(json.dumps(manifest))
    expected = ("debian:bookworm-slim\n", manifest_path.read_bytes())
    release = tmp_path / "release.yaml"
    release.write_text(expected[0])
    data = {
        "python": [{"cycle": "3.14", "eol": False}],
        "debian": [
            {"cycle": "12", "eol": True},
            {"cycle": "13", "eol": False, "codename": "Trixie"},
        ],
    }
    monkeypatch.setattr(check_eol, "fetch_product_cycles", data.__getitem__)
    args = ["--manifest", str(manifest_path)]
    assert check_eol.main([*args, "--check-sync"]) == 1
    assert check_eol.main([*args, "--apply-upgrades"]) == 1
    assert (release.read_text(), manifest_path.read_bytes()) == expected

    (tmp_path / "build.sh").write_text(expected[0])
    report = check_eol.run_lifecycle_check(tmp_path, manifest_path)
    assert report["status"] == "attention_needed"
    assert {(item["target"], item["status"]) for item in report["alerts"]} == {
        ("python:3.12", "unknown"), ("debian", "eol")
    }
    assert check_eol.main([*args, "--check-sync"]) == 0
    assert check_eol.main([*args, "--apply-upgrades", "--fail-on-eol"]) == 1
    assert release.read_text() == "debian:trixie-slim\n"
