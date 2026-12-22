"""Deterministic S1 conformance checker for wellmanifest/registry contracts."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List

from wellman.conformance_pack_checkers import _err, _rel, _unique_json_load
from wellman.validator import Finding

REGISTRY_PROJECTION_SCHEMA = "wellmanifest.registry/projection/v1"
REGISTRY_SIDECAR_SCHEMA = "wellmanifest.registry/sidecar/v1"
REGISTRY_AUTHORITY = "catalog_only_no_execution_grant"

_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<weeks>[0-9]+)W|(?:(?P<days>[0-9]+)D)?(?:T(?:(?P<hours>[0-9]+)H)?(?:(?P<minutes>[0-9]+)M)?(?:(?P<seconds>[0-9]+(?:\.[0-9]+)?)S)?)?)$"
)
_IGNORED_PARTS = frozenset({
    ".worktrees", ".venv", "tests", "node_modules", ".git", ".subactor", "build", "dist",
})
_FORBIDDEN_SECRET_KEYS = frozenset({
    "secret", "password", "api_key", "apikey", "private_key",
    "access_token", "bearer_token", "client_secret",
})
_PROJECTION_REQUIRED = frozenset({
    "schema", "projection_id", "target_schema", "authority",
    "grants_execution_authority", "source_dsl", "spec_sha256",
    "generated_by", "entry_count", "entries",
})
_SIDECAR_REQUIRED = frozenset({
    "schema", "projectionId", "source", "target", "targetFormat",
    "targetSchema", "generator", "specSha256", "semanticSha256",
    "artifactSha256", "entryCount",
})


def _sha256_prefixed(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def _is_valid_iso_duration(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    raw = value.strip()
    match = _ISO_DURATION_RE.fullmatch(raw)
    if not match:
        return False
    if not any(match.group(g) is not None for g in ("weeks", "days", "hours", "minutes", "seconds")):
        return False
    if "T" in raw and not any(match.group(g) is not None for g in ("hours", "minutes", "seconds")):
        return False
    return True


def _discover_json_files(root: Path) -> List[Path]:
    found: List[Path] = []
    for path in sorted(root.rglob("*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _IGNORED_PARTS for part in rel_parts):
            continue
        found.append(path)
    return found


def _validate_projection(path: Path, doc: Dict[str, Any], root: Path) -> List[Finding]:
    rel = _rel(path, root)
    findings: List[Finding] = []

    missing = sorted(k for k in _PROJECTION_REQUIRED if k not in doc)
    if missing:
        findings.append(_err(
            "REG-SPEC-002",
            f"Registry projection missing required field(s): {', '.join(missing)}.",
            path=rel,
            remediation="Regenerate the projection from Policy DSL v1.1 matching registry-projection.schema.json.",
        ))
        return findings

    if doc.get("authority") != REGISTRY_AUTHORITY or doc.get("grants_execution_authority") is not False:
        findings.append(_err(
            "REG-AUTH-001",
            "Registry projection must declare catalog_only_no_execution_grant and grants_execution_authority=false.",
            path=rel,
            remediation="Keep registry entries strictly catalog-only; never grant execution authority in a projection.",
        ))

    spec_sha = doc.get("spec_sha256")
    if not isinstance(spec_sha, str) or not _DIGEST_RE.fullmatch(spec_sha):
        findings.append(_err(
            "REG-SPEC-002",
            "Registry projection spec_sha256 must match sha256:<64 hex chars>.",
            path=rel,
            remediation="Rebuild the projection with the canonical registry compiler.",
        ))

    entries = doc.get("entries")
    entry_count = doc.get("entry_count")
    if not isinstance(entries, list) or not isinstance(entry_count, int) or isinstance(entry_count, bool):
        findings.append(_err(
            "REG-SPEC-002",
            "Registry projection entries must be an array and entry_count must be an integer.",
            path=rel,
            remediation="Rebuild the projection matching registry-projection.schema.json.",
        ))
    else:
        if entry_count != len(entries):
            findings.append(_err(
                "REG-DRIFT-001",
                f"Registry projection entry_count ({entry_count}) does not match len(entries) ({len(entries)}).",
                path=rel,
                remediation="Regenerate the projection instead of hand-editing entries.",
            ))
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            bad_keys = sorted(k for k in entry if k.lower() in _FORBIDDEN_SECRET_KEYS)
            if bad_keys:
                findings.append(_err(
                    "REG-SEC-001",
                    f"Registry projection entry[{idx}] embeds forbidden secret key(s): {', '.join(bad_keys)}.",
                    path=rel,
                    remediation="Replace inline secret values with opaque credential_refs pointers.",
                ))

    ttl = doc.get("ttl")
    if ttl is not None and not _is_valid_iso_duration(ttl):
        findings.append(_err(
            "REG-DYN-001",
            f"Registry projection declares invalid ISO-8601 TTL duration: {ttl!r}.",
            path=rel,
            remediation="Declare ttl as a valid ISO-8601 duration (e.g. PT1H) or null.",
        ))

    sidecar_path = Path(f"{path}.meta.json")
    if sidecar_path.is_file() and not sidecar_path.is_symlink():
        try:
            sidecar = _unique_json_load(sidecar_path)
        except Exception as exc:
            findings.append(_err(
                "REG-DRIFT-001",
                f"Registry sidecar cannot be parsed: {exc}",
                path=_rel(sidecar_path, root),
                remediation="Regenerate the projection and its .meta.json sidecar together.",
            ))
        else:
            if not isinstance(sidecar, dict) or sidecar.get("schema") != REGISTRY_SIDECAR_SCHEMA:
                findings.append(_err(
                    "REG-DRIFT-001",
                    "Registry sidecar schema must be wellmanifest.registry/sidecar/v1.",
                    path=_rel(sidecar_path, root),
                    remediation="Regenerate the projection and its .meta.json sidecar together.",
                ))
            else:
                actual_sha = _sha256_prefixed(path)
                if sidecar.get("artifactSha256") != actual_sha:
                    findings.append(_err(
                        "REG-DRIFT-001",
                        f"Registry projection SHA-256 ({actual_sha}) differs from sidecar artifactSha256 ({sidecar.get('artifactSha256')}).",
                        path=rel,
                        remediation="Do not hand-edit generated projections; rebuild from Policy DSL v1.1.",
                    ))
                if sidecar.get("specSha256") != spec_sha:
                    findings.append(_err(
                        "REG-DRIFT-001",
                        "Registry sidecar specSha256 does not match projection spec_sha256.",
                        path=_rel(sidecar_path, root),
                        remediation="Rebuild projection and sidecar from the same policy revision.",
                    ))
                if sidecar.get("entryCount") != entry_count:
                    findings.append(_err(
                        "REG-DRIFT-001",
                        "Registry sidecar entryCount does not match projection entry_count.",
                        path=_rel(sidecar_path, root),
                        remediation="Rebuild projection and sidecar from the same policy revision.",
                    ))

    return findings


def _validate_sidecar(path: Path, doc: Dict[str, Any], root: Path) -> List[Finding]:
    rel = _rel(path, root)
    findings: List[Finding] = []
    missing = sorted(k for k in _SIDECAR_REQUIRED if k not in doc)
    if missing:
        findings.append(_err(
            "REG-SPEC-002",
            f"Registry sidecar missing required field(s): {', '.join(missing)}.",
            path=rel,
            remediation="Regenerate the sidecar matching registry-sidecar.schema.json.",
        ))
        return findings
    for field in ("specSha256", "semanticSha256", "artifactSha256"):
        val = doc.get(field)
        if not isinstance(val, str) or not _DIGEST_RE.fullmatch(val):
            findings.append(_err(
                "REG-SPEC-002",
                f"Registry sidecar {field} must match sha256:<64 hex chars>.",
                path=rel,
                remediation="Regenerate the sidecar matching registry-sidecar.schema.json.",
            ))
    return findings


def check_registry_pack(root: Path) -> List[Finding]:
    """Validate wellmanifest/registry projection and sidecar artifacts under root."""
    findings: List[Finding] = []
    for path in _discover_json_files(root):
        if path.name.endswith(".meta.json"):
            try:
                doc = _unique_json_load(path)
            except Exception:
                continue
            if isinstance(doc, dict) and doc.get("schema") == REGISTRY_SIDECAR_SCHEMA:
                findings.extend(_validate_sidecar(path, doc, root))
            continue
        try:
            doc = _unique_json_load(path)
        except Exception:
            continue
        if isinstance(doc, dict) and doc.get("schema") == REGISTRY_PROJECTION_SCHEMA:
            findings.extend(_validate_projection(path, doc, root))
    return findings
