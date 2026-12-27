"""Wellman delegates report rules to the pinned wellmanifest/report checker."""

import json
import subprocess

import pytest

from wellman import report_pack_checker as pack
from wellman.registry import STANDARDS_CATALOG


def git(root, *arguments):
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", "-C", str(root), *identity, *arguments], check=True, capture_output=True, text=True).stdout.strip()


CHECKER = """import json, sys
name = sys.argv[1]
value = json.load(open(name))
if value.get("crash"):
    raise SystemExit("broken")
bad = value.get("bad")
print(json.dumps({"findings": [{"code": "RPT-TEST-001", "message": "bad"}] if bad else []}))
raise SystemExit(1 if bad else 0)
"""


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    standard = tmp_path / "wellmanifest" / "report"
    for folder in ("operations", "models"):
        (standard / folder).mkdir(parents=True)
    (standard / "operations" / "conformance.py").write_text(CHECKER)
    (standard / "models" / "x.json").write_text("{}")
    git(tmp_path, "init", "-q", str(standard))
    git(standard, "add", ".")
    git(standard, "commit", "-qm", "standard")
    monkeypatch.setattr(pack, "REPORT_STANDARD_REVISION", git(standard, "rev-parse", "HEAD"))
    monkeypatch.delenv(pack.SOURCE_ENVIRONMENT, raising=False)
    # Local changes must not matter: the pinned commit is used.
    (standard / "operations" / "conformance.py").write_text("raise SystemExit(9)")
    root = tmp_path / "owner" / "repo"
    (root / "docs").mkdir(parents=True)
    git(tmp_path, "init", "-q", str(root))
    return root


def add(root, name, **value):
    (root / "docs" / name).write_text(json.dumps(value))
    git(root, "add", ".")


def test_repository_without_reports_has_no_finding(workspace):
    add(workspace, "other.report.json", schema="cad.tessellation/v1", bad=True)
    assert pack.check_report_pack(workspace) == []


def test_new_reports_block_and_published_v1_reports_warn(workspace):
    add(workspace, "good.report.json", schema="wellmanifest.report/manifest/v2")
    add(workspace, "new.report.json", schema="wellmanifest.report/manifest/v2", bad=True)
    add(workspace, "old.report.json", schema="wellmanifest.report/manifest/v1", bad=True)
    found = {f.path: (f.code, f.severity) for f in pack.check_report_pack(workspace)}
    assert found == {
        "docs/new.report.json": ("GOV-REPORT-CONFORMANCE", "ERROR"),
        "docs/old.report.json": ("GOV-REPORT-CONFORMANCE", "WARNING"),
    }


def test_a_check_that_did_not_run_is_not_a_pass(workspace, monkeypatch):
    add(workspace, "crash.report.json", schema="wellmanifest.report/manifest/v2", crash=True)
    assert [f.code for f in pack.check_report_pack(workspace)] == ["GOV-REPORT-NOT-RUN"]
    monkeypatch.setenv(pack.SOURCE_ENVIRONMENT, str(workspace))
    (finding,) = pack.check_report_pack(workspace)
    assert (finding.code, finding.severity) == ("GOV-REPORT-NOT-RUN", "WARNING")
    assert "NOT_RUN: 1" in finding.message


def test_registry_names_the_real_schema_files():
    assert STANDARDS_CATALOG["wellmanifest/report"].schemas == pack.REPORT_SCHEMAS
