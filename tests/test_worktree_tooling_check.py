"""Tests for GOV-WORKTREE-TOOLING-005 (wellmanifest/wellman#182)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from wellman.worktree_tooling_check import FINDING_CODE, check_worktree_tooling

SHIPPED_QUALITY_GATE_HOOK = """#!/usr/bin/env bash
# Installed by scripts/quality-gate.sh --install
# quality-gate-installer: v2
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [[ -x "$here/pre-push.previous" ]]; then
  "$here/pre-push.previous" "$@" || exit $?
fi
primary="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
gate=""
for candidate in "$primary/scripts/quality-gate.sh" "$(git rev-parse --show-toplevel)/scripts/quality-gate.sh"; do
  [[ -x "$candidate" ]] && { gate="$candidate"; break; }
done
if [[ -z "$gate" ]]; then
  echo "quality-gate: scripts/quality-gate.sh not found in a checkout; skipping" >&2
  exit 0
fi
exec "$gate"
"""


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    run_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if env:
        run_env.update(env)
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
        env=run_env,
    )


def _init_repo(path: Path, *, commit_epoch: int | None = None) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    _git(path, "config", "user.name", "Test")
    _git(path, "config", "user.email", "test@example.invalid")
    env = None
    if commit_epoch is not None:
        stamp = str(commit_epoch)
        env = {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    (path / "README.md").write_text("# Fixture\n", encoding="utf-8")
    _git(path, "add", "README.md")
    _git(path, "commit", "-qm", "initial", env=env)


def test_repo_with_no_hooks_is_silent(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    assert check_worktree_tooling(tmp_path) == []


def test_shipped_quality_gate_hook_and_previous_hook_are_silent(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    hooks = tmp_path / ".git" / "hooks"
    hook = hooks / "pre-push"
    hook.write_text(SHIPPED_QUALITY_GATE_HOOK, encoding="utf-8")
    hook.chmod(0o755)
    previous = hooks / "pre-push.previous"
    previous.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    previous.chmod(0o755)

    assert check_worktree_tooling(tmp_path) == []


def test_embedded_worktree_path_in_hook_reports_error(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    hook = tmp_path / ".git" / "hooks" / "pre-push"
    hook.write_text(
        "#!/usr/bin/env bash\n"
        "# custom-installer: v1\n"
        'exec "/repo/.worktrees/ticket-001--x/scripts/quality-gate.sh"\n',
        encoding="utf-8",
    )
    hook.chmod(0o755)

    findings = check_worktree_tooling(tmp_path)
    assert len(findings) == 1
    assert findings[0].code == FINDING_CODE
    assert findings[0].severity == "ERROR"
    assert "hook embeds a worktree path; resolve at invocation time" in findings[0].message


def test_embedded_worktree_path_in_installed_script_reports_error(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    script = scripts / "quality-gate.sh"
    script.write_text(
        "#!/usr/bin/env bash\n"
        'python3 "$PWD/.worktrees/ticket-002--gate/scripts/check.py"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    hook = tmp_path / ".git" / "hooks" / "pre-push"
    hook.write_text(SHIPPED_QUALITY_GATE_HOOK, encoding="utf-8")
    hook.chmod(0o755)

    findings = check_worktree_tooling(tmp_path)
    assert len(findings) == 1
    assert findings[0].code == FINDING_CODE
    assert findings[0].severity == "ERROR"
    assert findings[0].path == "scripts/quality-gate.sh"


def test_missing_installer_marker_reports_error_unless_lock_verified(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    hooks_dir = tmp_path / ".githooks"
    hooks_dir.mkdir()
    hook = hooks_dir / "pre-push"
    hook.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(tmp_path, "config", "core.hooksPath", ".githooks")

    findings = check_worktree_tooling(tmp_path)
    assert len(findings) == 1
    assert findings[0].code == FINDING_CODE
    assert findings[0].severity == "ERROR"
    assert "versioned installer marker" in findings[0].message

    gov_dir = tmp_path / ".governance"
    gov_dir.mkdir()
    digest = hashlib.sha256(hook.read_bytes()).hexdigest()
    (gov_dir / "manifest.lock.json").write_text(
        json.dumps({"managedFiles": {".githooks/pre-push": digest}}),
        encoding="utf-8",
    )
    assert check_worktree_tooling(tmp_path) == []

    # Mutating a locked hook invalidates its pin and must report missing marker again.
    hook.write_text("#!/usr/bin/env bash\necho drifted\n", encoding="utf-8")
    drifted = check_worktree_tooling(tmp_path)
    assert len(drifted) == 1
    assert drifted[0].code == FINDING_CODE
    assert drifted[0].severity == "ERROR"


def test_dirty_staged_only_worktree_without_recovery_warns_then_errors_after_30_days(
    tmp_path: Path,
) -> None:
    now = time.time()
    _init_repo(tmp_path, commit_epoch=int(now - 2 * 86400))
    wt = tmp_path / ".worktrees" / "ticket-010--staged"
    wt.parent.mkdir(parents=True)
    _git(tmp_path, "worktree", "add", "-q", "-b", "ticket/010-staged", str(wt))

    # Staged-only change (plain `git diff` would return empty output).
    (wt / "README.md").write_text("# Staged change\n", encoding="utf-8")
    _git(wt, "add", "README.md")

    recent = check_worktree_tooling(tmp_path, now=now)
    assert len(recent) == 1
    assert recent[0].code == FINDING_CODE
    assert recent[0].severity == "WARNING"
    assert "ticket-010--staged" in recent[0].message

    # More than 30 days later, the same unrecovered dirty worktree escalates to ERROR.
    stale = check_worktree_tooling(tmp_path, now=now + 31 * 86400)
    assert len(stale) == 1
    assert stale[0].code == FINDING_CODE
    assert stale[0].severity == "ERROR"

    # A prefix collision (ticket-0102) must NOT suppress ticket-010.
    recovery = tmp_path / ".subactor" / "recovery"
    recovery.mkdir(parents=True)
    (recovery / "ticket-0102-unrelated.patch").write_text("diff\n", encoding="utf-8")
    assert len(check_worktree_tooling(tmp_path, now=now)) == 1

    # Matching recovery artifact silences the finding.
    nested = recovery / "worktree-finish"
    nested.mkdir()
    (nested / "ticket-010-staged.patch").write_text("diff\n", encoding="utf-8")
    assert check_worktree_tooling(tmp_path, now=now) == []
