"""Unit tests for wellmanifest/plesk S1 contract validation (PLF-29708)."""

from __future__ import annotations

import json
from pathlib import Path

from wellman.plesk_pack_checker import check_plesk_pack
from wellman.runner import ConformanceRunner


def _valid_operation(*, effect: str = "read", approval: dict | None = None) -> dict:
    doc = {
        "schema": "wellmanifest.plesk/operation/v1",
        "operationId": "op-dns-check-001",
        "method": "rest-v2",
        "actor": "admin-api-key",
        "effect": effect,
        "target": {"host": "panel.example.com", "domain": "example.com"},
        "verification": [{"kind": "dns-authoritative", "result": "pass"}],
        "evidence": {"receipt": "receipt://plesk/op-dns-check-001"},
    }
    if approval is not None:
        doc["approval"] = approval
    return doc


def test_missing_plesk_contracts_reports_error(tmp_path: Path) -> None:
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/plesk")
    assert [f.code for f in findings] == ["GOV-PLESK-MISSING"]


def test_valid_operation_and_policy_pass(tmp_path: Path) -> None:
    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "plesk-operation.json").write_text(
        json.dumps(_valid_operation(effect="root", approval={"required": True, "approvedBy": "owner"})),
        encoding="utf-8",
    )
    (tmp_path / "policy.json").write_text(
        json.dumps({
            "schema": "wellmanifest.plesk/policy/v1",
            "standard": "wellmanifest/plesk",
            "version": "0.1.1",
            "controlPlanes": {"rest-v2": {"base": "https://host:8443/api/v2"}},
            "requirements": [{"id": "PLS-001"}],
        }),
        encoding="utf-8",
    )
    assert check_plesk_pack(tmp_path) == []


def test_root_effect_without_approval_fails(tmp_path: Path) -> None:
    target = tmp_path / "tls.plesk.json"
    target.write_text(json.dumps(_valid_operation(effect="root")), encoding="utf-8")
    codes = {f.code for f in check_plesk_pack(tmp_path)}
    assert "GOV-PLESK-APPROVAL-REQUIRED" in codes


def test_invalid_method_actor_effect_and_unknown_schema_fail_closed(tmp_path: Path) -> None:
    op = _valid_operation()
    op["method"] = "raw-db"
    op["actor"] = "nobody"
    op["effect"] = "destroy"
    (tmp_path / "bad.plesk.json").write_text(json.dumps(op), encoding="utf-8")
    (tmp_path / "plesk.json").write_text(json.dumps({"schema": "wellmanifest.plesk/v99"}), encoding="utf-8")
    codes = {f.code for f in check_plesk_pack(tmp_path)}
    assert {
        "GOV-PLESK-METHOD-INVALID",
        "GOV-PLESK-ACTOR-INVALID",
        "GOV-PLESK-EFFECT-INVALID",
        "GOV-PLESK-SCHEMA-UNKNOWN",
    }.issubset(codes)


def test_duplicate_json_keys_fail_closed(tmp_path: Path) -> None:
    (tmp_path / "plesk.json").write_text(
        '{"schema":"wellmanifest.plesk/policy/v1","schema":"wellmanifest.plesk/policy/v1"}',
        encoding="utf-8",
    )
    codes = {f.code for f in check_plesk_pack(tmp_path)}
    assert codes == {"GOV-PLESK-CONTRACT-INVALID"}
