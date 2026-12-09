"""Tests for the local Validator secret-pattern parity rule."""

import shutil
from pathlib import Path

import pytest

from wellman.secret_parity_check import (
    BLIND_SPOT_CODE,
    OVER_BLOCKING_CODE,
    UNVERIFIED_CODE,
    check_validator_secret_parity,
    local_scanner,
    probe_documents,
    validator_keyword_exemptions,
    validator_markers,
    validator_scanner,
)

validator = pytest.importorskip("validator_agent.contract", reason="the Validator App is not installed")
REPOSITORY = Path(__file__).resolve().parents[1]
MANAGED_SCANNER = REPOSITORY / ".governance" / "governance_check.py"


def _write_scanner(root: Path, body: str) -> None:
    directory = root / ".governance"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "governance_check.py").write_text(body, encoding="utf-8")


def _install_managed_scanner(root: Path) -> None:
    directory = root / ".governance"
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy(MANAGED_SCANNER, directory / "governance_check.py")
    for dependency in ("ticket_activity.py", "repository_policy.py"):
        shutil.copy(REPOSITORY / ".governance" / dependency, directory / dependency)


def test_the_validator_patterns_are_read_from_the_installed_validator_app():
    markers = validator_markers(validator)
    exemptions = validator_keyword_exemptions(validator)
    assert markers is not None and exemptions is not None
    assert any(marker.endswith("=") for marker in markers)
    assert all(marker == marker.lower() for marker in markers)
    assert exemptions and all(name == name.lower() for name in exemptions)


def test_the_probe_corpus_follows_the_live_validator_vocabulary():
    markers = validator_markers(validator)
    exemptions = validator_keyword_exemptions(validator)
    probes = probe_documents(markers, exemptions)
    identifiers = {probe.identifier for probe in probes}
    assert identifiers
    for probe in probes:
        assert probe.content.count("synthetic-probe-value-0001") <= 1


def test_a_repository_without_a_local_scanner_is_not_compared(tmp_path):
    assert local_scanner(tmp_path) is None
    assert check_validator_secret_parity(tmp_path) == []


def test_scanners_that_agree_report_nothing(tmp_path):
    _write_scanner(
        tmp_path,
        "def probable_secret_fields(text, filename=''):\n"
        "    return ['token'] if 'synthetic-probe-value-0001' in text else []\n",
    )
    assert check_validator_secret_parity(tmp_path) == []


def test_a_local_blind_spot_is_reported(tmp_path):
    _write_scanner(
        tmp_path,
        "def probable_secret_fields(text, filename=''):\n"
        "    return []\n",
    )
    findings = check_validator_secret_parity(tmp_path)
    assert findings
    assert {finding.code for finding in findings} == {BLIND_SPOT_CODE}
    assert all(finding.severity == "ERROR" for finding in findings)


def test_a_local_over_blocking_shape_is_reported(tmp_path):
    _write_scanner(
        tmp_path,
        "def probable_secret_fields(text, filename=''):\n"
        "    return ['token']\n",
    )
    findings = check_validator_secret_parity(tmp_path)
    assert findings
    assert {finding.code for finding in findings} == {OVER_BLOCKING_CODE}
    assert all(finding.severity == "WARNING" for finding in findings)


@pytest.mark.skipif(not MANAGED_SCANNER.is_file(), reason="no managed governance checker")
def test_the_repository_local_scanner_and_the_validator_agree(tmp_path):
    _install_managed_scanner(tmp_path)
    findings = check_validator_secret_parity(tmp_path)
    assert [finding.code for finding in findings] == []


def test_a_missing_validator_app_is_reported_as_unverified(tmp_path, monkeypatch):
    _write_scanner(
        tmp_path,
        "def probable_secret_fields(text, filename=''):\n"
        "    return []\n",
    )
    monkeypatch.setattr("wellman.secret_parity_check.validator_scanner", lambda: None)
    findings = check_validator_secret_parity(tmp_path)
    assert [finding.code for finding in findings] == [UNVERIFIED_CODE]
    assert findings[0].severity == "WARNING"


def test_an_unrecognised_validator_contract_is_reported_as_unverified(tmp_path, monkeypatch):
    _write_scanner(
        tmp_path,
        "def probable_secret_fields(text, filename=''):\n"
        "    return []\n",
    )

    class Unrecognised:
        pass

    monkeypatch.setattr("wellman.secret_parity_check.validator_scanner", lambda: Unrecognised())
    findings = check_validator_secret_parity(tmp_path)
    assert [finding.code for finding in findings] == [UNVERIFIED_CODE]


def test_the_validator_scanner_is_loaded_from_the_installed_application():
    assert validator_scanner() is not None
