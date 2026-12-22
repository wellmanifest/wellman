"""Deterministic S1 conformance checker for wellmanifest/registry contracts."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from wellman.conformance_pack_checkers import _err, _rel, _unique_json_load
from wellman.validator import Finding

REGISTRY_PROJECTION_SCHEMA = "wellmanifest.registry/projection/v1"
REGISTRY_SIDECAR_SCHEMA = "wellmanifest.registry/sidecar/v1"
REGISTRY_FLEET_POLICY_SCHEMA = "wellmanifest.registry/fleet-policy/v1"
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


def _parse_iso_duration_seconds(value: Any) -> Optional[float]:
    if not isinstance(value, str):
        return None
    raw = value.strip()
    match = _ISO_DURATION_RE.fullmatch(raw)
    if not match:
        return None
    if not any(match.group(g) is not None for g in ("weeks", "days", "hours", "minutes", "seconds")):
        return None
    if "T" in raw and not any(match.group(g) is not None for g in ("hours", "minutes", "seconds")):
        return None
    weeks = float(match.group("weeks") or 0)
    days = float(match.group("days") or 0)
    hours = float(match.group("hours") or 0)
    minutes = float(match.group("minutes") or 0)
    seconds = float(match.group("seconds") or 0)
    return weeks * 604800 + days * 86400 + hours * 3600 + minutes * 60 + seconds


def _is_valid_iso_duration(value: Any) -> bool:
    return _parse_iso_duration_seconds(value) is not None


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


def _parse_iso_timestamp(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_nonempty_str_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v.strip() for v in value)


def _warn(code: str, message: str, *, path: str, remediation: str) -> Finding:
    return Finding(code=code, message=message, severity="WARNING", path=path, remediation=remediation)


def _validate_fleet_policy_entry(entry: Dict[str, Any], idx: int, rel: str) -> List[Finding]:
    findings: List[Finding] = []
    missing_scope: List[str] = []
    for key in ("repository", "policy_source"):
        val = entry.get(key)
        if not isinstance(val, str) or not val.strip():
            missing_scope.append(key)
    for key in ("allowed_base_branches", "required_checks"):
        if not _is_nonempty_str_list(entry.get(key)):
            missing_scope.append(key)
    if missing_scope:
        findings.append(_err(
            "REG-SCOPE-001",
            f"Fleet-policy entry[{idx}] has incomplete scope field(s): {', '.join(missing_scope)}.",
            path=rel,
            remediation="Populate repository, policy_source, allowed_base_branches, and required_checks for every fleet-policy entry.",
        ))
    if (
        entry.get("has_ci") is False
        and entry.get("has_onedev") is False
        and entry.get("has_workflows") is False
    ):
        repo_label = entry.get("repository") or entry.get("id") or f"entry[{idx}]"
        findings.append(_warn(
            "REG-COV-001",
            f"Fleet-policy entry '{repo_label}' reports no verification coverage (has_ci=false, has_onedev=false, has_workflows=false).",
            path=rel,
            remediation="Reconcile CI or OneDev verification coverage without weakening required checks.",
        ))
    ci_digest = entry.get("ci_digest")
    content_sha = entry.get("content_sha256")
    if isinstance(ci_digest, str) and isinstance(content_sha, str) and ci_digest != content_sha:
        findings.append(_err(
            "REG-DRIFT-001",
            f"Fleet-policy entry[{idx}] ci_digest differs from content_sha256.",
            path=rel,
            remediation="Regenerate the fleet-policy projection from the current workspace sources.",
        ))
    return findings


def _validate_sidecar_freshness(
    sidecar: Dict[str, Any],
    *,
    is_fleet_policy: bool,
    ttl: Any,
    ttl_seconds: Optional[float],
    rel: str,
    sidecar_rel: str,
    now: datetime,
) -> List[Finding]:
    if ttl is None or ttl_seconds is None:
        return []
    findings: List[Finding] = []
    expires_raw = sidecar.get("expiresAt")
    generated_raw = sidecar.get("generatedAt")
    expires_at = _parse_iso_timestamp(expires_raw)
    generated_at = _parse_iso_timestamp(generated_raw)
    if expires_raw is not None and expires_at is None:
        findings.append(_err(
            "REG-DYN-001",
            f"Registry sidecar declares invalid expiresAt timestamp: {expires_raw!r}.",
            path=sidecar_rel,
            remediation="Record expiresAt as an ISO-8601 timestamp in the projection sidecar.",
        ))
        return findings
    if generated_raw is not None and generated_at is None:
        findings.append(_err(
            "REG-DYN-001",
            f"Registry sidecar declares invalid generatedAt timestamp: {generated_raw!r}.",
            path=sidecar_rel,
            remediation="Record generatedAt as an ISO-8601 timestamp in the projection sidecar.",
        ))
        return findings
    if expires_at is not None:
        if expires_at < now:
            findings.append(_warn(
                "REG-DYN-001",
                f"Dynamic projection TTL expired at {expires_at.isoformat()}.",
                path=sidecar_rel,
                remediation="Refresh the dynamic projection before relying on its catalog entries.",
            ))
        return findings
    if generated_at is not None:
        elapsed = (now - generated_at).total_seconds()
        if elapsed > ttl_seconds:
            findings.append(_warn(
                "REG-DYN-001",
                f"Dynamic projection TTL ({ttl}) elapsed ({int(elapsed)}s since generatedAt={generated_at.isoformat()}).",
                path=sidecar_rel,
                remediation="Refresh the dynamic projection before relying on its catalog entries.",
            ))
        return findings
    if is_fleet_policy:
        findings.append(_warn(
            "REG-DYN-001",
            f"Fleet-policy projection declares ttl={ttl!r} without sidecar generatedAt/expiresAt; freshness cannot be verified.",
            path=rel,
            remediation="Emit generatedAt or expiresAt in the .meta.json sidecar so TTL expiry can be enforced.",
        ))
    return findings


def _validate_source_digests(
    sidecar: Dict[str, Any],
    *,
    proj_path: Path,
    root: Path,
    sidecar_rel: str,
) -> List[Finding]:
    raw_sources = sidecar.get("sourceDigests")
    if raw_sources is None:
        return []
    if not isinstance(raw_sources, list):
        return [_err(
            "REG-SPEC-002",
            "Registry sidecar sourceDigests must be an array.",
            path=sidecar_rel,
            remediation="Regenerate the projection sidecar from the canonical compiler.",
        )]
    findings: List[Finding] = []
    search_bases = (proj_path.parent.parent, root)
    root_resolved = root.resolve()
    for idx, item in enumerate(raw_sources):
        if not isinstance(item, dict):
            findings.append(_err(
                "REG-SPEC-002",
                f"Registry sidecar sourceDigests[{idx}] must be an object.",
                path=sidecar_rel,
                remediation="Regenerate the projection sidecar from the canonical compiler.",
            ))
            continue
        src_ref = item.get("path")
        expected_sha = item.get("sha256")
        if not isinstance(src_ref, str) or not src_ref.strip() or not isinstance(expected_sha, str) or not _DIGEST_RE.fullmatch(expected_sha):
            findings.append(_err(
                "REG-SPEC-002",
                f"Registry sidecar sourceDigests[{idx}] must declare non-empty path and sha256 digest.",
                path=sidecar_rel,
                remediation="Regenerate the projection sidecar from the canonical compiler.",
            ))
            continue
        if ":" in src_ref or src_ref.startswith("/") or ".." in Path(src_ref).parts:
            continue
        for base in search_bases:
            candidate = base / src_ref
            if candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                candidate.resolve().relative_to(root_resolved)
            except ValueError:
                break
            actual_sha = _sha256_prefixed(candidate)
            if actual_sha != expected_sha:
                findings.append(_err(
                    "REG-DRIFT-001",
                    f"Source file '{src_ref}' drifted from sidecar sourceDigests ({actual_sha} != {expected_sha}).",
                    path=sidecar_rel,
                    remediation="Regenerate the projection and sidecar from the updated source file.",
                ))
            break
    return findings


def _validate_projection(path: Path, doc: Dict[str, Any], root: Path, *, now: datetime) -> List[Finding]:
    rel = _rel(root, path)
    findings: List[Finding] = []
    is_fleet_policy = doc.get("target_schema") == REGISTRY_FLEET_POLICY_SCHEMA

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
            if is_fleet_policy or entry.get("source_kind") == "fleet-policy":
                is_fleet_policy = True
                findings.extend(_validate_fleet_policy_entry(entry, idx, rel))

    ttl = doc.get("ttl")
    ttl_seconds: Optional[float] = None
    if ttl is not None:
        ttl_seconds = _parse_iso_duration_seconds(ttl)
        if ttl_seconds is None:
            findings.append(_err(
                "REG-DYN-001",
                f"Registry projection declares invalid ISO-8601 TTL duration: {ttl!r}.",
                path=rel,
                remediation="Declare ttl as a valid ISO-8601 duration (e.g. PT1H) or null.",
            ))

    sidecar_path = Path(f"{path}.meta.json")
    if sidecar_path.is_file() and not sidecar_path.is_symlink():
        sidecar_rel = _rel(root, sidecar_path)
        try:
            sidecar = _unique_json_load(sidecar_path)
        except Exception as exc:
            findings.append(_err(
                "REG-DRIFT-001",
                f"Registry sidecar cannot be parsed: {exc}",
                path=sidecar_rel,
                remediation="Regenerate the projection and its .meta.json sidecar together.",
            ))
        else:
            if not isinstance(sidecar, dict) or sidecar.get("schema") != REGISTRY_SIDECAR_SCHEMA:
                findings.append(_err(
                    "REG-DRIFT-001",
                    "Registry sidecar schema must be wellmanifest.registry/sidecar/v1.",
                    path=sidecar_rel,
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
                        path=sidecar_rel,
                        remediation="Rebuild projection and sidecar from the same policy revision.",
                    ))
                if sidecar.get("entryCount") != entry_count:
                    findings.append(_err(
                        "REG-DRIFT-001",
                        "Registry sidecar entryCount does not match projection entry_count.",
                        path=sidecar_rel,
                        remediation="Rebuild projection and sidecar from the same policy revision.",
                    ))
                findings.extend(_validate_sidecar_freshness(
                    sidecar,
                    is_fleet_policy=is_fleet_policy,
                    ttl=ttl,
                    ttl_seconds=ttl_seconds,
                    rel=rel,
                    sidecar_rel=sidecar_rel,
                    now=now,
                ))
                findings.extend(_validate_source_digests(
                    sidecar,
                    proj_path=path,
                    root=root,
                    sidecar_rel=sidecar_rel,
                ))
    elif is_fleet_policy and ttl is not None and ttl_seconds is not None:
        findings.append(_warn(
            "REG-DYN-001",
            f"Fleet-policy projection declares ttl={ttl!r} without a .meta.json sidecar to track freshness or sourceDigests.",
            path=rel,
            remediation="Emit the matching .meta.json sidecar with generatedAt/expiresAt and sourceDigests.",
        ))

    return findings


def _validate_sidecar(path: Path, doc: Dict[str, Any], root: Path) -> List[Finding]:
    rel = _rel(root, path)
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


def check_registry_pack(root: Path, *, now: Optional[datetime] = None) -> List[Finding]:
    """Validate wellmanifest/registry projection and sidecar artifacts under root."""
    current = datetime.now(timezone.utc) if now is None else now
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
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
            findings.extend(_validate_projection(path, doc, root, now=current))
    return findings
