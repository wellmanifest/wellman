"""Tests for the runtime and deployment drift status rule."""

import json
from pathlib import Path

from wellman.runtime_drift_check import (
    DIGEST_CODE,
    REVISION_CODE,
    VERSION_CODE,
    check_runtime_drift,
    inspect_runtime_drift,
)

PLACEHOLDER = "sha256:" + ("0" * 64)


def _descriptor(root: Path, **overrides) -> None:
    document = {
        "schema": "wellmanifest.deployment/v1",
        "version": "1.2.3",
        "source": {
            "ref": "main",
            "repository": "https://github.com/owner/repo",
            "artifactDigest": "sha256:" + ("a" * 64),
            "entrypoint": "src/app.py",
        },
        "target": {
            "bindingRef": "fleet:owner-repo",
            "bindingDigest": "sha256:" + ("b" * 64),
        },
    }
    for section, values in overrides.items():
        document[section].update(values)
    (root / "deployment.json").write_text(json.dumps(document), encoding="utf-8")
    (root / "VERSION").write_text("1.2.3\n", encoding="utf-8")


def test_a_repository_without_a_descriptor_declares_no_drift(tmp_path):
    findings = check_runtime_drift(tmp_path)
    posture = inspect_runtime_drift(tmp_path)
    assert findings == []
    assert posture["declared"] is False
    assert posture["status"] == "not_declared"


def test_a_matching_descriptor_reports_no_drift(tmp_path):
    _descriptor(tmp_path)
    findings = check_runtime_drift(tmp_path)
    posture = inspect_runtime_drift(tmp_path)
    assert findings == []
    assert posture["status"] == "verified"
    assert posture["version"]["matches"] is True


def test_an_unknown_source_revision_is_reported(tmp_path):
    _descriptor(tmp_path, source={"revision": "0" * 40})
    findings = check_runtime_drift(tmp_path)
    assert [finding.code for finding in findings] == [REVISION_CODE]
    assert findings[0].severity == "WARNING"
    assert inspect_runtime_drift(tmp_path)["status"] == "drift_detected"


def test_a_version_mismatch_is_reported(tmp_path):
    _descriptor(tmp_path)
    (tmp_path / "VERSION").write_text("2.0.0\n", encoding="utf-8")
    findings = check_runtime_drift(tmp_path)
    assert [finding.code for finding in findings] == [VERSION_CODE]
    assert findings[0].severity == "WARNING"


def test_placeholder_digests_are_reported_instead_of_skipped(tmp_path):
    _descriptor(
        tmp_path,
        source={"artifactDigest": PLACEHOLDER},
        target={"bindingDigest": PLACEHOLDER},
    )
    findings = check_runtime_drift(tmp_path)
    assert [finding.code for finding in findings] == [DIGEST_CODE]
    assert findings[0].severity == "WARNING"
    posture = inspect_runtime_drift(tmp_path)
    assert posture["status"] == "unverifiable"
    assert posture["artifact_digest"]["placeholder"] is True
    assert posture["binding_digest"]["placeholder"] is True


def test_an_unreadable_descriptor_is_reported(tmp_path):
    (tmp_path / "deployment.json").write_text("{not json", encoding="utf-8")
    findings = check_runtime_drift(tmp_path)
    assert [finding.code for finding in findings] == [REVISION_CODE]
    assert findings[0].severity == "ERROR"
