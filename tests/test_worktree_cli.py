"""Tests for `wellman worktree` fail-closed delegation to pinned lifecycle scripts."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import pytest

from wellman import worktree_cli as wc
from wellman.cli import main


def _seed_scripts(root: Path, *, use_governance_dir: bool = True) -> Path:
    base = root / (".governance" if use_governance_dir else "scripts")
    base.mkdir(parents=True, exist_ok=True)
    for name in (
        "ticket_activity.py",
        "terminal_lease_release.py",
        "prune_merged_worktrees.py",
        "idle_takeover.py",
    ):
        (base / name).write_text("# stub\n", encoding="utf-8")
    proj = root / "project"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "new-ticket.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    return base


def test_allocate_builds_exact_argv_and_validates_paths(tmp_path, monkeypatch, capsys):
    _seed_scripts(tmp_path)
    recorded = []

    def fake_run(argv, cwd, capture_output, text, check):
        recorded.append((argv, cwd))
        return subprocess.CompletedProcess(argv, 0, stdout='{"ticket":"ticket-001"}\n', stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    rc = main([
        "worktree", "allocate",
        "--root", str(tmp_path),
        "--workstream", "application",
        "--title", "Sample ticket",
        "--agent", "antigravity",
        "--kind", "FEATURE",
        "--priority", "P2",
        "--origin", "requested",
        "--writer-actor", "agent:antigravity",
        "--writer-session", "sess-1",
        "--refresh-remote",
        "--path", "src/app.py",
        "--path", "tests/test_app.py",
        "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == wc.REPORT_SCHEMA
    assert payload["grantsAuthority"] is False
    argv, cwd = recorded[0]
    assert cwd == str(tmp_path.resolve())
    assert argv[1] == str((tmp_path / "project/new-ticket.sh").resolve())
    assert "--refresh-remote" in argv
    assert "--path" in argv and "src/app.py" in argv and "tests/test_app.py" in argv

    # Path traversal refused before invoking subprocess
    assert main([
        "worktree", "allocate",
        "--root", str(tmp_path),
        "--workstream", "application",
        "--title", "Bad path",
        "--agent", "antigravity",
        "--path", "../escape.py",
        "--json",
    ]) == 2
    assert len(recorded) == 1


def test_activity_settle_prune_and_observe_exact_script_flags(tmp_path, capsys):
    gov = _seed_scripts(tmp_path, use_governance_dir=True)

    assert main([
        "worktree", "activity",
        "--root", str(tmp_path),
        "--ticket", "ticket-210",
        "--dry-run", "--json",
    ]) == 0
    act = json.loads(capsys.readouterr().out)["argv"]
    assert act[1] == str((gov / "ticket_activity.py").resolve())
    assert act[2:] == [
        "--root", str(tmp_path.resolve()),
        "resolve",
        "--ticket-dir", str((tmp_path / "project/ticket-210").resolve()),
        "--active-status", "IN_PROGRESS",
    ]

    # Settle defaults to preview (no --apply)
    assert main(["worktree", "settle", "--root", str(tmp_path), "--ticket", "ticket-210", "--dry-run", "--json"]) == 0
    settle_preview = json.loads(capsys.readouterr().out)["argv"]
    assert "--settle-verified" in settle_preview
    assert "--apply" not in settle_preview

    assert main(["worktree", "settle", "--root", str(tmp_path), "--ticket", "ticket-210", "--apply", "--dry-run", "--json"]) == 0
    settle_apply = json.loads(capsys.readouterr().out)["argv"]
    assert "--apply" in settle_apply

    # Prune uses --repo and defaults to --dry-run unless --apply is set
    assert main(["worktree", "prune", "--root", str(tmp_path), "--dry-run", "--json"]) == 0
    prune_preview = json.loads(capsys.readouterr().out)["argv"]
    assert prune_preview[1] == str((gov / "prune_merged_worktrees.py").resolve())
    assert "--repo" in prune_preview and "--dry-run" in prune_preview and "--json" in prune_preview
    assert "--root" not in prune_preview and "--ticket" not in prune_preview

    assert main(["worktree", "prune", "--root", str(tmp_path), "--apply", "--target-branch", "main", "--dry-run", "--json"]) == 0
    prune_apply = json.loads(capsys.readouterr().out)["argv"]
    assert "--repo" in prune_apply and "--dry-run" not in prune_apply and "--apply" not in prune_apply

    # Observe defaults to --no-write
    assert main(["worktree", "observe", "--root", str(tmp_path), "--dry-run", "--json"]) == 0
    obs_ro = json.loads(capsys.readouterr().out)["argv"]
    assert "--no-write" in obs_ro
    assert main(["worktree", "observe", "--root", str(tmp_path), "--write-board", "--dry-run", "--json"]) == 0
    obs_rw = json.loads(capsys.readouterr().out)["argv"]
    assert "--no-write" not in obs_rw


def test_takeover_requires_yes_and_handles_missing_and_symlink_scripts(tmp_path, monkeypatch, capsys):
    _seed_scripts(tmp_path, use_governance_dir=False)  # hub fallback scripts/
    called = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: called.append(a))

    # Missing --yes fails closed without invoking subprocess
    assert main([
        "worktree", "takeover",
        "--root", str(tmp_path),
        "--ticket", "ticket-210",
        "--actor", "agent:antigravity",
        "--session", "sess-1",
        "--json",
    ]) == 2
    assert called == []
    capsys.readouterr()

    # --dry-run inspects exact argv without requiring --yes
    assert main([
        "worktree", "takeover",
        "--root", str(tmp_path),
        "--ticket", "ticket-210",
        "--actor", "agent:antigravity",
        "--session", "sess-1",
        "--dry-run", "--json",
    ]) == 0
    takeover_argv = json.loads(capsys.readouterr().out)["argv"]
    assert takeover_argv[1] == str((tmp_path / "scripts/idle_takeover.py").resolve())
    assert takeover_argv[2:] == [
        "--root", str(tmp_path.resolve()),
        "takeover",
        "--ticket", "ticket-210",
        "--actor", "agent:antigravity",
        "--session", "sess-1",
    ]

    # Invalid ticket refused
    assert main(["worktree", "activity", "--root", str(tmp_path), "--ticket", "ticket-bad", "--json"]) == 2

    # Missing script returns 127
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["worktree", "observe", "--root", str(empty), "--json"]) == 127


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="POSIX symlinks required")
def test_refuses_symlinked_lifecycle_script(tmp_path):
    gov = tmp_path / ".governance"
    gov.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("# external\n", encoding="utf-8")
    os.symlink(outside, gov / "idle_takeover.py")
    assert main(["worktree", "observe", "--root", str(tmp_path), "--json"]) == 2
