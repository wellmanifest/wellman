"""Deterministic S1 conformance checker for wellmanifest/plesk contracts."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List

from wellman.conformance_pack_checkers import _err, _rel, _unique_json_load
from wellman.validator import Finding

PLESK_OPERATION_SCHEMA = "wellmanifest.plesk/operation/v1"
PLESK_POLICY_SCHEMA = "wellmanifest.plesk/policy/v1"
PLESK_ALLOWED_METHODS = frozenset({
    "rest-v2", "xml-api", "cli-root", "cli-subscription",
    "panel-ui", "subscription-exec", "extension-api",
})
PLESK_ALLOWED_ACTORS = frozenset({
    "admin-api-key", "admin-session", "root", "subscription", "reseller", "customer",
})
PLESK_ALLOWED_EFFECTS = frozenset({"read", "write", "root"})
PLESK_VERIFICATION_KINDS = frozenset({
    "dns-authoritative", "https", "tls", "http-status", "checksum",
    "domain-absent", "dns-absent", "docroot-absent", "release-symlink", "custom",
})
PLESK_VERIFICATION_RESULTS = frozenset({"pass", "fail", "not-applicable"})

_OP_REQUIRED = frozenset({
    "schema", "operationId", "method", "actor", "effect", "target", "verification", "evidence",
})
_OP_ALLOWED = _OP_REQUIRED | frozenset({"approval", "before", "after", "cleanup", "rollback"})
_EXPLICIT_PATHS = (
    ".governance/plesk.json",
    ".governance/plesk-operation.json",
    "plesk.json",
    "policy.json",
)
_IGNORED_PARTS = frozenset({".worktrees", ".venv", "tests", "node_modules", ".git", ".subactor", "build", "dist"})


# Deployment entry points whose name states the target. Only tracked delivery
# locations count, so documentation, examples and Plesk tooling do not match.
_DEPLOY_SCRIPTS = (
    "deploy/publish-plesk.sh", "deploy/deploy-plesk.sh", "deploy/deploy-plesk.py",
    "scripts/deploy-plesk.sh", "scripts/deploy-plesk.py", "scripts/plesk-publish.sh",
)
_PROJECT_MANIFEST_DIRS = ("", ".governance", "deploy", "deployment", "infra/deploy")
_PROJECT_MANIFEST_SCHEMA = re.compile(r"^schema:\s*['\"]?wellmanifest\.plesk/project/v\d+['\"]?\s*(?:#.*)?$", re.M)
_MAX_EVIDENCE_BYTES = 1_000_000


def _evidence_text(root: Path, candidate: Path) -> str:
    """Return a bounded regular file below *root*, or an empty string."""
    current = root
    for part in candidate.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            return ""
    try:
        if not candidate.is_file() or candidate.stat().st_size > _MAX_EVIDENCE_BYTES:
            return ""
        return candidate.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def plesk_deployment_evidence(root: Path) -> List[str]:
    """Return why *root* is a repository deployed to Plesk; empty when it is not.

    Reads declared deployment files only. It contacts no host and proves no
    live publication.
    """
    root = Path(root)
    reasons: List[str] = []
    for directory in _PROJECT_MANIFEST_DIRS:
        parent = root / directory if directory else root
        if not parent.is_dir():
            continue
        names = {path for pattern in ("*plesk-project.yaml", "*plesk-project.yml") for path in parent.glob(pattern)}
        for path in sorted(names):
            if _PROJECT_MANIFEST_SCHEMA.search(_evidence_text(root, path)):
                reasons.append(f"{path.relative_to(root).as_posix()} declares a Plesk project")
    try:
        deployment = json.loads(_evidence_text(root, root / "deployment.json") or "null")
    except ValueError:
        deployment = None
    target = deployment.get("target") if isinstance(deployment, dict) else None
    binding = target.get("bindingRef") if isinstance(target, dict) else None
    if isinstance(binding, str) and binding.startswith("plesk:"):
        reasons.append("deployment.json binds its target to Plesk")
    for rel in _DEPLOY_SCRIPTS:
        if _evidence_text(root, root / rel).strip():
            reasons.append(f"{rel} publishes to Plesk")
    return reasons


def check_plesk_requirement(root: Path, required: List[str]) -> List[Finding]:
    """Check contracts, and report a Plesk deployment without the standard.

    An unregistered standard is one warning and never an error, so a tool
    update cannot fail a repository that has not adopted it yet. A registered
    deployment without a contract file is a warning too: its publication script
    or project manifest already declares the deployment.
    """
    evidence = plesk_deployment_evidence(root)
    findings: List[Finding] = []
    if "wellmanifest/plesk" not in required:
        if not evidence:
            return findings
        findings.append(Finding(
            code="GOV-PLESK-STANDARD-MISSING",
            message=f"The repository is deployed to Plesk, but wellmanifest/plesk is not a registered requirement ({'; '.join(evidence)}).",
            severity="WARNING",
            path=".governance/standard-requirements.json",
            remediation="Run `wellman adopt auto` in the repository's ticket worktree; it adds the standard without replacing pins.",
        ))
        return findings
    for finding in check_plesk_pack(root):
        if evidence and finding.code == "GOV-PLESK-MISSING":
            finding = replace(finding, severity="WARNING")
        findings.append(finding)
    return findings


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _discover_plesk_contract_files(root: Path) -> List[Path]:
    found: List[Path] = []
    for rel in _EXPLICIT_PATHS:
        candidate = root / rel
        if not candidate.is_file() or candidate in found:
            continue
        if rel == "policy.json":
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not (isinstance(raw, dict) and str(raw.get("schema") or "").startswith("wellmanifest.plesk/")):
                continue
        found.append(candidate)
    for candidate in sorted(root.rglob("*.plesk.json")):
        if not candidate.is_file():
            continue
        if set(candidate.relative_to(root).parts) & _IGNORED_PARTS:
            continue
        if candidate not in found:
            found.append(candidate)
    return found


def _validate_operation_doc(doc: Dict[str, Any], rel: str) -> List[Finding]:
    findings: List[Finding] = []
    missing = sorted(_OP_REQUIRED - set(doc))
    extra = sorted(set(doc) - _OP_ALLOWED)
    if missing:
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            f"Plesk operation missing required field(s): {', '.join(missing)}.",
            rel,
            "Include all required fields per wellmanifest.plesk/operation/v1.",
        ))
    if extra:
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            f"Plesk operation contains disallowed field(s): {', '.join(extra)}.",
            rel,
            "Remove extra top-level properties not allowed by wellmanifest.plesk/operation/v1.",
        ))
    op_id = doc.get("operationId")
    if not _is_non_empty_str(op_id) or len(op_id) > 128:
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk operation 'operationId' must be a non-empty string up to 128 characters.",
            rel,
            "Set a bounded operationId.",
        ))
    if doc.get("method") not in PLESK_ALLOWED_METHODS:
        findings.append(_err(
            "GOV-PLESK-METHOD-INVALID",
            f"Plesk operation method {doc.get('method')!r} is not recognized.",
            rel,
            f"Use one of: {', '.join(sorted(PLESK_ALLOWED_METHODS))}.",
        ))
    if doc.get("actor") not in PLESK_ALLOWED_ACTORS:
        findings.append(_err(
            "GOV-PLESK-ACTOR-INVALID",
            f"Plesk operation actor {doc.get('actor')!r} is not recognized.",
            rel,
            f"Use one of: {', '.join(sorted(PLESK_ALLOWED_ACTORS))}.",
        ))
    effect = doc.get("effect")
    if effect not in PLESK_ALLOWED_EFFECTS:
        findings.append(_err(
            "GOV-PLESK-EFFECT-INVALID",
            f"Plesk operation effect {effect!r} must be read, write, or root.",
            rel,
            "Declare effect explicitly as 'read', 'write', or 'root'.",
        ))
    target = doc.get("target")
    if not isinstance(target, dict) or not _is_non_empty_str(target.get("host")):
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk operation 'target' must be an object with a non-empty 'host'.",
            rel,
            "Set target.host to the Plesk hostname.",
        ))
    approval = doc.get("approval")
    if effect == "root":
        if not isinstance(approval, dict) or approval.get("required") is not True or not (
            _is_non_empty_str(approval.get("reference")) or _is_non_empty_str(approval.get("approvedBy"))
        ):
            findings.append(_err(
                "GOV-PLESK-APPROVAL-REQUIRED",
                "Root-effect Plesk operations require approval.required=true and reference or approvedBy (PLS-003).",
                rel,
                "Record explicit approval reference and approver before executing root actions.",
            ))
    elif approval is not None and (not isinstance(approval, dict) or not isinstance(approval.get("required"), bool)):
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk operation 'approval' must be an object with boolean 'required'.",
            rel,
            "Set approval.required to true or false.",
        ))
    verification = doc.get("verification")
    if not isinstance(verification, list) or not verification:
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk operation 'verification' must be a non-empty array.",
            rel,
            "Record at least one verification entry with kind and result.",
        ))
    else:
        for idx, item in enumerate(verification):
            if (
                not isinstance(item, dict)
                or item.get("kind") not in PLESK_VERIFICATION_KINDS
                or item.get("result") not in PLESK_VERIFICATION_RESULTS
            ):
                findings.append(_err(
                    "GOV-PLESK-CONTRACT-INVALID",
                    f"Plesk operation verification[{idx}] has invalid kind or result.",
                    rel,
                    "Use recognized verification kind and result (pass|fail|not-applicable).",
                ))
    evidence = doc.get("evidence")
    if not isinstance(evidence, dict) or not _is_non_empty_str(evidence.get("receipt")):
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk operation 'evidence' must be an object with a non-empty 'receipt'.",
            rel,
            "Attach the operation receipt reference in evidence.receipt.",
        ))
    return findings


def _validate_policy_doc(doc: Dict[str, Any], rel: str) -> List[Finding]:
    findings: List[Finding] = []
    if doc.get("standard") != "wellmanifest/plesk":
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            f"Plesk policy 'standard' must equal 'wellmanifest/plesk', got {doc.get('standard')!r}.",
            rel,
            "Set standard to 'wellmanifest/plesk'.",
        ))
    if not _is_non_empty_str(doc.get("version")):
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk policy 'version' must be a non-empty string.",
            rel,
            "Declare the policy version.",
        ))
    if not isinstance(doc.get("controlPlanes"), dict) or not doc["controlPlanes"]:
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk policy 'controlPlanes' must be a non-empty object.",
            rel,
            "Declare the supported Plesk control planes.",
        ))
    if not isinstance(doc.get("requirements"), list) or not doc["requirements"]:
        findings.append(_err(
            "GOV-PLESK-CONTRACT-INVALID",
            "Plesk policy 'requirements' must be a non-empty list.",
            rel,
            "Declare the normative PLS-* requirements.",
        ))
    return findings


def validate_plesk_contract(doc: Dict[str, Any], rel: str) -> List[Finding]:
    """Validate one parsed wellmanifest/plesk operation or policy document."""
    schema = doc.get("schema")
    if schema == PLESK_OPERATION_SCHEMA:
        return _validate_operation_doc(doc, rel)
    if schema == PLESK_POLICY_SCHEMA:
        return _validate_policy_doc(doc, rel)
    return [_err(
        "GOV-PLESK-SCHEMA-UNKNOWN",
        f"Unrecognized wellmanifest/plesk contract schema {schema!r}.",
        rel,
        f"Use '{PLESK_OPERATION_SCHEMA}' or '{PLESK_POLICY_SCHEMA}'.",
    )]


def check_plesk_pack(root: Path) -> List[Finding]:
    """Validate wellmanifest/plesk operation envelopes or policy contracts."""
    contract_files = _discover_plesk_contract_files(root)
    if not contract_files:
        return [Finding(
            code="GOV-PLESK-MISSING",
            message="Repository requires wellmanifest/plesk but no Plesk contract file (.governance/plesk.json, *.plesk.json, or policy.json) was found.",
            severity="ERROR",
            path=str(root),
            remediation="Add a wellmanifest.plesk/operation/v1 envelope or wellmanifest.plesk/policy/v1 declaration.",
        )]

    findings: List[Finding] = []
    for path in contract_files:
        rel = _rel(root, path)
        try:
            doc = _unique_json_load(path)
        except (OSError, ValueError) as exc:
            findings.append(_err(
                "GOV-PLESK-CONTRACT-INVALID",
                f"Invalid Plesk contract JSON: {exc}",
                rel,
                "Fix JSON syntax, ensure top-level object, and remove duplicate keys.",
            ))
            continue
        findings.extend(validate_plesk_contract(doc, rel))
    return findings
