"""Tests for version-stamped WellManifest standards SSOT host sync."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import wellman.host_agent_sync as host_sync
from wellman.host_agent_sync import (
    main as sync_hosts_main,
)
from wellman.host_agent_sync import (
    maybe_auto_sync_host_agents,
    read_synced_version,
    sync_host_agents,
)


def _setup_fake_host(tmp_path: Path) -> tuple[Path, Path, Path]:
    home = tmp_path / "home"
    ws = home / "github"
    wm = ws / "wellmanifest"
    wm.mkdir(parents=True)

    # Create a small repos.manifest + one local standard checkout
    (wm / "worktrees").mkdir()
    (wm / "worktrees" / "README.md").write_text(
        "# Worktrees\n\nCanonical delivery worktree placement standard.\n",
        encoding="utf-8",
    )
    (wm / "repos.manifest").write_text(
        "# inventory\n"
        "worktrees\tgit@github.com:wellmanifest/worktrees.git\tpublic\tyes\tcheckout\n"
        "custom-std\tgit@github.com:wellmanifest/custom-std.git\tpublic\tno\tmissing\tcustom standard note\n",
        encoding="utf-8",
    )

    # Create non-git workspace & org AGENTS.md + all LLM host dirs
    (ws / "AGENTS.md").write_text("# Root AGENTS\n", encoding="utf-8")
    (wm / "AGENTS.md").write_text("# WellManifest AGENTS\n", encoding="utf-8")
    (ws / "subactor").mkdir()
    (ws / "subactor" / "AGENTS.md").write_text("# Subactor AGENTS\n", encoding="utf-8")

    # Create a git-tracked org dir that MUST be skipped
    git_org = ws / "tracked-org"
    git_org.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=git_org, check=True)
    (git_org / "AGENTS.md").write_text("# Tracked git AGENTS\n", encoding="utf-8")

    # LLM host config directories
    for rel in (
        ".claude",
        ".codex",
        ".codex-softreck",
        ".gemini",
        ".cursor/rules",
        ".config/opencode",
        ".codeium/windsurf/memories",
        ".copilot",
        ".factory",
        ".continue",
        ".cline",
        ".aider",
    ):
        (home / rel).mkdir(parents=True, exist_ok=True)

    # Existing Windsurf rule must be preserved when appending managed block
    (home / ".codeium" / "windsurf" / "memories" / "global_rules.md").write_text(
        "# Existing Windsurf Rule\nKeep me intact.\n",
        encoding="utf-8",
    )
    return home, ws, wm


def test_sync_host_agents_writes_index_invariants_and_all_hosts(tmp_path: Path) -> None:
    home, ws, wm = _setup_fake_host(tmp_path)

    res = sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3")
    assert res["status"] == "synced"
    assert res["version"] == "0.23.3"
    assert res["standards_count"] >= 2

    standards_text = (wm / "STANDARDS.md").read_text(encoding="utf-8")
    assert "**worktrees**" in standards_text
    assert "**wellmanifest/worktrees**" not in standards_text
    assert "wellmanifest/wellmanifest/" not in standards_text
    assert "**custom-std**" in standards_text
    assert "NEVER" in standards_text and ".worktrees/ticket-NNN--description" in standards_text

    # Existing Windsurf rule preserved + SSOT block appended
    windsurf_text = (home / ".codeium" / "windsurf" / "memories" / "global_rules.md").read_text(encoding="utf-8")
    assert "Keep me intact." in windsurf_text
    assert "wellman-version=0.23.3" in windsurf_text

    # All other LLM host files created/updated
    assert (home / ".claude" / "CLAUDE.md").is_file()
    assert (home / ".codex" / "AGENTS.md").is_file()
    assert (home / ".codex-softreck" / "AGENTS.md").is_file()
    assert (home / ".gemini" / "GEMINI.md").is_file()
    assert (home / ".config" / "opencode" / "AGENTS.md").is_file()
    assert (home / ".copilot" / "copilot-instructions.md").is_file()
    assert (home / ".factory" / "AGENTS.md").is_file()
    assert (home / ".continue" / "rules" / "wellmanifest-standards-ssot.md").is_file()
    assert (home / "Documents" / "Cline" / "Rules" / "wellmanifest-standards-ssot.md").is_file()
    assert (home / ".cursor" / "rules" / "wellmanifest-standards-ssot.mdc").is_file()
    assert str(wm / "AGENT-INVARIANTS.md") in (home / ".aider.conf.yml").read_text(encoding="utf-8")

    # Git-tracked directory was NOT modified
    tracked_key = str(ws / "tracked-org" / "AGENTS.md")
    assert res["targets"][tracked_key] == "SKIP_GIT"
    assert (ws / "tracked-org" / "AGENTS.md").read_text(encoding="utf-8") == "# Tracked git AGENTS\n"


def test_if_version_changed_skips_same_version_and_resyncs_on_bump(tmp_path: Path) -> None:
    home, ws, wm = _setup_fake_host(tmp_path)

    first = sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3")
    assert first["status"] == "synced"
    assert read_synced_version(ws / "AGENTS.md") == "0.23.3"

    # Same version -> fast no-op
    second = sync_host_agents(
        home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3", if_version_changed=True
    )
    assert second["status"] == "up_to_date"
    assert second["skipped"] is True

    # New wellman version -> automatic re-sync updates embedded stamp
    third = sync_host_agents(
        home=home, workspace_root=ws, wellmanifest_root=wm, version="0.24.0", if_version_changed=True
    )
    assert third["status"] == "synced"
    assert third["skipped"] is False
    assert third["previous_version"] == "0.23.3"
    assert read_synced_version(ws / "AGENTS.md") == "0.24.0"
    assert read_synced_version(home / ".claude" / "CLAUDE.md") == "0.24.0"


def test_check_only_reports_drift_without_mutating_files(tmp_path: Path) -> None:
    home, ws, wm = _setup_fake_host(tmp_path)

    rc = sync_hosts_main([
        "--home", str(home),
        "--workspace-root", str(ws),
        "--wellmanifest-root", str(wm),
        "--check",
        "--json",
    ])
    assert rc == 2
    assert not (wm / "STANDARDS.md").exists()
    assert not (home / ".config" / "opencode" / "AGENTS.md").exists()

    rc_apply = sync_hosts_main([
        "--home", str(home),
        "--workspace-root", str(ws),
        "--wellmanifest-root", str(wm),
    ])
    assert rc_apply == 0

    rc_clean = sync_hosts_main([
        "--home", str(home),
        "--workspace-root", str(ws),
        "--wellmanifest-root", str(wm),
        "--check",
    ])
    assert rc_clean == 0


def test_maybe_auto_sync_respects_ci_guards_and_triggers_on_version_bump(tmp_path: Path) -> None:
    home, ws, wm = _setup_fake_host(tmp_path)

    # Skips in CI / pytest / opt-out env
    assert maybe_auto_sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3", env={"CI": "true"}) is None
    assert maybe_auto_sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3", env={"WELLMAN_NO_AUTO_HOST_SYNC": "1"}) is None
    assert not (wm / "STANDARDS.md").exists()

    # Clean host env -> auto-syncs on first run
    first = maybe_auto_sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3", env={})
    assert first is not None and first["status"] == "synced"
    assert read_synced_version(ws / "AGENTS.md") == "0.23.3"

    # Same version -> fast skipped no-op
    second = maybe_auto_sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3", env={})
    assert second is not None and second["skipped"] is True

    # New wellman version -> automatically updates all host configs
    third = maybe_auto_sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.24.0", env={})
    assert third is not None and third["status"] == "synced" and third["skipped"] is False
    assert read_synced_version(ws / "AGENTS.md") == "0.24.0"
    assert read_synced_version(home / ".config" / "opencode" / "AGENTS.md") == "0.24.0"


def test_ssot_block_placed_at_top_right_after_h1_even_in_large_agents_md(tmp_path: Path) -> None:
    home, ws, wm = _setup_fake_host(tmp_path)
    long_prose = "# Workspace Root\n\n" + ("Legacy policy paragraph.\n" * 300)
    (ws / "AGENTS.md").write_text(
        long_prose + "\n<!-- wellmanifest:standards-ssot:start -->\nold\n<!-- wellmanifest:standards-ssot:end -->\n",
        encoding="utf-8",
    )

    res = sync_host_agents(home=home, workspace_root=ws, wellmanifest_root=wm, version="0.23.3")
    assert res["status"] == "synced"
    updated = (ws / "AGENTS.md").read_text(encoding="utf-8")
    assert updated.startswith("# Workspace Root\n\n<!-- wellmanifest:standards-ssot:start wellman-version=0.23.3 -->")
    assert updated.find("wellmanifest:standards-ssot:start") < 100
    assert updated.count("wellmanifest:standards-ssot:start") == 1
    assert "Legacy policy paragraph." in updated


def _outputs(home: Path) -> dict[Path, tuple[bytes, int]]:
    return {
        path.relative_to(home): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in home.rglob("*")
        if path.is_file() and ".git" not in path.parts
    }


@pytest.mark.parametrize(
    "current,dependency,expected",
    [
        ("0.24.0", "0.23.7", "newer_version_present"),
        ("0.24.10", "0.24.9", "newer_version_present"),
        ("1.0.0", "1.0.0-rc.2", "newer_version_present"),
        ("1.0.0-rc.10", "1.0.0-rc.9", "newer_version_present"),
        ("1.0.0+build.2", "1.0.0+build.3", "up_to_date"),
        ("1.0.0", "dev", "invalid_version"),
    ],
)
def test_dependency_cannot_roll_back_any_host(tmp_path, current, dependency, expected):
    home, _, wm = _setup_fake_host(tmp_path)
    sync_host_agents(home=home, version=current)
    (wm / "repos.manifest").write_text("", encoding="utf-8")
    before = _outputs(home)
    result = maybe_auto_sync_host_agents(home=home, version=dependency, env={})
    assert result["skipped"] and result["status"] == expected
    assert result["previous_version"] == current
    assert result["targets"] == {}
    assert _outputs(home) == before


@pytest.mark.parametrize(
    "remaining",
    [
        "github/wellmanifest/AGENT-INVARIANTS.md",
        "github/wellmanifest/STANDARDS.md",
        ".config/opencode/AGENTS.md",
        ".cursor/rules/wellmanifest-standards-ssot.mdc",
        "github/subactor/AGENTS.md",
    ],
)
def test_newer_surviving_stamp_protects_partial_sync(tmp_path, remaining):
    home, ws, _ = _setup_fake_host(tmp_path)
    sync_host_agents(home=home, version="0.24.0")
    newer = (home / remaining).read_bytes()
    sync_host_agents(home=home, version="0.23.6")
    (home / remaining).write_bytes(newer)
    (ws / "AGENTS.md").write_text("# Root\n", encoding="utf-8")
    before = _outputs(home)
    result = sync_host_agents(home=home, version="0.23.7", if_version_changed=True)
    assert result["status"] == "newer_version_present"
    assert result["previous_version"] == "0.24.0"
    assert _outputs(home) == before


@pytest.mark.parametrize("stamp", ["release", "0.24", "0.24.0-rc.03", "1?2", ""])
def test_malformed_stamp_requires_explicit_repair(tmp_path, stamp):
    home, ws, _ = _setup_fake_host(tmp_path)
    root = ws / "AGENTS.md"
    root.write_text(
        f"{host_sync.START_PREFIX} wellman-version={stamp} -->\nold\n{host_sync.END_MARK}\n",
        encoding="utf-8",
    )
    before = _outputs(home)
    result = maybe_auto_sync_host_agents(home=home, version="0.24.0", env={})
    assert result["status"] == "invalid_version" and result["skipped"]
    assert _outputs(home) == before
    assert sync_host_agents(home=home, version="0.24.0")["status"] == "synced"
    assert read_synced_version(root) == "0.24.0"
    assert root.read_text(encoding="utf-8").count(host_sync.START_PREFIX) == 1


def test_conditional_sync_upgrades_prerelease_and_manual_sync_repairs_drift(tmp_path):
    home, _, wm = _setup_fake_host(tmp_path)
    sync_host_agents(home=home, version="0.24.0-rc.1")
    result = sync_host_agents(home=home, version="0.24.0", if_version_changed=True)
    assert result["status"] == "synced"
    index = wm / "STANDARDS.md"
    index.write_text("changed", encoding="utf-8")
    check = sync_host_agents(home=home, version="0.24.0", check_only=True)
    assert check["status"] == "drift_detected" and index.read_text() == "changed"
    assert sync_host_agents(home=home, version="0.24.0")["status"] == "synced"
    assert "custom-std" in index.read_text()


def test_explicit_conditional_cli_rejects_broken_stamps(tmp_path, capsys):
    home, ws, _ = _setup_fake_host(tmp_path)
    (ws / "AGENTS.md").write_text(
        f"{host_sync.START_PREFIX} wellman-version=unrecognized -->\n{host_sync.END_MARK}\n",
        encoding="utf-8",
    )
    before = _outputs(home)
    assert sync_hosts_main(["--home", str(home), "--if-version-changed", "--json"]) == 2
    assert "invalid_version" in capsys.readouterr().out
    assert _outputs(home) == before


@pytest.mark.skipif(os.name != "posix", reason="POSIX advisory directory locking")
def test_concurrent_sync_reads_the_stamp_inside_the_lock(tmp_path, monkeypatch):
    import fcntl
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    home, _, _ = _setup_fake_host(tmp_path)
    real_flock = fcntl.flock
    entered, release, contender = Event(), Event(), Event()

    def observe_lock(fd, op):
        if op & fcntl.LOCK_EX and entered.is_set():
            contender.set()
        return real_flock(fd, op)

    collect = host_sync.collect_standards

    def hold_first(root):
        if not entered.is_set():
            entered.set()
            assert release.wait(5)
        return collect(root)

    monkeypatch.setattr(fcntl, "flock", observe_lock)
    monkeypatch.setattr(host_sync, "collect_standards", hold_first)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(sync_host_agents, home=home, version="0.24.0")
        try:
            assert entered.wait(5)
            later = pool.submit(maybe_auto_sync_host_agents, home=home, version="0.23.7", env={})
            assert contender.wait(5)
        finally:
            release.set()
        assert first.result()["status"] == "synced"
        assert later.result()["status"] == "newer_version_present"
    assert read_synced_version(home / ".claude" / "CLAUDE.md") == "0.24.0"


def test_foreign_git_project_cannot_block_a_managed_host_upgrade(tmp_path):
    home, ws, _ = _setup_fake_host(tmp_path)
    repo_file = ws / "tracked-org" / "AGENTS.md"
    foreign = f"{host_sync.START_PREFIX} wellman-version=99.0.0 -->\n{host_sync.END_MARK}\n"
    repo_file.write_text(foreign, encoding="utf-8")
    assert maybe_auto_sync_host_agents(home=home, version="0.23.7", env={})["status"] == "synced"
    assert maybe_auto_sync_host_agents(home=home, version="0.24.0", env={})["status"] == "synced"
    assert repo_file.read_text(encoding="utf-8") == foreign


def test_module_dispatch_does_not_replace_a_newer_host(tmp_path, monkeypatch):
    from wellman import __main__ as entry

    home, _, _ = _setup_fake_host(tmp_path)
    sync_host_agents(home=home, version="0.24.0")
    before = _outputs(home)
    monkeypatch.setattr(host_sync, "WELLMAN_VERSION", "0.23.7")
    monkeypatch.setattr(host_sync.Path, "home", lambda: home)
    for key in ("CI", "GITHUB_ACTIONS", "PYTEST_CURRENT_TEST", "WELLMAN_NO_AUTO_HOST_SYNC"):
        monkeypatch.delenv(key, raising=False)
    calls = []
    monkeypatch.setattr(entry, "main", lambda args: calls.append(args) or 0)
    assert entry._dispatch(["check", "--json"]) == 0
    assert calls == [["check", "--json"]]
    assert _outputs(home) == before
