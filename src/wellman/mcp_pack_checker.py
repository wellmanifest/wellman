"""Deterministic conformance checker for wellmanifest/mcp contracts."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from wellman.conformance_pack_checkers import _err, _rel, _unique_json_load
from wellman.validator import Finding

MCP_REGISTRY_SCHEMA = "wellmanifest.mcp/registry/v1"
MCP_CONFIG_SCHEMA = "wellmanifest.mcp/config/v1"
MCP_ALLOWED_EFFECTS = frozenset({"read", "pure", "mutating"})
MCP_ALLOWED_BACKENDS = frozenset({"systemone", "ollama"})
MCP_OPERATION_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
MCP_OPERATION_URI_RE = re.compile(r"^[a-z][a-z0-9+.-]*://[^\s?#]+$")

_REGISTRY_KEYS = frozenset({"schema", "revision", "expiresAt", "operations"})
_OPERATION_REQUIRED = frozenset({
    "id", "uri", "description", "owner", "effect", "available",
    "deploymentRevision", "inputSchema", "outputSchema",
})
_OPERATION_ALLOWED = _OPERATION_REQUIRED | frozenset({"unavailableReason"})
_CONFIG_REQUIRED = frozenset({"schema", "catalog", "journal", "decision", "dockuri", "allowed_uris"})
_CONFIG_ALLOWED = _CONFIG_REQUIRED | frozenset({"execution_timeout"})
_DECISION_REQUIRED = frozenset({"endpoint", "model"})
_DECISION_ALLOWED = _DECISION_REQUIRED | frozenset({"backend", "timeout", "threshold", "margin"})
_DOCKURI_REQUIRED = frozenset({"command"})
_DOCKURI_ALLOWED = _DOCKURI_REQUIRED | frozenset({"args"})

_EXPLICIT_CONTRACT_PATHS = (
    ".governance/mcp-registry.json",
    ".governance/mcp-config.json",
    "mcp/registry.json",
    "mcp/config.json",
)
_IGNORED_PARTS = frozenset({".worktrees", ".venv", "tests", "node_modules", ".git", ".subactor", "build", "dist"})


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _discover_mcp_contract_files(root: Path) -> List[Path]:
    found: List[Path] = []
    for rel in _EXPLICIT_CONTRACT_PATHS:
        candidate = root / rel
        if candidate.is_file() and candidate not in found:
            found.append(candidate)
    for candidate in sorted(root.rglob("*.mcp.json")):
        if not candidate.is_file():
            continue
        if set(candidate.relative_to(root).parts) & _IGNORED_PARTS:
            continue
        if candidate not in found:
            found.append(candidate)
    example_reg = root / "examples" / "registry.json"
    if example_reg.is_file() and example_reg not in found:
        try:
            raw = json.loads(example_reg.read_text(encoding="utf-8"))
        except Exception:
            raw = None
        if isinstance(raw, dict) and str(raw.get("schema") or "").startswith("wellmanifest.mcp/"):
            found.append(example_reg)
    return found


def _discover_mcp_source_files(root: Path) -> List[Path]:
    candidates = (
        list(root.glob("**/mcp_server.py"))
        + list(root.glob("**/mcp.py"))
        + list(root.glob("src/**/mcp*.py"))
    )
    return [
        path for path in candidates
        if path.is_file()
        and not (set(path.relative_to(root).parts) & {".worktrees", ".venv", "tests"})
    ]


def _validate_registry_doc(doc: Dict[str, Any], rel: str, now: datetime) -> List[Finding]:
    findings: List[Finding] = []
    extra = sorted(set(doc) - _REGISTRY_KEYS)
    missing = sorted(_REGISTRY_KEYS - set(doc))
    if missing:
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            f"MCP registry missing required field(s): {', '.join(missing)}.",
            rel,
            "Include schema, revision, expiresAt, and operations per wellmanifest.mcp/registry/v1.",
        ))
    if extra:
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            f"MCP registry contains disallowed field(s): {', '.join(extra)}.",
            rel,
            "Remove extra top-level properties not allowed by wellmanifest.mcp/registry/v1.",
        ))
    if not _is_non_empty_str(doc.get("revision")):
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            "MCP registry 'revision' must be a non-empty string.",
            rel,
            "Set revision to the deployed catalog revision identifier.",
        ))
    expires_at = _parse_iso_datetime(doc.get("expiresAt"))
    if expires_at is None:
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            "MCP registry 'expiresAt' must be a timezone-aware ISO-8601 timestamp.",
            rel,
            "Set expiresAt using RFC 3339 format (for example, 2027-01-01T00:00:00Z).",
        ))
    operations = doc.get("operations")
    if not isinstance(operations, list) or not (1 <= len(operations) <= 128):
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            "MCP registry 'operations' must be a list containing 1 to 128 entries.",
            rel,
            "Declare between 1 and 128 operation contract objects.",
        ))
        return findings

    seen_ids: set[str] = set()
    for idx, op in enumerate(operations):
        label = f"operations[{idx}]"
        if not isinstance(op, dict):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} must be an object.",
                rel,
                "Replace non-object operation entry with a wellmanifest.mcp/registry/v1 operation object.",
            ))
            continue
        op_extra = sorted(set(op) - _OPERATION_ALLOWED)
        if op_extra:
            findings.append(_err(
                "GOV-MCP-EXEC-FORBIDDEN",
                f"MCP registry {label} contains disallowed field(s): {', '.join(op_extra)}.",
                rel,
                "Remove extra fields (executable commands cannot be embedded in a contract registry).",
            ))
        op_missing = sorted(_OPERATION_REQUIRED - set(op))
        if op_missing:
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} missing required field(s): {', '.join(op_missing)}.",
                rel,
                "Populate all required operation fields: id, uri, description, owner, effect, available, deploymentRevision, inputSchema, outputSchema.",
            ))
        op_id = op.get("id")
        if not isinstance(op_id, str) or not MCP_OPERATION_ID_RE.match(op_id):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} has invalid operation id {op_id!r}.",
                rel,
                "Use ^[a-z][a-z0-9_-]{0,63}$ for operation IDs.",
            ))
        elif op_id in seen_ids:
            findings.append(_err(
                "GOV-MCP-DUPLICATE-ID",
                f"MCP registry contains duplicate operation id '{op_id}'.",
                rel,
                "Give every operation entry a unique id.",
            ))
        else:
            seen_ids.add(op_id)

        op_uri = op.get("uri")
        if not isinstance(op_uri, str) or not MCP_OPERATION_URI_RE.match(op_uri):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} has invalid URI {op_uri!r}.",
                rel,
                "Use a canonical scheme://path URI without whitespace, query, or fragment.",
            ))

        desc = op.get("description")
        if not _is_non_empty_str(desc) or len(desc) > 2000:
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} 'description' must be a non-empty string up to 2000 chars.",
                rel,
                "Provide a concise operation description (1..2000 characters).",
            ))
        if not _is_non_empty_str(op.get("owner")):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} 'owner' must be a non-empty string.",
                rel,
                "Specify the owning repository or service for the operation.",
            ))
        dep_rev = op.get("deploymentRevision")
        if not _is_non_empty_str(dep_rev):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} 'deploymentRevision' must be a non-empty string.",
                rel,
                "Specify the observed deployment revision or 'not-observed' when available=false.",
            ))
        effect = op.get("effect")
        if effect not in MCP_ALLOWED_EFFECTS:
            findings.append(_err(
                "GOV-MCP-EFFECT-INVALID",
                f"MCP registry {label} has invalid effect {effect!r}; expected one of read, pure, mutating.",
                rel,
                "Declare effect explicitly as 'read', 'pure', or 'mutating'.",
            ))
        available = op.get("available")
        if not isinstance(available, bool):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} 'available' must be a boolean.",
                rel,
                "Set available to true or false.",
            ))
        elif available:
            if isinstance(dep_rev, str) and dep_rev.strip().lower() == "not-observed":
                findings.append(_err(
                    "GOV-MCP-RUNTIME-UNOBSERVED",
                    f"MCP registry {label} claims available=true with deploymentRevision='not-observed'.",
                    rel,
                    "Verify the live runtime and record its deploymentRevision before setting available=true.",
                ))
            if expires_at is not None and expires_at < now:
                findings.append(_err(
                    "GOV-MCP-EXPIRED",
                    f"MCP registry {label} claims available=true but registry expiresAt ({doc.get('expiresAt')}) has passed.",
                    rel,
                    "Re-verify runtime availability and refresh expiresAt before advertising available=true.",
                ))
        elif not _is_non_empty_str(op.get("unavailableReason")):
            findings.append(Finding(
                code="GOV-MCP-AVAILABILITY-REASON",
                message=f"MCP registry {label} sets available=false without unavailableReason.",
                severity="WARNING",
                path=rel,
                remediation="Document why the operation is currently unavailable.",
            ))

        if "unavailableReason" in op and not isinstance(op["unavailableReason"], str):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} 'unavailableReason' must be a string.",
                rel,
                "Provide unavailableReason as a string.",
            ))
        if not isinstance(op.get("inputSchema"), dict) or not isinstance(op.get("outputSchema"), dict):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP registry {label} must provide object inputSchema and outputSchema.",
                rel,
                "Declare JSON Schema objects for both inputSchema and outputSchema.",
            ))
    return findings


def _validate_config_doc(doc: Dict[str, Any], rel: str) -> List[Finding]:
    findings: List[Finding] = []
    missing = sorted(_CONFIG_REQUIRED - set(doc))
    extra = sorted(set(doc) - _CONFIG_ALLOWED)
    if missing:
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            f"MCP config missing required field(s): {', '.join(missing)}.",
            rel,
            "Include schema, catalog, journal, decision, dockuri, and allowed_uris.",
        ))
    if extra:
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            f"MCP config contains disallowed field(s): {', '.join(extra)}.",
            rel,
            "Remove extra top-level properties not allowed by wellmanifest.mcp/config/v1.",
        ))
    for field in ("catalog", "journal"):
        if not _is_non_empty_str(doc.get(field)):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP config '{field}' must be a non-empty string.",
                rel,
                f"Set '{field}' to a non-empty path or identifier.",
            ))
    if "execution_timeout" in doc:
        timeout = doc["execution_timeout"]
        if not _is_real_number(timeout) or not (0 < timeout <= 120):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                "MCP config 'execution_timeout' must be a number in (0, 120].",
                rel,
                "Set execution_timeout to a positive number up to 120 seconds.",
            ))
    allowed_uris = doc.get("allowed_uris")
    if (
        not isinstance(allowed_uris, list)
        or not all(_is_non_empty_str(u) for u in allowed_uris)
        or len(set(allowed_uris)) != len(allowed_uris)
    ):
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            "MCP config 'allowed_uris' must be a list of unique non-empty strings.",
            rel,
            "Deduplicate allowed_uris and remove empty entries.",
        ))
    decision = doc.get("decision")
    if not isinstance(decision, dict):
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            "MCP config 'decision' must be an object.",
            rel,
            "Declare decision.endpoint and decision.model.",
        ))
    else:
        dec_missing = sorted(_DECISION_REQUIRED - set(decision))
        dec_extra = sorted(set(decision) - _DECISION_ALLOWED)
        if dec_missing or dec_extra:
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP config 'decision' field mismatch (missing={dec_missing}, extra={dec_extra}).",
                rel,
                "Include endpoint and model; optional keys are backend, timeout, threshold, margin.",
            ))
        for field in ("endpoint", "model"):
            if not _is_non_empty_str(decision.get(field)):
                findings.append(_err(
                    "GOV-MCP-CONTRACT-INVALID",
                    f"MCP config 'decision.{field}' must be a non-empty string.",
                    rel,
                    f"Set decision.{field}.",
                ))
        if "backend" in decision and decision["backend"] not in MCP_ALLOWED_BACKENDS:
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP config 'decision.backend' must be one of {sorted(MCP_ALLOWED_BACKENDS)}.",
                rel,
                "Use 'systemone' or 'ollama'.",
            ))
        if "timeout" in decision and (not _is_real_number(decision["timeout"]) or not (0 < decision["timeout"] <= 60)):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                "MCP config 'decision.timeout' must be a number in (0, 60].",
                rel,
                "Set decision.timeout within (0, 60].",
            ))
        for bound_field in ("threshold", "margin"):
            if bound_field in decision and (not _is_real_number(decision[bound_field]) or not (0 <= decision[bound_field] <= 1)):
                findings.append(_err(
                    "GOV-MCP-CONTRACT-INVALID",
                    f"MCP config 'decision.{bound_field}' must be a number in [0, 1].",
                    rel,
                    f"Set decision.{bound_field} within [0, 1].",
                ))
    dockuri = doc.get("dockuri")
    if not isinstance(dockuri, dict):
        findings.append(_err(
            "GOV-MCP-CONTRACT-INVALID",
            "MCP config 'dockuri' must be an object.",
            rel,
            "Declare dockuri.command.",
        ))
    else:
        dk_missing = sorted(_DOCKURI_REQUIRED - set(dockuri))
        dk_extra = sorted(set(dockuri) - _DOCKURI_ALLOWED)
        if dk_missing or dk_extra:
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"MCP config 'dockuri' field mismatch (missing={dk_missing}, extra={dk_extra}).",
                rel,
                "Declare command and optional args array.",
            ))
        if not _is_non_empty_str(dockuri.get("command")):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                "MCP config 'dockuri.command' must be a non-empty string.",
                rel,
                "Set dockuri.command to the gateway executable name or path.",
            ))
        if "args" in dockuri and (
            not isinstance(dockuri["args"], list)
            or not all(isinstance(a, str) for a in dockuri["args"])
        ):
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                "MCP config 'dockuri.args' must be a list of strings.",
                rel,
                "Provide string entries in dockuri.args.",
            ))
    return findings


def validate_mcp_contract(doc: Dict[str, Any], rel: str, *, now: Optional[datetime] = None) -> List[Finding]:
    """Validate one parsed wellmanifest/mcp registry or config document."""
    schema = doc.get("schema")
    if schema == MCP_REGISTRY_SCHEMA:
        return _validate_registry_doc(doc, rel, now or datetime.now(timezone.utc))
    if schema == MCP_CONFIG_SCHEMA:
        return _validate_config_doc(doc, rel)
    return [_err(
        "GOV-MCP-SCHEMA-UNKNOWN",
        f"Unrecognized wellmanifest/mcp contract schema {schema!r}.",
        rel,
        f"Use '{MCP_REGISTRY_SCHEMA}' or '{MCP_CONFIG_SCHEMA}'.",
    )]


def check_mcp_pack(root: Path, *, now: Optional[datetime] = None) -> List[Finding]:
    """Validate wellmanifest/mcp contract registries/configs and server module presence."""
    contract_files = _discover_mcp_contract_files(root)
    source_files = _discover_mcp_source_files(root)

    if not contract_files and not source_files:
        return [Finding(
            code="GOV-MCP-MISSING",
            message="Repository requires wellmanifest/mcp but no MCP server module (*mcp*.py) or contract file was found.",
            severity="ERROR",
            path=str(root),
            remediation="Add a wellmanifest.mcp/registry/v1 contract or an MCP server module exposing registry_search/task_plan/task_execute.",
        )]

    findings: List[Finding] = []
    ref_time = now or datetime.now(timezone.utc)
    for path in contract_files:
        rel = _rel(root, path)
        try:
            doc = _unique_json_load(path)
        except (OSError, ValueError) as exc:
            findings.append(_err(
                "GOV-MCP-CONTRACT-INVALID",
                f"Invalid MCP contract JSON: {exc}",
                rel,
                "Fix JSON syntax, ensure top-level object, and remove duplicate keys.",
            ))
            continue
        findings.extend(validate_mcp_contract(doc, rel, now=ref_time))
    return findings
