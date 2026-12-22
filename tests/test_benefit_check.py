"""Wellman translates benefit findings and never fails for missing evidence (ticket-205)."""
import sys
from types import SimpleNamespace

import pytest

from wellman.benefit_check import CODE, UNCHECKED_CODE, check_known_causes


def _install(monkeypatch, check_project):
    monkeypatch.setitem(sys.modules, "benefit", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "benefit.check", SimpleNamespace(check_project=check_project))


def _item(level, code):
    return SimpleNamespace(level=level, code=code, message="needs base>=2, but 1.0 is installed", fix="pip install 'base>=2'")


@pytest.mark.parametrize("level, severity", [("must", "ERROR"), ("should", "WARNING")])
def test_levels_become_severities(monkeypatch, tmp_path, level, severity):
    _install(monkeypatch, lambda root: SimpleNamespace(findings=[_item(level, "VERSION_CONFLICT")], skipped=[]))
    (finding,) = check_known_causes(tmp_path)
    assert (finding.code, finding.severity) == (CODE, severity)
    assert finding.message.startswith("VERSION_CONFLICT: needs base>=2")
    assert finding.remediation == "pip install 'base>=2'"


def test_a_clean_project_has_no_findings(monkeypatch, tmp_path):
    _install(monkeypatch, lambda root: SimpleNamespace(findings=[], skipped=[]))
    assert check_known_causes(tmp_path) == []


def test_missing_evidence_is_information(monkeypatch, tmp_path):
    def broken(root):
        raise OSError("private path")

    monkeypatch.setitem(sys.modules, "benefit.check", None)
    missing = check_known_causes(tmp_path)
    _install(monkeypatch, broken)
    failed = check_known_causes(tmp_path)
    _install(monkeypatch, lambda root: SimpleNamespace(findings=[], skipped=["no .venv"]))
    skipped = check_known_causes(tmp_path)
    for findings in (missing, failed, skipped):
        assert [(f.code, f.severity) for f in findings] == [(UNCHECKED_CODE, "INFO")]
    assert "private path" not in failed[0].message and "no .venv" in skipped[0].message
