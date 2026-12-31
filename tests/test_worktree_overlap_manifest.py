"""Tests for legacy wellmanifest.manifest/v1 handling in bundled worktree_overlap_check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wellman._bundled import worktree_overlap_check as overlap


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
