"""Unit tests for wellmanifest/mcp contract validation (PLF-008)."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from wellman.mcp_pack_checker import check_mcp_pack
from wellman.runner import ConformanceRunner


NOW = datetime(2026, 12, 22, 16, 0, 0, tzinfo=timezone.utc)


def _valid_registry(*, available: bool = False, expires_at: str = "2026-10-22T00:00:00Z", deployment_revision: str = "not-observed") -> dict:
    op = {
        "id": "route_candidates",
        "uri": "proc://uri-router/query/route",
        "description": "Rank candidate URI processes for a query.",
        "owner": "dockuri/uri-router-rs",
        "effect": "pure",
        "available": available,
        "deploymentRevision": deployment_revision,
        "inputSchema": {"type": "object"},
        "outputSchema": {"type": "object"},
    }
    if not available:
        op["unavailableReason"] = "Example only: verify deployed runtime before enrollment"
    return {
        "schema": "wellmanifest.mcp/registry/v1",
        "revision": "example-not-enrolled",
        "expiresAt": expires_at,
        "operations": [op],
    }


def _valid_config() -> dict:
    return {
        "schema": "wellmanifest.mcp/config/v1",
        "catalog": ".governance/mcp-registry.json",
        "journal": ".subactor/mcp-journal.jsonl",
        "execution_timeout": 30,
        "allowed_uris": ["proc://uri-router/query/route"],
        "decision": {
            "endpoint": "http://127.0.0.1:11435",
            "model": "qwen2.5:0.5b",
            "backend": "ollama",
            "timeout": 15,
            "threshold": 0.6,
            "margin": 0.1,
        },
        "dockuri": {
            "command": "dockuri-mcp-gateway",
            "args": ["--stdio"],
        },
    }


def test_missing_contracts_and_modules_reports_error(tmp_path: Path) -> None:
    findings = check_mcp_pack(tmp_path, now=NOW)
    assert [f.code for f in findings] == ["GOV-MCP-MISSING"]


def test_server_module_only_remains_valid(tmp_path: Path) -> None:
    mod = tmp_path / "src" / "demo" / "mcp_server.py"
    mod.parent.mkdir(parents=True)
    mod.write_text("# server\n", encoding="utf-8")
    assert ConformanceRunner(tmp_path).check_mcp() == []


def test_disabled_example_registry_passes_schema_validation(tmp_path: Path) -> None:
    reg = tmp_path / "examples" / "registry.json"
    reg.parent.mkdir(parents=True)
    reg.write_text(json.dumps(_valid_registry(available=False)), encoding="utf-8")
    assert check_mcp_pack(tmp_path, now=NOW) == []


def test_active_registry_and_config_pass_when_observed_and_unexpired(tmp_path: Path) -> None:
    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "mcp-registry.json").write_text(
        json.dumps(_valid_registry(available=True, expires_at="2027-01-01T00:00:00Z", deployment_revision="abc1234")),
        encoding="utf-8",
    )
    (gov / "mcp-config.json").write_text(json.dumps(_valid_config()), encoding="utf-8")
    assert check_mcp_pack(tmp_path, now=NOW) == []


@pytest.mark.parametrize("field", ["effect", "available", "owner", "deploymentRevision", "inputSchema", "outputSchema"])
def test_operation_requires_admission_contract_fields(tmp_path: Path, field: str) -> None:
    doc = _valid_registry()
    del doc["operations"][0][field]
    target = tmp_path / "mcp" / "registry.json"
    target.parent.mkdir()
    target.write_text(json.dumps(doc), encoding="utf-8")
    codes = {f.code for f in check_mcp_pack(tmp_path, now=NOW)}
    assert "GOV-MCP-CONTRACT-INVALID" in codes


def test_registry_rejects_embedded_executable_command(tmp_path: Path) -> None:
    doc = _valid_registry()
    doc["operations"][0]["run"] = ["echo", "not-a-contract"]
    target = tmp_path / "mcp" / "registry.json"
    target.parent.mkdir()
    target.write_text(json.dumps(doc), encoding="utf-8")
    codes = {f.code for f in check_mcp_pack(tmp_path, now=NOW)}
    assert "GOV-MCP-EXEC-FORBIDDEN" in codes


def test_registry_rejects_invalid_effect_duplicate_id_and_bad_uri(tmp_path: Path) -> None:
    doc = _valid_registry()
    op1 = doc["operations"][0]
    op1["effect"] = "destructive"
    op1["uri"] = "proc://uri-router/query/route?x=1"
    op2 = copy.deepcopy(op1)
    op2["effect"] = "read"
    op2["uri"] = "proc://uri-router/query/other"
    doc["operations"].append(op2)
    target = tmp_path / ".governance" / "mcp-registry.json"
    target.parent.mkdir()
    target.write_text(json.dumps(doc), encoding="utf-8")
    codes = {f.code for f in check_mcp_pack(tmp_path, now=NOW)}
    assert {"GOV-MCP-EFFECT-INVALID", "GOV-MCP-DUPLICATE-ID", "GOV-MCP-CONTRACT-INVALID"}.issubset(codes)


def test_available_true_rejects_unobserved_revision_and_expired_timestamp(tmp_path: Path) -> None:
    doc = _valid_registry(available=True, expires_at="2026-10-01T00:00:00Z", deployment_revision="not-observed")
    target = tmp_path / ".governance" / "mcp-registry.json"
    target.parent.mkdir()
    target.write_text(json.dumps(doc), encoding="utf-8")
    codes = {f.code for f in check_mcp_pack(tmp_path, now=NOW)}
    assert {"GOV-MCP-RUNTIME-UNOBSERVED", "GOV-MCP-EXPIRED"}.issubset(codes)


def test_available_false_without_reason_warns(tmp_path: Path) -> None:
    doc = _valid_registry(available=False)
    del doc["operations"][0]["unavailableReason"]
    target = tmp_path / "demo.mcp.json"
    target.write_text(json.dumps(doc), encoding="utf-8")
    findings = check_mcp_pack(tmp_path, now=NOW)
    assert [(f.code, f.severity) for f in findings] == [("GOV-MCP-AVAILABILITY-REASON", "WARNING")]


def test_unknown_schema_and_duplicate_json_keys_fail_closed(tmp_path: Path) -> None:
    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "mcp-registry.json").write_text(json.dumps({"schema": "wellmanifest.mcp/registry/v99"}), encoding="utf-8")
    (gov / "mcp-config.json").write_text('{"schema":"wellmanifest.mcp/config/v1","schema":"wellmanifest.mcp/config/v1"}', encoding="utf-8")
    codes = {f.code for f in check_mcp_pack(tmp_path, now=NOW)}
    assert {"GOV-MCP-SCHEMA-UNKNOWN", "GOV-MCP-CONTRACT-INVALID"} == codes


def test_config_rejects_invalid_bounds_and_duplicate_uris(tmp_path: Path) -> None:
    cfg = _valid_config()
    cfg["execution_timeout"] = 200
    cfg["allowed_uris"] = ["proc://a/b", "proc://a/b"]
    cfg["decision"]["backend"] = "unknown"
    cfg["decision"]["threshold"] = 1.5
    cfg["dockuri"]["args"] = [123]
    target = tmp_path / ".governance" / "mcp-config.json"
    target.parent.mkdir()
    target.write_text(json.dumps(cfg), encoding="utf-8")
    findings = check_mcp_pack(tmp_path, now=NOW)
    assert len(findings) >= 5
    assert all(f.code == "GOV-MCP-CONTRACT-INVALID" for f in findings)
