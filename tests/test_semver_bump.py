"""Tests for wellman.semver_bump (SEMVER-025/026 gate and atomic bump helper)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from wellman.cli import main
from wellman.semver_bump import (
    apply_bump,
    check_bump_against_base,
    check_version_sync,
    compare_semver,
    increment_semver,
)


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path, *, policy: dict | None = None, with_carriers: bool = True) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test User")
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    if with_carriers:
        (root / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        (root / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "1.0.0"\n', encoding="utf-8")
        (root / "package.json").write_text('{\n  "name": "demo",\n  "version": "1.0.0"\n}\n', encoding="utf-8")
        (root / "src" / "__init__.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    if policy is not None:
        (root / ".governance").mkdir(exist_ok=True)
        (root / ".governance" / "semver-policy.json").write_text(json.dumps(policy, indent=2), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "chore: initial commit")
    return root


def _sample_policy(**overrides: object) -> dict:
    base = {
        "schema": "wellmanifest.semver/bump-policy/v1",
        "version": "0.2.0",
        "authority": "none",
        "effect_model": "read-only-conformance",
        "enforcement": "enforce",
        "primary_version_file": "VERSION",
        "default_bump": "patch",
        "require_changelog": False,
        "synchronized_files": [
            {"path": "pyproject.toml", "format": "toml-project"},
            {"path": "package.json", "format": "json-version"},
            {"path": "src/__init__.py", "format": "python-dunder"},
        ],
        "material_paths": ["src/**"],
        "non_material_paths": ["README.md", "docs/**", ".governance/**", "tests/**"],
    }
    base.update(overrides)
    return base


def test_semver_compare_and_increment() -> None:
    assert compare_semver("1.0.1", "1.0.0") == 1
    assert compare_semver("1.0.1-rc.1", "1.0.1") == -1
    assert compare_semver("1.2.3", "1.2.3") == 0
    assert increment_semver("1.2.3", "patch") == "1.2.4"
    assert increment_semver("1.2.3", "minor") == "1.3.0"
    assert increment_semver("1.2.3", "major") == "2.0.0"


def test_material_change_without_bump_fails_closed(tmp_path: Path) -> None:
    root = _init_repo(tmp_path, policy=_sample_policy())
    _git(root, "checkout", "-b", "ticket/001-change")
    (root / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(root, "add", "src/app.py")
    _git(root, "commit", "-m", "feat: update value")

    summary, findings = check_bump_against_base(root, base="main", head="HEAD")
    assert not summary["ok"]
    assert any(f.code == "SEMVER-025" for f in findings)


def test_material_change_with_atomic_bump_passes(tmp_path: Path) -> None:
    root = _init_repo(tmp_path, policy=_sample_policy())
    _git(root, "checkout", "-b", "ticket/001-change")
    (root / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")

    dry = apply_bump(root, part="patch", dry_run=True)
    assert dry["ok"] and dry["old_version"] == "1.0.0" and dry["new_version"] == "1.0.1"
    assert (root / "VERSION").read_text().strip() == "1.0.0"

    res = apply_bump(root, part="patch")
    assert res["ok"] and res["new_version"] == "1.0.1"
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "feat: update value and bump version")

    summary, findings = check_bump_against_base(root, base="main", head="HEAD")
    assert summary["ok"] and findings == []


def test_non_material_change_skips_bump_requirement(tmp_path: Path) -> None:
    root = _init_repo(tmp_path, policy=_sample_policy())
    _git(root, "checkout", "-b", "ticket/002-docs")
    (root / "README.md").write_text("# Updated Docs\n", encoding="utf-8")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    _git(root, "add", "README.md", ".github/workflows/ci.yml")
    _git(root, "commit", "-m", "docs: update readme and workflow")

    summary, findings = check_bump_against_base(root, base="main", head="HEAD")
    assert summary["ok"] and summary["status"] == "skipped_non_material" and findings == []
    assert ".github/workflows/ci.yml" in summary["non_material_files"]


def test_drift_detection_and_dynamic_toml_support(tmp_path: Path) -> None:
    policy = _sample_policy(
        synchronized_files=[{"path": "pyproject.toml", "format": "toml-project"}],
    )
    root = _init_repo(tmp_path, policy=policy)
    # Static drift fails SEMVER-026
    (root / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.9.0"\n', encoding="utf-8")
    drift = check_version_sync(root)
    assert [f.code for f in drift] == ["SEMVER-026"]

    # Dynamic PEP 621 version = {file = "VERSION"} passes without drift and is skipped during bump
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndynamic = ["version"]\n\n[tool.setuptools.dynamic]\nversion = {file = "VERSION"}\n',
        encoding="utf-8",
    )
    assert check_version_sync(root) == []
    _git(root, "checkout", "-b", "ticket/003-dyn")
    bumped = apply_bump(root, part="minor")
    assert bumped["ok"] and bumped["new_version"] == "1.1.0"
    assert "pyproject.toml" in bumped["skipped_dynamic_files"]


def test_staged_mode_initial_adoption_and_main_guard(tmp_path: Path) -> None:
    root = _init_repo(tmp_path, policy=_sample_policy(synchronized_files=[]), with_carriers=False)
    # apply_bump refuses main unless allow_main=True
    guard = apply_bump(root, set_version="0.1.0")
    assert not guard["ok"] and "protected branch" in guard["error"]

    # Initial VERSION adoption in staged mode passes SEMVER-025
    _git(root, "checkout", "-b", "ticket/004-init-ver")
    (root / "src" / "app.py").write_text("VALUE = 9\n", encoding="utf-8")
    (root / "VERSION").write_text("2.0.1\n", encoding="utf-8")
    _git(root, "add", "src/app.py", "VERSION")
    summary, findings = check_bump_against_base(root, staged=True)
    assert summary["ok"] and summary["status"] == "initial_version_adoption" and findings == []


def test_rejects_duplicate_json_keys_and_symlink_policy(tmp_path: Path, capsys) -> None:
    root = _init_repo(tmp_path, policy=_sample_policy())
    policy_file = root / ".governance" / "semver-policy.json"
    policy_file.write_text('{"schema": "a", "schema": "b"}', encoding="utf-8")
    rc = main(["semver", "check-bump", "--root", str(root), "--base", "main", "--json"])
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert not out["ok"]

    # Symlink policy fails closed
    real = tmp_path / "external.json"
    real.write_text(json.dumps(_sample_policy()), encoding="utf-8")
    policy_file.unlink()
    policy_file.symlink_to(real)
    rc_sym = main(["bump", "--root", str(root), "--allow-main", "--dry-run", "--json"])
    assert rc_sym == 1
    out_sym = json.loads(capsys.readouterr().out)
    assert not out_sym["ok"] and "symlink" in out_sym["error"]


def test_worktree_head_resolves_merge_base_against_head(tmp_path: Path) -> None:
    root = _init_repo(tmp_path, policy=_sample_policy())
    _git(root, "checkout", "-b", "ticket/005-worktree-mode")
    (root / "src" / "app.py").write_text("VALUE = 42\n", encoding="utf-8")

    summary_fail, findings_fail = check_bump_against_base(root, base="main", head="WORKTREE")
    assert not summary_fail["ok"]
    assert any(f.code == "SEMVER-025" for f in findings_fail)

    bump_res = apply_bump(root, part="patch")
    assert bump_res["ok"] and bump_res["new_version"] == "1.0.1"

    summary_ok, findings_ok = check_bump_against_base(root, base="main", head="WORKTREE")
    assert summary_ok["ok"] and summary_ok["status"] == "ok" and findings_ok == []


def test_semver_cannot_discover_a_parent_above_the_execution_ceiling(tmp_path, monkeypatch):
    parent = _init_repo(tmp_path)
    ceiling = parent / "scratch"
    empty = ceiling / "candidate"
    empty.mkdir(parents=True)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(ceiling))

    for staged in (False, True):
        result, findings = check_bump_against_base(empty, base="main", staged=staged)
        assert result["status"] == "git_error"
        assert not result["ok"]
        assert [f.code for f in findings] == ["SEMVER-025"]


def test_semver_honors_nested_repo_without_inheriting_git_overrides(tmp_path, monkeypatch):
    parent = _init_repo(tmp_path)
    ceiling = parent / "scratch"
    ceiling.mkdir()
    nested = _init_repo(ceiling)
    (nested / "src" / "app.py").write_text("VALUE = 42\n", encoding="utf-8")
    _git(nested, "add", "src/app.py")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(ceiling))
    monkeypatch.setenv("GIT_DIR", str(parent / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(parent))
    monkeypatch.setenv("GIT_INDEX_FILE", str(parent / ".git" / "index"))

    result, findings = check_bump_against_base(nested, base="main", staged=True)
    assert result["material_files"] == ["src/app.py"]
    assert not result["ok"]
    assert any(f.code == "SEMVER-025" for f in findings)
