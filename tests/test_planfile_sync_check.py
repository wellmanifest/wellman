"""Tests for the Planfile GitHub sync binding rule."""

from pathlib import Path

import pytest

from wellman.planfile_sync_check import (
    BINDING_CODE,
    ENQUEUE_CODE,
    check_planfile_github_sync,
    github_slug,
    origin_slug,
)


@pytest.mark.parametrize("remote,expected", [
    ("git@github.com:wellmanifest/wellman.git", "wellmanifest/wellman"),
    ("https://github.com/wellmanifest/wellman.git", "wellmanifest/wellman"),
    ("https://github.com/wellmanifest/wellman", "wellmanifest/wellman"),
    ("ssh://git@github.com/wellmanifest/wellman.git", "wellmanifest/wellman"),
    ("git@gitlab.com:wellmanifest/wellman.git", None),
    ("https://example.com/wellmanifest/wellman.git", None),
    ("/srv/git/wellman.git", None),
    ("", None),
])
def test_only_github_remotes_resolve_to_a_repository_slug(remote, expected):
    assert github_slug(remote) == expected


def test_the_origin_remote_resolves_through_git(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", "git@github.com:owner/repo.git"],
        check=True,
    )
    assert origin_slug(tmp_path) == "owner/repo"


def _planfile_store(root: Path, document: str = "") -> None:
    directory = root / ".planfile"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "config.yaml").write_text("project: example\n", encoding="utf-8")
    if document:
        (directory / "github.planfile.yaml").write_text(document, encoding="utf-8")


def test_a_repository_without_a_planfile_store_is_not_checked(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    assert check_planfile_github_sync(tmp_path) == []


def test_a_local_only_planfile_store_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(tmp_path)
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [BINDING_CODE]
    assert findings[0].severity == "ERROR"
    assert "owner/repo" in findings[0].message


def test_the_binding_must_name_the_repository_the_remote_publishes_to(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: other/project\n    sync:\n      enqueue_on_done: true\n",
    )
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [BINDING_CODE]
    assert "other/project" in findings[0].message


def test_completed_tickets_must_be_enqueued_for_synchronization(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: owner/repo\n",
    )
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [ENQUEUE_CODE]
    assert findings[0].severity == "ERROR"


def test_a_bound_and_enqueued_store_reports_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: owner/repo\n    sync:\n      enqueue_on_done: true\n",
    )
    assert check_planfile_github_sync(tmp_path) == []


def test_a_repository_without_a_github_remote_is_not_checked(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: None)
    _planfile_store(tmp_path)
    assert check_planfile_github_sync(tmp_path) == []


def test_an_unreadable_integration_document_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(tmp_path, "integrations: [unclosed\n")
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [BINDING_CODE]
    assert "github.planfile.yaml" in findings[0].path
