import shutil
import tomllib
from pathlib import Path

import pytest

from scripts.relocate_repo import (
    DEFAULT_REPO_ROOT,
    check_repository_lineage,
    main,
    read_version_lineage,
    relocate_repository,
    validate_repo_slug,
)


def _stage_repo_subset(tmp_path: Path) -> Path:
    for rel_file in (
        "nanolayer/utils/version.py",
        "nanolayer/utils/settings.py",
        "pyproject.toml",
        "README.md",
        "docs/architecture.md",
        ".github/ISSUE_TEMPLATE/config.yml",
        ".agents/skills/use-nanolayer-cli/SKILL.md",
    ):
        src = DEFAULT_REPO_ROOT / rel_file
        dst = tmp_path / rel_file
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return tmp_path


@pytest.mark.parametrize(
    "invalid_slug",
    [
        "",
        "just-one-part",
        "https://github.com/newguy/nlayer",
        "newguy/nlayer.git",
        "newguy/nlayer/extra",
        "../nlayer",
    ],
)
def test_validate_repo_slug_rejects_invalid_inputs(invalid_slug: str) -> None:
    with pytest.raises(ValueError):
        validate_repo_slug(invalid_slug)


def test_relocate_repository_multi_hop_preserves_lineage_and_binary_name(
    tmp_path: Path,
) -> None:
    staged_root = _stage_repo_subset(tmp_path)
    version_file = staged_root / "nanolayer/utils/version.py"
    initial_repo, initial_lineage = read_version_lineage(version_file)

    dry_result = relocate_repository(
        "newguy/nlayer", repo_root=staged_root, dry_run=True
    )
    assert dry_result.dry_run is True
    assert dry_result.changed_files
    assert read_version_lineage(version_file) == (initial_repo, initial_lineage)

    hop1 = relocate_repository("newguy/nlayer", repo_root=staged_root)
    assert hop1.target_repo == "newguy/nlayer"
    assert hop1.updated_lineage == (*initial_lineage, initial_repo)
    assert read_version_lineage(version_file) == (
        "newguy/nlayer",
        (*initial_lineage, initial_repo),
    )

    with (staged_root / "pyproject.toml").open("rb") as f:
        urls_hop1 = tomllib.load(f)["project"]["urls"]
    assert urls_hop1["Repository"] == "https://github.com/newguy/nlayer"
    assert urls_hop1["Issues"] == "https://github.com/newguy/nlayer/issues"
    assert urls_hop1["Upstream"] == f"https://github.com/{initial_repo}"

    readme_hop1 = (staged_root / "README.md").read_text(encoding="utf-8")
    assert (
        "https://github.com/newguy/nlayer/releases/latest/download/"
        "nanolayer-${arch}-unknown-linux-gnu.tgz"
    ) in readme_hop1
    assert f"https://github.com/{initial_repo}" in readme_hop1
    for slug in initial_lineage:
        assert f"https://github.com/{slug}" in readme_hop1

    arch_hop1 = (staged_root / "docs/architecture.md").read_text(encoding="utf-8")
    assert "`newguy/nlayer`" in arch_hop1
    assert f"`{initial_repo}`" not in arch_hop1

    issue_cfg_hop1 = (
        staged_root / ".github/ISSUE_TEMPLATE/config.yml"
    ).read_text(encoding="utf-8")
    assert "https://github.com/newguy/nlayer/security/advisories/new" in issue_cfg_hop1
    assert initial_repo not in issue_cfg_hop1

    assert check_repository_lineage(repo_root=staged_root) == ()

    hop2 = relocate_repository("thirdorg/nanofork", repo_root=staged_root)
    assert hop2.updated_lineage == (*initial_lineage, initial_repo, "newguy/nlayer")
    with (staged_root / "pyproject.toml").open("rb") as f:
        urls_hop2 = tomllib.load(f)["project"]["urls"]
    assert urls_hop2["Repository"] == "https://github.com/thirdorg/nanofork"
    assert urls_hop2["Upstream"] == "https://github.com/newguy/nlayer"
    assert check_repository_lineage(repo_root=staged_root) == ()

    revert = relocate_repository(initial_repo, repo_root=staged_root)
    assert initial_repo not in revert.updated_lineage
    assert check_repository_lineage(repo_root=staged_root) == ()


def test_cli_status_check_and_dry_run_against_repo_root(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--status"]) == 0
    status_out = capsys.readouterr().out
    assert "OWN_REPO:" in status_out
    assert "UPSTREAM_LINEAGE:" in status_out

    assert main(["--check"]) == 0
    check_out = capsys.readouterr().out
    assert "OK: repository references match OWN_REPO" in check_out

    assert main(["--dry-run", "newguy/nlayer"]) == 0
    dry_out = capsys.readouterr().out
    assert "[DRY RUN] OWN_REPO:" in dry_out
    assert "newguy/nlayer" in dry_out


def test_check_mode_detects_drift_without_mutating_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    staged_root = _stage_repo_subset(tmp_path)
    initial_repo, _ = read_version_lineage(staged_root / "nanolayer/utils/version.py")
    assert main(["--check", "--root", str(staged_root)]) == 0
    capsys.readouterr()

    drift_cases = (
        (
            "pyproject.toml",
            f'Repository = "https://github.com/{initial_repo}"',
            'Repository = "https://github.com/drifted/nanolayer"',
        ),
        (
            ".agents/skills/use-nanolayer-cli/SKILL.md",
            f"https://github.com/{initial_repo}/releases",
            "https://github.com/drifted/nanolayer/releases",
        ),
        (
            ".github/ISSUE_TEMPLATE/config.yml",
            f"https://github.com/{initial_repo}/security/advisories/new",
            "https://github.com/drifted/nanolayer/security/advisories/new",
        ),
        (
            "nanolayer/utils/settings.py",
            f'DEFAULT_REPO = "{initial_repo}"',
            'DEFAULT_REPO = "drifted/nanolayer"',
        ),
    )

    for rel_path, original_snippet, drifted_snippet in drift_cases:
        target = staged_root / rel_path
        clean_text = target.read_text(encoding="utf-8")
        mutated_text = clean_text.replace(original_snippet, drifted_snippet, 1)
        assert mutated_text != clean_text
        target.write_text(mutated_text, encoding="utf-8")

        rc = main(["--check", "--root", str(staged_root)])
        captured = capsys.readouterr()
        assert rc == 1
        assert rel_path in captured.err
        # Zero-mutation guarantee: --check must never rewrite drifted files.
        assert target.read_text(encoding="utf-8") == mutated_text

        target.write_text(clean_text, encoding="utf-8")
        assert main(["--check", "--root", str(staged_root)]) == 0
        capsys.readouterr()
