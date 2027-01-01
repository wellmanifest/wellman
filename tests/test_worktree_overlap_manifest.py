"""Verify the portable worktree audit and legacy manifest handling."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from wellman._bundled import ticket_activity, worktree_overlap_check as overlap
from wellman.runner import _adopted_checker

ROOT = Path(__file__).resolve().parents[1]


def test_active_statuses_skips_legacy_wellman_manifest_without_ticket(tmp_path: Path) -> None:
    manifest = tmp_path / ".governance" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "schema": "wellmanifest.manifest/v1",
                "standard": {"id": "profile:baseline", "version": "0.24.0"},
            }
        ),
        encoding="utf-8",
    )

    assert overlap.active_statuses(tmp_path) == set()


def test_active_statuses_fails_closed_for_malformed_ticket_contract(tmp_path: Path) -> None:
    manifest = tmp_path / ".governance" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "schema": "wellmanifest.manifest/v1",
                "ticket": {"activeStatuses": []},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(overlap.AuditError, match="no valid activeStatuses"):
        overlap.active_statuses(tmp_path)


def test_active_statuses_fails_closed_for_other_schema_without_ticket(tmp_path: Path) -> None:
    manifest = tmp_path / ".governance" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps({"schema": "wellmanifest.manifest/v2"}),
        encoding="utf-8",
    )

    with pytest.raises(overlap.AuditError, match="ticket status registry is invalid"):
        overlap.active_statuses(tmp_path)


def test_active_statuses_reads_valid_ticket_contract(tmp_path: Path) -> None:
    manifest = tmp_path / ".governance" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "schema": "wellmanifest.manifest/v1",
                "ticket": {"activeStatuses": ["IN_PROGRESS", "BLOCKED"]},
            }
        ),
        encoding="utf-8",
    )

    assert overlap.active_statuses(tmp_path) == {"IN_PROGRESS", "BLOCKED"}


@pytest.mark.parametrize("name", ["worktree_overlap_check.py", "worktree_path_check.py", "ticket_activity.py"])
def test_portable_checker_matches_approved_reader_set(tmp_path: Path, name: str) -> None:
    relative = ".governance/worktree_overlap_check.py"
    checker = _adopted_checker(tmp_path, relative)
    assert checker == Path(overlap.__file__).resolve()
    pins = json.loads((ROOT / ".governance/manifest.lock.json").read_text())["managedFiles"]
    assert hashlib.sha256(checker.with_name(name).read_bytes()).hexdigest() == pins[f".governance/{name}"]


def test_squashed_peer_needs_a_release_and_matching_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retained, released peer is safe only while its contribution remains intact."""
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    ):
        monkeypatch.delenv(key, raising=False)

    main = tmp_path.resolve() / "repo"
    main.mkdir()

    def git(cwd: Path, *args: str) -> str:
        return subprocess.check_output(["git", "-C", str(cwd), *args], text=True).strip()

    git(main, "init", "-q", "-b", "main")
    git(main, "config", "user.email", "test@example.invalid")
    git(main, "config", "user.name", "Test")
    git(main, "remote", "add", "origin", "https://github.com/example/project.git")
    (main / ".gitignore").write_text("/.worktrees/\n/.subactor/\n")
    (main / ".governance").mkdir()
    for name in ("manifest.json", "ticket-activity.json"):
        (main / ".governance" / name).write_bytes((ROOT / ".governance" / name).read_bytes())
    (main / "VERSION").write_text("1\n")
    git(main, "add", ".")
    git(main, "commit", "-qm", "base")
    base = git(main, "rev-parse", "HEAD")
    peer = main / ".worktrees/ticket-001--first"
    git(main, "worktree", "add", "-q", "-b", "ticket/001-first", str(peer))
    ticket = peer / "project/ticket-001"
    ticket.mkdir(parents=True)
    (ticket / "README.md").write_text("# ticket-001\n- **Status**: IN_PROGRESS\n")
    intent = {
        "schema": "new-project.intent/v3",
        "ticket": "ticket-001",
        "summary": "First change",
        "workstream": "application",
        "allowedPaths": ["project/ticket-001/**", "VERSION"],
        "forbiddenPaths": [],
        "stacks": [],
        "dependsOn": [],
        "conflictsWith": [],
        "integrationTicket": None,
    }
    (ticket / "intent.json").write_text(json.dumps(intent))
    (peer / "VERSION").write_text("2\n")
    git(peer, "add", ".")
    git(peer, "commit", "-qm", "first")
    head = git(peer, "rev-parse", "HEAD")
    git(main, "merge", "--squash", "ticket/001-first")
    git(main, "commit", "-qm", "squashed")
    landed = git(main, "rev-parse", "HEAD")
    assert landed != head
    git(main, "update-ref", "refs/remotes/origin/main", landed)
    current = main / ".worktrees/ticket-002--second"
    git(main, "worktree", "add", "-q", "-b", "ticket/002-second", str(current))
    (current / "VERSION").write_text("3\n")

    def contested() -> bool:
        reader = overlap.inspect_checkout
        return "VERSION" in overlap.contested_paths(reader(peer, ()), reader(current, ()), ())

    assert contested()
    receipt = ticket_activity.record(
        main,
        {
            "receiptRef": "receipt:test/001",
            "ticket": "ticket-001",
            "outcome": "merged",
            "headSha": head,
            "terminalSha": landed,
            "targetBranch": "main",
            "occurredAt": "2026-01-01T10:00:00Z",
        },
    )
    assert contested()
    lease = main / ".subactor/leases" / (peer.name + ".json")
    lease.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": "wellmanifest.change-lease/v1",
        "leaseId": "allocation-" + peer.name,
        "repositoryRef": "example/project",
        "targetBranch": "main",
        "ticketId": "ticket-001",
        "workstream": "application",
        "scopeHash": "a" * 64,
        "branchRef": "refs/heads/ticket/001-first",
        "worktreeId": peer.name,
        "ownerActor": "agent:test",
        "ownerSession": "test",
        "phase": "released",
        "leaseRevision": 3,
        "fencingToken": 3,
        "issuedAt": "2026-01-01T09:00:00Z",
        "heartbeatAt": "2026-01-01T10:00:00Z",
        "expiresAt": "2026-01-01T11:00:00Z",
        "headSha": base,
        "pullRequest": None,
        "validatorRunId": None,
        "publicationFrozen": False,
        "planHash": "b" * 64,
        "previousReceiptRef": "receipt:test/release",
        "eventSequence": 3,
    }
    for invalid in ({"phase": "claimed"}, {"repositoryRef": "other/project"}):
        lease.write_text(json.dumps({**record, **invalid}))
        assert contested()
    lease.write_text(json.dumps(record))
    evidence = (lease.read_bytes(), receipt.read_bytes(), git(main, "show-ref"))
    assert not contested()
    assert evidence == (lease.read_bytes(), receipt.read_bytes(), git(main, "show-ref"))
    receipt.unlink()
    assert contested()
    receipt.write_bytes(evidence[1])
    assert not contested()
    (peer / "untracked").write_text("still in use")
    assert contested()
