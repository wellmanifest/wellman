"""Wellman delegates stream rules to the pinned wellmanifest/logs checker."""

import subprocess

import pytest

from wellman import logs_pack_checker as pack


def git(root, *arguments):
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", "-C", str(root), *identity, *arguments], check=True, capture_output=True, text=True).stdout.strip()


CHECKER = """import json, pathlib, sys
assert sys.argv[1] == "streams"
text = (pathlib.Path(sys.argv[3]) / "logs/app.jsonl").read_text().strip()
if text == "crash":
    raise SystemExit("broken")
print(json.dumps({"findings": [] if text == "good" else [{"rule": text, "path": "logs", "message": "m"}]}))
"""


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    source = tmp_path / "wellmanifest" / "logs"
    (source / "standard").mkdir(parents=True)
    checker = source / "standard" / "logs_check.py"
    checker.write_text(CHECKER)
    git(tmp_path, "init", "-q", str(source))
    git(source, "add", ".")
    git(source, "commit", "-qm", "standard")
    monkeypatch.setattr(pack, "LOGS_STANDARD_REVISION", git(source, "rev-parse", "HEAD"))
    monkeypatch.delenv(pack.SOURCE_ENVIRONMENT, raising=False)
    checker.write_text("raise SystemExit(9)")  # The pinned commit is used, not this change.
    root = tmp_path / "owner" / "repo"
    (root / "logs").mkdir(parents=True)
    git(tmp_path, "init", "-q", str(root))
    return root


def result(root, text):
    (root / "logs" / "app.jsonl").write_text(text + "\n")
    git(root, "add", ".")
    return [(f.code, f.severity) for f in pack.check_logs_pack(root)]


def test_no_stream_and_valid_stream_have_no_finding(workspace):
    assert pack.check_logs_pack(workspace) == []
    assert result(workspace, "good") == []


def test_broken_chain_blocks_and_old_layout_warns(workspace):
    assert result(workspace, "LOGS-EVENT-CHAIN") == [("GOV-LOGS-CONFORMANCE", "ERROR")]
    assert result(workspace, pack.LAYOUT_RULE) == [("GOV-LOGS-CONFORMANCE", "WARNING")]


def test_a_check_that_did_not_run_is_not_a_pass(workspace, monkeypatch):
    assert result(workspace, "crash") == [("GOV-LOGS-NOT-RUN", "WARNING")]
    monkeypatch.setattr(pack, "LOGS_STANDARD_REVISION", "0" * 40)
    assert result(workspace, "good") == [("GOV-LOGS-NOT-RUN", "WARNING")]
