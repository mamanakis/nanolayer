import importlib.util
import os
import subprocess
import sys
import sysconfig
import venv
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("packaging")
if (
    importlib.util.find_spec("build") is None
    or importlib.util.find_spec("build.__main__") is None
):
    pytest.skip(
        "The 'build' package is required for packaging tests",
        allow_module_level=True,
    )

from packaging.utils import parse_wheel_filename

pytestmark = pytest.mark.packaging


def test_build_wheel_and_install_cli_offline(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    dist_dir = tmp_path / "dist"
    venv_dir = tmp_path / "venv"

    # 1. Build wheel offline into tmp_path so the repo working tree stays clean
    subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(dist_dir),
        ],
        cwd=repo_root,
        check=True,
    )

    wheels = list(dist_dir.glob("*.whl"))
    assert len(wheels) == 1, "Expected one built wheel"
    with zipfile.ZipFile(wheels[0]) as whl:
        names = whl.namelist()
        assert any(name.endswith("/LICENSE") for name in names), (
            "Expected LICENSE file to be bundled in the wheel"
        )
        assert "nanolayer/py.typed" in names, (
            "Expected py.typed marker to be bundled in the wheel"
        )

    _, built_version, _, _ = parse_wheel_filename(wheels[0].name)

    # 2. Install the built wheel offline into a fresh venv and verify the CLI
    venv.create(venv_dir, with_pip=True)
    is_win = sys.platform == "win32"
    bin_dir = venv_dir / ("Scripts" if is_win else "bin")
    pip_exe = bin_dir / ("pip.exe" if is_win else "pip")
    python_exe = bin_dir / ("python.exe" if is_win else "python")
    nanolayer_exe = bin_dir / ("nanolayer.exe" if is_win else "nanolayer")

    subprocess.run(
        [
            str(pip_exe),
            "install",
            "--no-index",
            "--no-deps",
            str(wheels[0]),
        ],
        check=True,
    )

    venv_purelib = subprocess.check_output(
        [
            str(python_exe),
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        ],
        text=True,
    ).strip()
    parent_paths = list(
        dict.fromkeys(
            p
            for p in (sysconfig.get_path("purelib"), sysconfig.get_path("platlib"))
            if p
        )
    )
    (Path(venv_purelib) / "_runtime_deps.pth").write_text(
        "\n".join(parent_paths) + "\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [str(nanolayer_exe), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert result.stdout.strip() == str(built_version)


def test_prerelease_tag_version_builds_clean_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    dist_dir = tmp_path / "dist"
    monkeypatch.setenv("SETUPTOOLS_SCM_PRETEND_VERSION_FOR_NANOLAYER", "0.0.0rc1")

    subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(dist_dir),
        ],
        cwd=repo_root,
        env=os.environ.copy(),
        check=True,
    )

    wheels = list(dist_dir.glob("*.whl"))
    assert len(wheels) == 1

    _, built_version, _, _ = parse_wheel_filename(wheels[0].name)
    assert str(built_version) == "0.0.0rc1"
    assert not built_version.is_devrelease
    assert built_version.local is None
