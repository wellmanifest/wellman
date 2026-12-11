"""STD-04: exact-head check attestations; missing or stale evidence blocks release."""

from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path

import pytest

from wellman import __version__
from wellman.check_attestation import (
    BLOCKED_EXIT,
    AttestationBlocked,
    attest,
    build_attestation,
    canonical_digest,
    exact_subject,
    main,
    verify,
)

HEAD = "a" * 40
TREE = "b" * 40
FINDING_WARNING = {"code": "X-1", "message": "advisory", "severity": "WARNING", "path": "a.py", "remediation": ""}
FINDING_ERROR = {"code": "X-2", "message": "broken", "severity": "ERROR", "path": "b.py", "remediation": "fix"}


def _git(root: Path, *args: str) -> str:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.run(["git", *args], cwd=root, env=environment, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()
    _git(root, "init", "--quiet", "--initial-branch=main")
    _git(root, "config", "user.name", "fixture")
    _git(root, "config", "user.email", "fixture@example.invalid")
    _git(root, "remote", "add", "origin", "https://github.com/example/project.git")
    (root / ".gitignore").write_text("dist/\nbuild/\n*.egg-info/\n", encoding="utf-8")
    (root / "README.md").write_text("fixture\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "--quiet", "-m", "base")
    return root


def _document(findings=(FINDING_WARNING,), **subject) -> dict:
    return build_attestation({"repository": "example/project", "headSha": HEAD, "treeSha": TREE, **subject},
                             list(findings), scope="implemented-checks", tool_version="1.0.0",
                             created_at="2026-12-11T12:00:00Z")


def test_valid_evidence_admits_the_release() -> None:
    assert verify(_document(), head=HEAD, tree=TREE, scope="implemented-checks", tool_version="1.0.0") == []


def test_findings_order_does_not_change_the_evidence() -> None:
    first = _document(findings=(FINDING_WARNING, FINDING_ERROR))
    second = _document(findings=(FINDING_ERROR, FINDING_WARNING))
    assert first == second


def _codes(reasons: list[dict]) -> set[str]:
    return {reason["code"] for reason in reasons}


def test_missing_evidence_blocks_the_release() -> None:
    assert _codes(verify(None, head=HEAD)) == {"WELLMAN-EVIDENCE-001"}


@pytest.mark.parametrize("mutate", [
    lambda document: document.pop("subject"),
    lambda document: document.update(approval=True),
    lambda document: document.update(schema="wellman.check-attestation/v2"),
    lambda document: document["subject"].update(headSha="main"),
    lambda document: document.update(unreadable="Expecting value"),
])
def test_malformed_evidence_blocks_the_release(mutate) -> None:
    document = _document()
    mutate(document)
    assert _codes(verify(document, head=HEAD)) == {"WELLMAN-EVIDENCE-002"}


@pytest.mark.parametrize("mutate", [
    lambda document: document["findings"].clear(),
    lambda document: document["result"].update(warningCount=0),
    lambda document: document.update(scope="wellmanifest/logs"),
    lambda document: document["subject"].update(repository="other/project"),
])
def test_tampered_evidence_blocks_the_release(mutate) -> None:
    document = _document()
    mutate(document)
    assert "WELLMAN-EVIDENCE-003" in _codes(verify(document, head=HEAD))


def test_recomputed_digest_cannot_hide_a_removed_error() -> None:
    document = _document(findings=(FINDING_WARNING, FINDING_ERROR))
    document["findings"] = [FINDING_WARNING]
    body = {key: value for key, value in document.items() if key != "evidenceDigest"}
    document["evidenceDigest"] = canonical_digest(body)
    assert "WELLMAN-EVIDENCE-003" in _codes(verify(document, head=HEAD))


def test_stale_evidence_blocks_the_release() -> None:
    document = _document()
    assert _codes(verify(document, head="c" * 40)) == {"WELLMAN-EVIDENCE-004"}
    assert _codes(verify(document, head=HEAD, tree="d" * 40)) == {"WELLMAN-EVIDENCE-004"}


def test_failing_checks_block_the_release() -> None:
    document = _document(findings=(FINDING_WARNING, FINDING_ERROR))
    assert document["result"]["valid"] is False
    assert _codes(verify(document, head=HEAD)) == {"WELLMAN-EVIDENCE-005"}


def test_wrong_scope_or_tool_blocks_the_release() -> None:
    document = _document()
    assert _codes(verify(document, head=HEAD, scope="wellmanifest/logs")) == {"WELLMAN-EVIDENCE-006"}
    assert _codes(verify(document, head=HEAD, tool_version="2.0.0")) == {"WELLMAN-EVIDENCE-006"}


def test_exact_subject_binds_head_tree_and_repository(repository: Path) -> None:
    subject = exact_subject(repository)
    assert subject == {"repository": "example/project", "headSha": _git(repository, "rev-parse", "HEAD"),
                       "treeSha": _git(repository, "rev-parse", "HEAD^{tree}")}


@pytest.mark.parametrize(("change", "code"), [
    (lambda root: (root / "README.md").write_text("edited\n", encoding="utf-8"), "WELLMAN-ATTEST-002"),
    (lambda root: (root / "new.py").write_text("x = 1\n", encoding="utf-8"), "WELLMAN-ATTEST-002"),
    (lambda root: (root / "dist").mkdir(), "WELLMAN-ATTEST-003"),
    (lambda root: (root / "pkg.egg-info").mkdir(), "WELLMAN-ATTEST-003"),
])
def test_only_a_pristine_checkout_can_be_attested(repository: Path, change, code: str) -> None:
    change(repository)
    with pytest.raises(AttestationBlocked) as raised:
        exact_subject(repository)
    assert raised.value.code == code


def test_attest_and_verify_round_trip_through_the_cli(repository: Path, tmp_path: Path, capsys) -> None:
    output = tmp_path / "attestation.json"
    status = main(["attest", "--root", str(repository), "--output", str(output)])
    document = json.loads(output.read_text(encoding="utf-8"))
    assert status == (0 if document["result"]["valid"] else 1)
    assert document["subject"]["headSha"] == _git(repository, "rev-parse", "HEAD")
    assert document["tool"]["version"] == __version__
    capsys.readouterr()
    expected = 0 if document["result"]["valid"] else 1
    assert main(["verify", "--attestation", str(output), "--root", str(repository),
                 "--tool-version", __version__]) == expected

    (repository / "CHANGELOG.md").write_text("next\n", encoding="utf-8")
    _git(repository, "add", ".")
    _git(repository, "commit", "--quiet", "-m", "next")
    assert main(["verify", "--attestation", str(output), "--root", str(repository)]) == 1
    assert "WELLMAN-EVIDENCE-004" in capsys.readouterr().err
    assert main(["verify", "--attestation", str(tmp_path / "missing.json"), "--root", str(repository)]) == 1
    assert "WELLMAN-EVIDENCE-001" in capsys.readouterr().err


def test_cli_refuses_to_attest_a_dirty_checkout(repository: Path, tmp_path: Path, capsys) -> None:
    (repository / "dist").mkdir()
    assert main(["attest", "--root", str(repository), "--output", str(tmp_path / "a.json")]) == BLOCKED_EXIT
    assert "WELLMAN-ATTEST-003" in capsys.readouterr().err
    assert not (tmp_path / "a.json").exists()


def test_attest_detects_a_checkout_that_changes_during_the_checks(repository: Path, monkeypatch) -> None:
    import wellman.runner

    class MutatingRunner:
        def __init__(self, root):
            self.root = Path(root)

        def run_all(self):
            (self.root / "late.txt").write_text("x", encoding="utf-8")
            return []

    monkeypatch.setattr(wellman.runner, "ConformanceRunner", MutatingRunner)
    with pytest.raises(AttestationBlocked) as raised:
        attest(repository)
    assert raised.value.code == "WELLMAN-ATTEST-002"


def test_attestation_round_trip_keeps_digests_stable() -> None:
    document = _document()
    clone = json.loads(json.dumps(document))
    assert verify(clone, head=HEAD) == []
    assert copy.deepcopy(clone) == document
