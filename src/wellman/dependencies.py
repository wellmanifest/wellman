"""Governed dependency-update conformance, auditing, planning, and worktree sync.

Implements the S1 local-conformance checks and multi-ecosystem planning/sync
primitives for ``wellmanifest/dependency-updates`` cleanly without requiring
third-party runtime dependencies or PyPI network access during offline checks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

from wellman import __version__
from wellman.fleet import _primary_checkout_write_blocker, discover_repositories
from wellman.repository import canonical_repository
from wellman.validator import Finding

PLAN_SCHEMA = "wellmanifest.dependency-update-plan/v1"
INCUBATOR_PLAN_SCHEMA = "wellmanifest.incubator/dependency-update-plan/v0"
ADAPTER_REGISTRY_SCHEMA = "wellmanifest.incubator/dependency-adapters/v0"
V1_ADAPTER_REGISTRY_SCHEMA = "wellmanifest.dependency-adapters/v1"
RESULT_SCHEMA = "wellmanifest.dependency-update-result/v1"
INTERNAL_CATALOG_SCHEMA = "goal.internal-dependencies/v1"
POLICY_SCHEMA = "wellmanifest.dependency-updates/v1"
FLEET_DEPS_SCHEMA = "wellman.fleet-dependencies/v1"
DEFAULT_ADAPTER_ID = "urn:wellmanifest:adapter:wellman-deps"

_MAX_FILE_BYTES = 2 * 1024 * 1024
_PIN_HEX_LEN = {"git-sha1": 40, "git-sha256": 64, "sha256": 64}
_VALID_SELECTIONS = frozenset({"latest-compatible", "latest-stable", "security-fix"})
_VALID_MODES = frozenset({"propose-only", "verified-auto-merge"})
_VALID_DIRECTIONS = frozenset({"upgrade", "downgrade", "unknown"})
_VALID_COMPATIBILITIES = frozenset({"compatible", "breaking", "unknown"})
_ALLOWED_PLAN_SCHEMAS = frozenset({INCUBATOR_PLAN_SCHEMA, PLAN_SCHEMA})
_ALLOWED_REGISTRY_SCHEMAS = frozenset({ADAPTER_REGISTRY_SCHEMA, V1_ADAPTER_REGISTRY_SCHEMA})
_PLAN_KEYS = frozenset({
    "schema", "subject", "dependency", "adapter", "current",
    "candidate", "observation", "assessment", "policy",
})
_FORBIDDEN_AUTHORITY_KEYS = frozenset({
    "executionAuthorized", "authorized", "approval", "approvedBy", "mergeToken", "credentials",
})
_RFC3339_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)
_URI_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:[\x21-\x7e]+$")
_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_STABLE_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_GIT_PIN_RE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]+\])?\s*@\s*(git\+[^\s#;]+?)@([0-9a-fA-F]{7,64})(#[^\s;]+)?\s*(?:;.*)?$"
)
_REQ_RE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]+\])?\s*(?:(==|>=|<=|~=|!=|>|<)\s*([A-Za-z0-9._*+-]+))?"
)
_SCRIPT_WELLMAN_VER_RE = re.compile(r"""__version__\s*!=\s*["']([^"']+)["']""")
_EXPECTED_WELLMAN_VER_RE = re.compile(r"""["']wellman["']\s*:\s*["']([^"']+)["']""")
_WORKFLOW_WELLMAN_PIN_RE = re.compile(r"""pip\s+install[^\n]*["']wellman==([^"']+)["']""")
_WORKFLOW_GOAL_PIN_RE = re.compile(r"""pip\s+install[^\n]*["']goal==([^"']+)["']""")


def normalize_package_name(name: str) -> str:
    """Normalize a Python/distribution name according to PEP 503."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def _has_symlink_component(root: Path, candidate: Path) -> bool:
    if candidate.is_symlink():
        return True
    try:
        rel = candidate.relative_to(root)
    except ValueError:
        return True
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _read_bounded_text(root: Path, path: Path, max_bytes: int = _MAX_FILE_BYTES) -> Tuple[Optional[str], Optional[str]]:
    if _has_symlink_component(root, path):
        return None, "refusing symlinked path"
    try:
        st = path.stat()
    except OSError as exc:
        return None, f"cannot stat file: {exc}"
    if not path.is_file():
        return None, "expected regular file"
    if st.st_size > max_bytes:
        return None, f"file exceeds {max_bytes} byte limit"
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"cannot read file: {exc}"
    if len(raw) > max_bytes:
        return None, f"file exceeds {max_bytes} byte limit"
    return raw.decode("utf-8"), None


def _load_unique_json(text: str) -> Any:
    def _unique_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        obj: Dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"duplicate JSON key '{k}'")
            obj[k] = v
        return obj

    def _reject_const(token: str) -> Any:
        raise ValueError(f"invalid JSON constant '{token}'")

    return json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_reject_const)


def _strip_toml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:idx]
    return line


def _parse_toml_fallback(text: str) -> Dict[str, Any]:  # pragma: no cover - Python 3.9/3.10 fallback
    data: Dict[str, Any] = {}
    current_section: List[str] = []
    current_array_table: Optional[Dict[str, Any]] = None
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        raw = _strip_toml_comment(lines[idx]).strip()
        idx += 1
        if not raw:
            continue
        if raw.startswith("[[") and raw.endswith("]]"):
            sec_name = raw[2:-2].strip()
            lst = data.setdefault(sec_name, [])
            if isinstance(lst, list):
                entry: Dict[str, Any] = {}
                lst.append(entry)
                current_array_table = entry
                current_section = []
            continue
        if raw.startswith("[") and raw.endswith("]"):
            current_array_table = None
            current_section = [p.strip().strip('"').strip("'") for p in raw[1:-1].split(".") if p.strip()]
            target = data
            for part in current_section:
                nxt = target.get(part)
                if not isinstance(nxt, dict):
                    nxt = {}
                    target[part] = nxt
                target = nxt
            continue
        if "=" not in raw:
            continue
        key, rhs = raw.split("=", 1)
        key = key.strip().strip('"').strip("'")
        rhs = rhs.strip()
        while rhs.startswith("[") and rhs.count("[") > rhs.count("]") and idx < len(lines):
            rhs += " " + _strip_toml_comment(lines[idx]).strip()
            idx += 1
        value: Any = rhs
        if rhs.startswith("[") and rhs.endswith("]"):
            inner = rhs[1:-1].strip()
            value = [m.group(1) if m.group(1) is not None else m.group(2)
                     for m in re.finditer(r'"([^"]*)"|\'([^\']*)\'', inner)]
        elif (rhs.startswith('"') and rhs.endswith('"')) or (rhs.startswith("'") and rhs.endswith("'")):
            value = rhs[1:-1]
        elif rhs.startswith("{") and rhs.endswith("}"):
            kv: Dict[str, Any] = {}
            for m in re.finditer(r'([A-Za-z0-9_-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', rhs):
                kv[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
            value = kv
        if current_array_table is not None:
            current_array_table[key] = value
        else:
            target = data
            for part in current_section:
                target = target.setdefault(part, {})
            target[key] = value
    return data


def _parse_toml(text: str) -> Dict[str, Any]:
    if tomllib is not None:
        parsed = tomllib.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    return _parse_toml_fallback(text)


def _canonical_digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    ).hexdigest()


def _parse_rfc3339(value: Any) -> datetime:
    if not isinstance(value, str) or not _RFC3339_RE.fullmatch(value):
        raise ValueError("RFC3339 timestamp required")
    if value.endswith("-00:00"):
        raise ValueError("unknown local offset is not allowed")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone required")
    return parsed.astimezone(timezone.utc)


def _valid_uri(value: Any) -> bool:
    if not isinstance(value, str) or len(value) > 2048 or not _URI_RE.fullmatch(value):
        return False
    parsed = urllib.parse.urlsplit(value)
    return parsed.scheme not in {"http", "https"} or bool(parsed.hostname)


def _valid_pin(pin: Any) -> bool:
    if not isinstance(pin, dict) or set(pin.keys()) != {"kind", "digest"}:
        return False
    kind, digest = pin.get("kind"), pin.get("digest")
    if not isinstance(kind, str) or not isinstance(digest, str) or not digest.strip():
        return False
    if kind in _PIN_HEX_LEN:
        return bool(re.fullmatch(rf"[a-f0-9]{{{_PIN_HEX_LEN[kind]}}}", digest))
    return kind == "semver" and len(digest) <= 256


def _valid_release(rel: Any) -> bool:
    if not isinstance(rel, dict) or set(rel.keys()) != {"version", "pin"}:
        return False
    ver = rel.get("version")
    return isinstance(ver, str) and bool(ver.strip()) and len(ver) <= 512 and _valid_pin(rel.get("pin"))


def _valid_strings(value: Any) -> bool:
    return (
        isinstance(value, list)
        and 1 <= len(value) <= 64
        and all(isinstance(x, str) and bool(x.strip()) and len(x) <= 512 for x in value)
        and len(set(value)) == len(value)
    )


def _find_forbidden_keys(obj: Any) -> List[str]:
    found: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in _FORBIDDEN_AUTHORITY_KEYS:
                found.append(k)
            found.extend(_find_forbidden_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_forbidden_keys(item))
    return found


def validate_update_plan(
    plan: Any,
    registry: Optional[Any] = None,
    *,
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate a dependency-update plan deterministically without granting execution authority."""
    findings: List[Dict[str, str]] = []
    eval_now = now or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    try:
        clock = _parse_rfc3339(eval_now)
    except (ValueError, OverflowError):
        findings.append({"code": "DEP-CLOCK", "path": "evaluatedAt", "message": f"Invalid RFC3339 clock: {eval_now!r}"})
        clock = datetime.now(timezone.utc)

    if not isinstance(plan, dict):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:", "message": "Plan must be a JSON object."})
        return {
            "schema": RESULT_SCHEMA,
            "conformant": False,
            "executionAuthorized": False,
            "evidenceVerified": False,
            "adapterDeploymentVerified": False,
            "planDigest": _canonical_digest(plan),
            "registryDigest": _canonical_digest(registry) if registry is not None else None,
            "evaluatedAt": eval_now,
            "findings": findings,
        }

    bad_authority = sorted(set(_find_forbidden_keys(plan)))
    if bad_authority:
        findings.append({
            "code": "DEP-AUTHORITY-FORBIDDEN",
            "path": "plan:",
            "message": f"Plan must not embed authority/merge keys: {', '.join(bad_authority)}",
        })

    if set(plan.keys()) != _PLAN_KEYS:
        missing = sorted(_PLAN_KEYS - set(plan.keys()))
        extra = sorted(set(plan.keys()) - _PLAN_KEYS)
        findings.append({
            "code": "DEP-SCHEMA",
            "path": "plan:",
            "message": f"Plan keys mismatch (missing={missing}, extra={extra}).",
        })
    if plan.get("schema") not in _ALLOWED_PLAN_SCHEMAS:
        findings.append({
            "code": "DEP-SCHEMA",
            "path": "plan:schema",
            "message": f"Unsupported plan schema {plan.get('schema')!r}.",
        })

    subj = plan.get("subject")
    if not isinstance(subj, dict) or set(subj.keys()) != {"repository", "baseRevision"} or not _valid_uri(subj.get("repository")) or not _valid_pin(subj.get("baseRevision")):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:subject", "message": "Invalid subject binding."})

    dep = plan.get("dependency")
    if not isinstance(dep, dict) or set(dep.keys()) != {"ecosystem", "name", "source"} or not all(
        isinstance(dep.get(k), str) and dep[k].strip() for k in ("ecosystem", "name")
    ) or not _valid_uri(dep.get("source")):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:dependency", "message": "Invalid dependency descriptor."})

    adp = plan.get("adapter")
    if not isinstance(adp, dict) or set(adp.keys()) != {"id", "revision"} or not _valid_uri(adp.get("id")) or not _valid_pin(adp.get("revision")):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:adapter", "message": "Invalid adapter descriptor."})

    if not _valid_release(plan.get("current")):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:current", "message": "Invalid current release descriptor."})
    if not _valid_release(plan.get("candidate")):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:candidate", "message": "Invalid candidate release descriptor."})

    obs = plan.get("observation")
    if not isinstance(obs, dict) or set(obs.keys()) != {"observedAt", "expiresAt", "evidence"} or not _valid_uri(obs.get("evidence")):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:observation", "message": "Invalid observation metadata."})

    ass = plan.get("assessment")
    if (
        not isinstance(ass, dict)
        or set(ass.keys()) != {"direction", "compatibility", "prerelease"}
        or ass.get("direction") not in _VALID_DIRECTIONS
        or ass.get("compatibility") not in _VALID_COMPATIBILITIES
        or not isinstance(ass.get("prerelease"), bool)
    ):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:assessment", "message": "Invalid assessment object."})

    pol = plan.get("policy")
    pol_req = {
        "selection", "mode", "allowPrerelease", "allowedCompatibility",
        "maxObservationAgeSeconds", "requiredChecks", "requiredPlatforms",
    }
    if (
        not isinstance(pol, dict)
        or set(pol.keys()) != pol_req
        or pol.get("selection") not in _VALID_SELECTIONS
        or pol.get("mode") not in _VALID_MODES
        or not isinstance(pol.get("allowPrerelease"), bool)
        or not isinstance(pol.get("allowedCompatibility"), list)
        or not pol["allowedCompatibility"]
        or not all(x in {"compatible", "breaking"} for x in pol["allowedCompatibility"])
        or len(set(pol["allowedCompatibility"])) != len(pol["allowedCompatibility"])
        or type(pol.get("maxObservationAgeSeconds")) is not int
        or not (60 <= pol["maxObservationAgeSeconds"] <= 86400)
        or not _valid_strings(pol.get("requiredChecks"))
        or not _valid_strings(pol.get("requiredPlatforms"))
    ):
        findings.append({"code": "DEP-SCHEMA", "path": "plan:policy", "message": "Invalid update policy object."})

    if registry is not None:
        if (
            not isinstance(registry, dict)
            or registry.get("schema") not in _ALLOWED_REGISTRY_SCHEMAS
            or not isinstance(registry.get("adapters"), list)
            or not registry["adapters"]
        ):
            findings.append({"code": "DEP-SCHEMA", "path": "registry:", "message": "Invalid adapter registry."})
        else:
            seen_ids: set[str] = set()
            matched = 0
            for item in registry["adapters"]:
                if not isinstance(item, dict) or set(item.keys()) != {"id", "revision", "ecosystems", "operations"}:
                    findings.append({"code": "DEP-SCHEMA", "path": "registry:adapters", "message": "Malformed adapter entry."})
                    continue
                aid = item.get("id")
                if not _valid_uri(aid) or not _valid_pin(item.get("revision")) or not _valid_strings(item.get("ecosystems")):
                    findings.append({"code": "DEP-SCHEMA", "path": "registry:adapters", "message": "Malformed adapter fields."})
                    continue
                ops = item.get("operations")
                if not isinstance(ops, list) or set(ops) != {"discover", "resolve", "prepare", "verify"} or len(ops) != 4:
                    findings.append({"code": "DEP-ADAPTER-OPS", "path": "registry:adapters", "message": f"Adapter '{aid}' missing required operations."})
                if aid in seen_ids:
                    findings.append({"code": "DEP-ADAPTER-DUPLICATE", "path": "registry:adapters", "message": f"Duplicate adapter identity '{aid}'."})
                seen_ids.add(str(aid))
                if isinstance(adp, dict) and isinstance(dep, dict) and aid == adp.get("id") and item.get("revision") == adp.get("revision") and dep.get("ecosystem") in item.get("ecosystems", []):
                    matched += 1
            if not any(f["code"] in {"DEP-SCHEMA", "DEP-ADAPTER-DUPLICATE"} for f in findings) and matched != 1:
                findings.append({"code": "DEP-ADAPTER-UNSUPPORTED", "path": "plan:adapter", "message": "Adapter or ecosystem is not registered."})

    if not any(f["code"] in {"DEP-SCHEMA", "DEP-CLOCK"} for f in findings):
        try:
            observed = _parse_rfc3339(obs["observedAt"])
            expires = _parse_rfc3339(obs["expiresAt"])
            if (
                observed > clock
                or expires <= clock
                or expires <= observed
                or (clock - observed).total_seconds() > pol["maxObservationAgeSeconds"]
            ):
                findings.append({"code": "DEP-OBSERVATION-STALE", "path": "plan:observation", "message": "Observation is expired, future-dated, or older than maxObservationAgeSeconds."})
        except (ValueError, OverflowError) as exc:
            findings.append({"code": "DEP-OBSERVATION-STALE", "path": "plan:observation", "message": str(exc)})

        if plan["current"]["pin"] == plan["candidate"]["pin"] and plan["current"]["version"] == plan["candidate"]["version"]:
            findings.append({"code": "DEP-NO-CHANGE", "path": "plan:candidate", "message": "Current and candidate versions/pins are identical."})
        if ass["direction"] != "upgrade":
            findings.append({"code": "DEP-DIRECTION-UNSAFE", "path": "plan:assessment", "message": f"Direction must be 'upgrade', got {ass['direction']!r}."})
        if ass["compatibility"] not in pol["allowedCompatibility"]:
            findings.append({"code": "DEP-COMPATIBILITY", "path": "plan:assessment", "message": f"Compatibility {ass['compatibility']!r} disallowed by policy."})
        if pol["selection"] == "latest-compatible" and ass["compatibility"] != "compatible":
            findings.append({"code": "DEP-SELECTION", "path": "plan:policy", "message": "Selection 'latest-compatible' requires compatible assessment."})
        if ass["prerelease"] and (not pol["allowPrerelease"] or pol["selection"] == "latest-stable"):
            findings.append({"code": "DEP-PRERELEASE", "path": "plan:assessment", "message": "Prerelease candidates are disallowed under current policy."})
        if pol["mode"] == "verified-auto-merge" and (pol["allowedCompatibility"] != ["compatible"] or pol["allowPrerelease"]):
            findings.append({"code": "DEP-AUTO-MERGE-POLICY", "path": "plan:policy", "message": "verified-auto-merge forbids breaking changes and prereleases."})

    return {
        "schema": RESULT_SCHEMA,
        "conformant": not findings,
        "executionAuthorized": False,
        "evidenceVerified": False,
        "adapterDeploymentVerified": False,
        "planDigest": _canonical_digest(plan),
        "registryDigest": _canonical_digest(registry) if registry is not None else None,
        "evaluatedAt": eval_now,
        "findings": findings,
    }


def _validate_internal_catalog_document(doc: Any, path_str: str) -> List[Finding]:
    findings: List[Finding] = []
    if not isinstance(doc, dict) or doc.get("schema") != INTERNAL_CATALOG_SCHEMA:
        return [Finding(
            "DEP-CATALOG-INVALID",
            f"Expected {INTERNAL_CATALOG_SCHEMA} schema in {path_str}.",
            path=path_str,
            remediation=f"Set schema to '{INTERNAL_CATALOG_SCHEMA}' with a non-empty packages array.",
        )]
    packages = doc.get("packages")
    if not isinstance(packages, list) or not (1 <= len(packages) <= 100):
        return [Finding(
            "DEP-CATALOG-INVALID",
            f"Catalog {path_str} packages must be a list of 1..100 entries.",
            path=path_str,
            remediation="Populate packages with name, repository, registry, and versioning.",
        )]
    seen: set[str] = set()
    for idx, pkg in enumerate(packages):
        if not isinstance(pkg, dict):
            findings.append(Finding("DEP-CATALOG-INVALID", f"Catalog entry #{idx} must be an object.", path=path_str))
            continue
        name = pkg.get("name")
        repo = pkg.get("repository")
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            findings.append(Finding("DEP-CATALOG-INVALID", f"Invalid package name {name!r}.", path=path_str))
            continue
        norm = normalize_package_name(name)
        if norm in seen:
            findings.append(Finding("DEP-CATALOG-INVALID", f"Duplicate catalog package {norm!r}.", path=path_str))
        seen.add(norm)
        if not isinstance(repo, str) or not _REPO_SLUG_RE.fullmatch(repo):
            findings.append(Finding("DEP-CATALOG-INVALID", f"Invalid canonical repository {repo!r} for {norm}.", path=path_str))
        if pkg.get("registry") != "pypi" or pkg.get("versioning") != "semver":
            findings.append(Finding(
                "DEP-CATALOG-INVALID",
                f"Package {norm} must declare registry='pypi' and versioning='semver'.",
                path=path_str,
            ))
    return findings


def parse_requirement_spec(raw: str, *, group: str = "dependencies") -> Optional[Dict[str, Any]]:
    """Parse a PEP 508 dependency declaration including git+https pins."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    git_match = _GIT_PIN_RE.fullmatch(raw)
    if git_match:
        name, repo_url, rev, subdir = git_match.groups()
        repo_url = repo_url.rstrip("/")
        slug = None
        m_slug = re.search(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?$", repo_url)
        if m_slug:
            slug = m_slug.group(1)
        return {
            "name": name,
            "normalized": normalize_package_name(name),
            "group": group,
            "kind": "git-pin",
            "operator": "@git",
            "version": None,
            "git_url": repo_url,
            "git_rev": rev.lower(),
            "repository": slug,
            "subdirectory": subdir,
            "raw": raw.strip(),
        }
    req_match = _REQ_RE.match(raw)
    if not req_match:
        return None
    name, op, ver = req_match.groups()
    return {
        "name": name,
        "normalized": normalize_package_name(name),
        "group": group,
        "kind": "exact" if op == "==" else ("constraint" if op else "unpinned"),
        "operator": op,
        "version": ver,
        "git_url": None,
        "git_rev": None,
        "repository": None,
        "subdirectory": None,
        "raw": raw.strip(),
    }


def _is_literal_version(value: str) -> bool:
    """A templated install (``wellman==${standard_version}``) is not a hardcoded pin.

    The workflow may size the version from a variable or from ``${{ }}`` expansion; reporting that as
    a stale pin sends the operator to edit a file that carries no version at all.
    """
    return "$" not in value and "{" not in value and value.strip() != ""


def _scan_hardcoded_wellman_pins(root: Path) -> List[Dict[str, str]]:
    hits: List[Dict[str, str]] = []
    scripts_dir = root / "scripts"
    if scripts_dir.is_dir() and not _has_symlink_component(root, scripts_dir):
        for py in sorted(scripts_dir.glob("*.py")):
            if "wellman" not in py.name.lower():
                continue
            text, err = _read_bounded_text(root, py)
            if err or text is None:
                continue
            rel = str(py.relative_to(root))
            for match in _SCRIPT_WELLMAN_VER_RE.finditer(text):
                hits.append({"path": rel, "kind": "script-exact-version", "pinned": match.group(1)})
            for match in _EXPECTED_WELLMAN_VER_RE.finditer(text):
                hits.append({"path": rel, "kind": "script-expected-map", "pinned": match.group(1)})
    wf_dir = root / ".github" / "workflows"
    if wf_dir.is_dir() and not _has_symlink_component(root, wf_dir):
        for wf in sorted(wf_dir.glob("*.y*ml")):
            text, err = _read_bounded_text(root, wf)
            if err or text is None:
                continue
            rel = str(wf.relative_to(root))
            for match in _WORKFLOW_WELLMAN_PIN_RE.finditer(text):
                if _is_literal_version(match.group(1)):
                    hits.append({"path": rel, "kind": "workflow-wellman-pin", "pinned": match.group(1)})
            for match in _WORKFLOW_GOAL_PIN_RE.finditer(text):
                if _is_literal_version(match.group(1)):
                    hits.append({"path": rel, "kind": "workflow-goal-pin", "pinned": match.group(1)})
    return hits


def _parse_dependabot_ecosystems(text: str) -> List[str]:
    return re.findall(r"package-ecosystem:\s*[\"']?([A-Za-z0-9_-]+)[\"']?", text)


def _git_output(root: Path, *args: str, timeout: float = 10.0, strip: bool = True) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        return proc.returncode, (proc.stdout.strip() if strip else proc.stdout)
    except (subprocess.TimeoutExpired, OSError):
        return 124, ""


def _read_package_identity(root: Path) -> Tuple[Optional[str], Optional[str], str, Optional[str]]:
    """Read minimal package identity and requires-python for fast workspace discovery."""
    try:
        repository = canonical_repository(root)
    except Exception:
        repository = root.name
    pkg_name: Optional[str] = None
    pkg_ver: Optional[str] = None
    requires_python: Optional[str] = None
    pyproject_path = root / "pyproject.toml"
    if pyproject_path.exists():
        text, err = _read_bounded_text(root, pyproject_path)
        if not err and text is not None:
            try:
                pp = _parse_toml(text)
            except Exception:
                pp = {}
            proj = pp.get("project") if isinstance(pp.get("project"), dict) else {}
            if isinstance(proj.get("name"), str) and proj["name"].strip():
                pkg_name = proj["name"].strip()
            if isinstance(proj.get("version"), str) and proj["version"].strip():
                pkg_ver = proj["version"].strip()
            if isinstance(proj.get("requires-python"), str) and proj["requires-python"].strip():
                requires_python = proj["requires-python"].strip()
    version_path = root / "VERSION"
    if pkg_ver is None and version_path.is_file():
        v_text, v_err = _read_bounded_text(root, version_path, max_bytes=1024)
        if not v_err and v_text:
            pkg_ver = v_text.strip()
    return pkg_name, pkg_ver, repository, requires_python


def discover_repo_dependencies(root: Path) -> Dict[str, Any]:
    """Inspect dependency manifests, lockfiles, governance pins, and workflow traps."""
    root = root.resolve()
    try:
        repository = canonical_repository(root)
    except Exception:
        repository = root.name

    status_rc, status_out = _git_output(root, "status", "--porcelain")
    dirty_lines = [line for line in status_out.splitlines() if line.strip()] if status_rc == 0 else []
    is_git = (root / ".git").exists()

    package_name: Optional[str] = None
    package_version: Optional[str] = None
    requires_python: Optional[str] = None
    declared: List[Dict[str, Any]] = []
    wellmanifest_tool: Dict[str, Any] = {}
    parse_errors: List[str] = []

    pyproject_path = root / "pyproject.toml"
    if pyproject_path.exists():
        text, err = _read_bounded_text(root, pyproject_path)
        if err or text is None:
            parse_errors.append(f"pyproject.toml: {err}")
        else:
            try:
                pp = _parse_toml(text)
            except Exception as exc:
                pp = {}
                parse_errors.append(f"pyproject.toml: {exc}")
            proj = pp.get("project") if isinstance(pp.get("project"), dict) else {}
            raw_name = proj.get("name")
            if isinstance(raw_name, str) and raw_name.strip():
                package_name = raw_name.strip()
            raw_ver = proj.get("version")
            if isinstance(raw_ver, str) and raw_ver.strip():
                package_version = raw_ver.strip()
            raw_req_py = proj.get("requires-python")
            if isinstance(raw_req_py, str) and raw_req_py.strip():
                requires_python = raw_req_py.strip()
            for raw_req in proj.get("dependencies", []) or []:
                parsed = parse_requirement_spec(raw_req, group="dependencies")
                if parsed:
                    declared.append(parsed)
            opt_deps = proj.get("optional-dependencies")
            if isinstance(opt_deps, dict):
                for grp, items in opt_deps.items():
                    for raw_req in items or []:
                        parsed = parse_requirement_spec(raw_req, group=f"optional:{grp}")
                        if parsed:
                            declared.append(parsed)
            dep_groups = pp.get("dependency-groups")
            if isinstance(dep_groups, dict):
                for grp, items in dep_groups.items():
                    for raw_req in items or []:
                        if isinstance(raw_req, str):
                            parsed = parse_requirement_spec(raw_req, group=f"group:{grp}")
                            if parsed:
                                declared.append(parsed)
            tool_wm = (pp.get("tool") or {}).get("wellmanifest")
            if isinstance(tool_wm, dict):
                wellmanifest_tool = dict(tool_wm)

    version_path = root / "VERSION"
    if package_version is None and version_path.is_file():
        v_text, v_err = _read_bounded_text(root, version_path, max_bytes=1024)
        if not v_err and v_text:
            package_version = v_text.strip()

    locked: Dict[str, Dict[str, Any]] = {}
    uv_lock_path = root / "uv.lock"
    if uv_lock_path.exists():
        lock_text, lock_err = _read_bounded_text(root, uv_lock_path, max_bytes=8 * 1024 * 1024)
        if lock_err or lock_text is None:
            parse_errors.append(f"uv.lock: {lock_err}")
        else:
            try:
                parsed_lock = _parse_toml(lock_text)
            except Exception as exc:
                parsed_lock = {}
                parse_errors.append(f"uv.lock: {exc}")
            for pkg in parsed_lock.get("package", []) or []:
                if not isinstance(pkg, dict):
                    continue
                name = pkg.get("name")
                ver = pkg.get("version")
                if not isinstance(name, str) or not isinstance(ver, str):
                    continue
                source = pkg.get("source") if isinstance(pkg.get("source"), dict) else {}
                git_url = source.get("git")
                git_rev = None
                if isinstance(git_url, str) and "#" in git_url:
                    git_url, git_rev = git_url.split("#", 1)
                locked[normalize_package_name(name)] = {
                    "name": name,
                    "version": ver,
                    "registry": source.get("registry"),
                    "git_url": git_url,
                    "git_rev": git_rev.lower() if isinstance(git_rev, str) else None,
                    "virtual": source.get("virtual"),
                }

    internal_catalog: List[Dict[str, Any]] = []
    internal_cat_path = root / ".github" / "internal-dependencies.json"
    if internal_cat_path.exists():
        cat_text, cat_err = _read_bounded_text(root, internal_cat_path)
        if cat_err or cat_text is None:
            parse_errors.append(f".github/internal-dependencies.json: {cat_err}")
        else:
            try:
                cat_doc = _load_unique_json(cat_text)
                if isinstance(cat_doc, dict) and isinstance(cat_doc.get("packages"), list):
                    internal_catalog = list(cat_doc["packages"])
            except Exception as exc:
                parse_errors.append(f".github/internal-dependencies.json: {exc}")

    dependabot = {"present": False, "ecosystems": [], "governance_conflict": False}
    dep_yml = root / ".github" / "dependabot.yml"
    has_allocator = (root / "project" / "new-ticket.sh").is_file()
    if dep_yml.exists():
        dep_text, dep_err = _read_bounded_text(root, dep_yml)
        if not dep_err and dep_text is not None:
            dependabot = {
                "present": True,
                "ecosystems": _parse_dependabot_ecosystems(dep_text),
                "governance_conflict": has_allocator or (root / ".governance" / "manifest.json").is_file(),
            }

    gov_standard: Dict[str, Any] = {}
    manifest_path = root / ".governance" / "manifest.json"
    if manifest_path.exists():
        mf_text, mf_err = _read_bounded_text(root, manifest_path)
        if mf_err or mf_text is None:
            parse_errors.append(f".governance/manifest.json: {mf_err}")
        else:
            try:
                mf_doc = _load_unique_json(mf_text)
                std = mf_doc.get("standard") if isinstance(mf_doc, dict) else {}
                if isinstance(std, dict):
                    gov_standard = {
                        "id": std.get("id"),
                        "version": std.get("version"),
                        "revision": std.get("revision"),
                        "has_lock": (root / ".governance" / "manifest.lock.json").is_file(),
                    }
            except Exception as exc:
                parse_errors.append(f".governance/manifest.json: {exc}")

    hardcoded = _scan_hardcoded_wellman_pins(root)
    primary_blocker = _primary_checkout_write_blocker(root)

    return {
        "repository": repository,
        "path": str(root),
        "is_git": is_git,
        "package_name": package_name,
        "normalized_package_name": normalize_package_name(package_name) if package_name else None,
        "package_version": package_version,
        "requires_python": requires_python,
        "clean": not dirty_lines,
        "dirty_count": len(dirty_lines),
        "has_ticket_allocator": has_allocator,
        "primary_write_blocker": primary_blocker,
        "declared": declared,
        "locked": locked,
        "wellmanifest_tool": wellmanifest_tool,
        "internal_catalog": internal_catalog,
        "dependabot": dependabot,
        "governance_standard": gov_standard,
        "hardcoded_pins": hardcoded,
        "has_uv_lock": uv_lock_path.is_file(),
        "has_pyproject": pyproject_path.is_file(),
        "has_package_json": (root / "package.json").is_file(),
        "has_cargo_toml": (root / "Cargo.toml").is_file(),
        "parse_errors": parse_errors,
    }


def _discover_fleet_repositories(root: Path, recursive: Optional[bool] = None) -> List[Path]:
    """Discover repositories cleanly even when top-level repos and org folders coexist."""
    resolved = root.resolve()
    if recursive is not None:
        return discover_repositories(resolved, recursive)
    if (resolved / ".git").exists():
        return [resolved]
    has_org_subdirs = (
        resolved.is_dir()
        and any(
            child.is_dir() and not child.name.startswith(".") and not (child / ".git").exists()
            for child in resolved.iterdir()
        )
    )
    return discover_repositories(resolved, True if has_org_subdirs else None)


def discover_workspace_sources(workspace_root: Path) -> Dict[str, Any]:
    """Discover local sibling package versions and Wellmanifest standard revisions."""
    workspace_root = workspace_root.resolve()
    packages: Dict[str, Dict[str, Any]] = {}
    repositories: Dict[str, Dict[str, Any]] = {}
    standards: Dict[str, Dict[str, Any]] = {}

    for repo_path in _discover_fleet_repositories(workspace_root, recursive=None):
        pkg_name, pkg_ver, repo_id, req_py = _read_package_identity(repo_path)
        rc_head, head_sha = _git_output(repo_path, "rev-parse", "HEAD")
        head = head_sha if rc_head == 0 and re.fullmatch(r"[0-9a-f]{40}", head_sha) else None

        norm = normalize_package_name(pkg_name) if pkg_name else None
        entry = {
            "name": pkg_name or repo_path.name,
            "normalized": norm or normalize_package_name(repo_path.name),
            "repository": repo_id,
            "path": str(repo_path),
            "version": pkg_ver,
            "requires_python": req_py,
            "head_sha": head,
        }
        if repo_id:
            repositories[repo_id] = entry
        if norm and pkg_ver:
            packages[norm] = entry
        # Track wellmanifest/new-project canonical version + HEAD for standard-pin drift audit.
        if repo_id == "wellmanifest/new-project" or repo_path.name == "new-project":
            v_file = repo_path / "VERSION"
            if v_file.is_file():
                v_text, v_err = _read_bounded_text(repo_path, v_file, max_bytes=1024)
                if not v_err and v_text:
                    standards["wellmanifest/new-project"] = {
                        "id": "wellmanifest/new-project",
                        "version": v_text.strip(),
                        "revision": head,
                        "path": str(repo_path),
                    }
    return {
        "workspace_root": str(workspace_root),
        "packages": packages,
        "repositories": repositories,
        "standards": standards,
    }


def _semver_tuple(value: Optional[str]) -> Optional[Tuple[int, ...]]:
    if not isinstance(value, str):
        return None
    stripped = value.strip().lstrip("v")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", stripped):
        return None
    return tuple(int(part) for part in stripped.split("."))


def _compare_versions(current: Optional[str], target: Optional[str]) -> Optional[int]:
    c_key = _semver_tuple(current)
    t_key = _semver_tuple(target)
    if c_key is None or t_key is None:
        return None
    max_len = max(len(c_key), len(t_key))
    c_pad = c_key + (0,) * (max_len - len(c_key))
    t_pad = t_key + (0,) * (max_len - len(t_key))
    if c_pad < t_pad:
        return -1
    if c_pad > t_pad:
        return 1
    return 0


_PY_SPEC_CLAUSE_RE = re.compile(r"(==|>=|~=|!=|<=|>|<)\s*([0-9]+(?:\.[0-9]+)*)")
_MARKER_PY_FLOOR_RE = re.compile(
    r"""(?<![A-Za-z0-9_])python_version\s*(>=|==)\s*['"]([0-9]+(?:\.[0-9]+)*)['"]"""
)


def _min_python_tuple(spec: Optional[str]) -> Optional[Tuple[int, int]]:
    """Parse minimum (major, minor) floor from a PEP 440 requires-python specifier."""
    if not isinstance(spec, str) or not spec.strip():
        return None
    floors: List[Tuple[int, int]] = []
    for op, raw_ver in _PY_SPEC_CLAUSE_RE.findall(spec):
        parts = [int(p) for p in raw_ver.split(".")]
        if not parts:
            continue
        major = parts[0]
        minor = parts[1] if len(parts) > 1 else 0
        if op in {">=", "==", "~="}:
            floors.append((major, minor))
        elif op == ">":
            floors.append((major, minor + 1))
    return max(floors) if floors else None


def _marker_min_python_tuple(raw: str) -> Optional[Tuple[int, int]]:
    """Extract minimum (major, minor) floor from a PEP 508 python_version marker."""
    if not isinstance(raw, str) or ";" not in raw:
        return None
    _, marker = raw.split(";", 1)
    floors: List[Tuple[int, int]] = []
    for _, raw_ver in _MARKER_PY_FLOOR_RE.findall(marker):
        parts = [int(p) for p in raw_ver.split(".")]
        if parts:
            floors.append((parts[0], parts[1] if len(parts) > 1 else 0))
    return max(floors) if floors else None


def _is_python_compatible(
    consumer_min: Optional[Tuple[int, int]],
    candidate_requires_python: Optional[str],
) -> bool:
    """Return False when candidate requires a strictly newer Python than consumer_min."""
    if consumer_min is None:
        return True
    cand_min = _min_python_tuple(candidate_requires_python)
    if cand_min is None:
        return True
    return cand_min <= consumer_min


def _release_requires_python(files: List[Dict[str, Any]], fallback: Optional[str]) -> Optional[str]:
    """Select effective requires_python for a PyPI release's distribution files."""
    specs = [
        f.get("requires_python").strip()
        for f in files
        if isinstance(f, dict) and not f.get("yanked") and isinstance(f.get("requires_python"), str) and f.get("requires_python").strip()
    ]
    if not specs:
        return fallback
    best_floor: Optional[Tuple[int, int]] = None
    best_spec: Optional[str] = None
    for spec in specs:
        floor = _min_python_tuple(spec)
        if floor is not None and (best_floor is None or floor < best_floor):
            best_floor = floor
            best_spec = spec
    return best_spec or specs[0]


def fetch_pypi_latest_compatible_version(
    package_name: str,
    *,
    min_python: Optional[Tuple[int, int]] = None,
    timeout: float = 10.0,
) -> Tuple[Optional[str], Optional[str]]:
    """Query pypi.org strictly for (latest_compatible, higher_incompatible_if_any)."""
    norm = normalize_package_name(package_name)
    if not _NAME_RE.fullmatch(norm):
        return None, None
    url = f"https://pypi.org/pypi/{norm}/json"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.geturl() != url:
                return None, None
            raw = resp.read(_MAX_FILE_BYTES + 1)
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        return None, None
    if len(raw) > _MAX_FILE_BYTES:
        return None, None
    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception:
        return None, None
    releases = doc.get("releases")
    if not isinstance(releases, dict):
        return None, None
    info_doc = doc.get("info") if isinstance(doc.get("info"), dict) else {}
    info_ver = info_doc.get("version")
    info_req_py = info_doc.get("requires_python") if isinstance(info_doc.get("requires_python"), str) else None

    best_compat: Optional[Tuple[Tuple[int, int, int], str]] = None
    best_overall: Optional[Tuple[Tuple[int, int, int], str]] = None
    for ver, files in releases.items():
        m = _STABLE_SEMVER_RE.fullmatch(ver)
        if not m or not isinstance(files, list):
            continue
        if not any(isinstance(f, dict) and not f.get("yanked") for f in files):
            continue
        key = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if best_overall is None or key > best_overall[0]:
            best_overall = (key, ver)
        fallback = info_req_py if ver == info_ver else None
        rel_req_py = _release_requires_python(files, fallback)
        if _is_python_compatible(min_python, rel_req_py):
            if best_compat is None or key > best_compat[0]:
                best_compat = (key, ver)

    compat_ver = best_compat[1] if best_compat is not None else None
    overall_ver = best_overall[1] if best_overall is not None else None
    higher_incompat = overall_ver if (overall_ver and overall_ver != compat_ver) else None
    return compat_ver, higher_incompat


def fetch_pypi_latest_version(package_name: str, *, timeout: float = 10.0) -> Optional[str]:
    """Query pypi.org strictly (no host redirect) for highest non-yanked stable SemVer release."""
    ver, _ = fetch_pypi_latest_compatible_version(package_name, min_python=None, timeout=timeout)
    return ver


def check_dependency_updates(root: Path) -> List[Finding]:
    """Run deterministic S1 conformance validation for wellmanifest/dependency-updates."""
    root = root.resolve()
    info = discover_repo_dependencies(root)
    findings: List[Finding] = []

    for err in info["parse_errors"]:
        findings.append(Finding(
            "GOV-DEP-PLAN-INVALID",
            f"Malformed dependency metadata: {err}",
            path=".governance",
            remediation="Fix malformed JSON/TOML or remove symlinked dependency metadata.",
        ))

    cat_path = root / ".github" / "internal-dependencies.json"
    if cat_path.is_file():
        cat_text, cat_err = _read_bounded_text(root, cat_path)
        if not cat_err and cat_text is not None:
            try:
                cat_doc = _load_unique_json(cat_text)
                findings.extend(_validate_internal_catalog_document(cat_doc, ".github/internal-dependencies.json"))
            except Exception as exc:
                findings.append(Finding("GOV-DEP-CATALOG-INVALID", f"Invalid catalog JSON: {exc}", path=".github/internal-dependencies.json"))

    plan_path = root / ".governance" / "dependency-update-plan.json"
    reg_path = root / ".governance" / "dependency-adapters.json"
    registry_doc = None
    if reg_path.exists():
        r_text, r_err = _read_bounded_text(root, reg_path)
        if r_err or r_text is None:
            findings.append(Finding("GOV-DEP-PLAN-INVALID", f"Invalid dependency-adapters.json: {r_err}", path=".governance/dependency-adapters.json"))
        else:
            try:
                registry_doc = _load_unique_json(r_text)
            except Exception as exc:
                findings.append(Finding("GOV-DEP-PLAN-INVALID", f"Invalid dependency-adapters.json JSON: {exc}", path=".governance/dependency-adapters.json"))

    if plan_path.exists():
        p_text, p_err = _read_bounded_text(root, plan_path)
        if p_err or p_text is None:
            findings.append(Finding("GOV-DEP-PLAN-INVALID", f"Invalid dependency-update-plan.json: {p_err}", path=".governance/dependency-update-plan.json"))
        else:
            try:
                plan_doc = _load_unique_json(p_text)
                res = validate_update_plan(plan_doc, registry=registry_doc)
                for item in res["findings"]:
                    findings.append(Finding(
                        item["code"],
                        item["message"],
                        path=".governance/dependency-update-plan.json",
                        remediation="Regenerate a fresh propose-only dependency update plan via `wellman deps plan`.",
                    ))
            except Exception as exc:
                findings.append(Finding("GOV-DEP-PLAN-INVALID", f"Malformed dependency-update-plan.json: {exc}", path=".governance/dependency-update-plan.json"))

    pol_path = root / ".governance" / "dependency-updates.json"
    if pol_path.exists():
        pol_text, pol_err = _read_bounded_text(root, pol_path)
        if pol_err or pol_text is None:
            findings.append(Finding("GOV-DEP-PLAN-INVALID", f"Invalid dependency-updates.json: {pol_err}", path=".governance/dependency-updates.json"))
        else:
            try:
                pol_doc = _load_unique_json(pol_text)
                if not isinstance(pol_doc, dict) or pol_doc.get("schema") != POLICY_SCHEMA:
                    findings.append(Finding(
                        "GOV-DEP-PLAN-INVALID",
                        f"dependency-updates.json must declare schema='{POLICY_SCHEMA}'.",
                        path=".governance/dependency-updates.json",
                    ))
                bad_keys = _find_forbidden_keys(pol_doc)
                if bad_keys:
                    findings.append(Finding(
                        "DEP-AUTHORITY-FORBIDDEN",
                        f"Policy must not embed authority fields: {', '.join(sorted(set(bad_keys)))}",
                        path=".governance/dependency-updates.json",
                    ))
            except Exception as exc:
                findings.append(Finding("GOV-DEP-PLAN-INVALID", f"Malformed dependency-updates.json: {exc}", path=".governance/dependency-updates.json"))

    has_any_policy = pol_path.is_file() or plan_path.is_file() or cat_path.is_file()
    if not has_any_policy:
        findings.append(Finding(
            "GOV-DEPENDENCY-UPDATES-MISSING",
            "Repository requires wellmanifest/dependency-updates but lacks .governance/dependency-updates.json or .github/internal-dependencies.json.",
            path=".governance/dependency-updates.json",
            remediation="Create .governance/dependency-updates.json or run `wellman deps plan --root .`.",
        ))

    if info["dependabot"]["governance_conflict"]:
        findings.append(Finding(
            "GOV-DEP-DEPENDABOT-CONFLICT",
            ".github/dependabot.yml bypasses wellmanifest/new-project ticket allocation, worktree v5, and lease checks.",
            path=".github/dependabot.yml",
            remediation="Replace direct Dependabot PR automation with governed `wellman deps plan` / `wellman deps sync` ticket PRs.",
        ))

    for hit in info["hardcoded_pins"]:
        if hit["pinned"] != __version__:
            findings.append(Finding(
                "GOV-DEP-HARDCODED-VERSION",
                f"Hardcoded exact wellman pin '{hit['pinned']}' lags behind runtime wellman {__version__}.",
                path=hit["path"],
                remediation="Avoid hardcoded exact wellman== patch assertions or sync through a governed ticket PR.",
            ))

    return findings


def _load_validator_registry(path: Optional[Path]) -> Optional[set[str]]:
    if path is None or not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    repos = doc.get("repositories") if isinstance(doc, dict) else None
    if isinstance(repos, dict):
        return {k for k in repos.keys() if isinstance(k, str)}
    out: set[str] = set()
    for entry in repos or []:
        if isinstance(entry, dict) and isinstance(entry.get("full_name"), str):
            out.add(entry["full_name"])
        elif isinstance(entry, str):
            out.add(entry)
    return out


def audit_repository_dependencies(
    root: Path,
    *,
    workspace_sources: Optional[Dict[str, Any]] = None,
    catalog: Optional[Dict[str, Dict[str, Any]]] = None,
    include_pypi: bool = False,
    target_packages: Optional[Sequence[str]] = None,
    validator_admitted: Optional[set[str]] = None,
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare a repository's dependencies and governance pin against current targets."""
    info = discover_repo_dependencies(root)
    ws_pkgs = (workspace_sources or {}).get("packages", {})
    ws_repos = (workspace_sources or {}).get("repositories", {})
    ws_stds = (workspace_sources or {}).get("standards", {})
    pkg_filter = {normalize_package_name(p) for p in target_packages} if target_packages else None
    eval_now = now or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    repo_min_py = _min_python_tuple(info.get("requires_python"))
    stale_dependencies: List[Dict[str, Any]] = []
    pypi_cache: Dict[Tuple[str, Optional[Tuple[int, int]]], Tuple[Optional[str], Optional[str]]] = {}

    def _pypi_for(norm: str, min_py: Optional[Tuple[int, int]]) -> Tuple[Optional[str], Optional[str]]:
        if not include_pypi:
            return None, None
        cache_key = (norm, min_py)
        if cache_key not in pypi_cache:
            pypi_cache[cache_key] = fetch_pypi_latest_compatible_version(norm, min_python=min_py)
        return pypi_cache[cache_key]

    seen_norms: set[str] = set()
    for req in info["declared"]:
        norm = req["normalized"]
        if pkg_filter and norm not in pkg_filter:
            continue
        seen_norms.add(norm)
        locked = info["locked"].get(norm)
        target_ws = ws_pkgs.get(norm) or (ws_repos.get(req["repository"]) if req.get("repository") else None)
        marker_min_py = _marker_min_python_tuple(req.get("raw", ""))
        effective_min_py = max(p for p in (repo_min_py, marker_min_py) if p is not None) if (repo_min_py or marker_min_py) else None
        ws_python_ok = _is_python_compatible(effective_min_py, target_ws.get("requires_python")) if target_ws else True
        pypi_ver, incompat_pypi_ver = (None, None) if req["kind"] == "git-pin" else _pypi_for(norm, effective_min_py)

        target_ver = ((target_ws or {}).get("version") or pypi_ver) if ws_python_ok else pypi_ver
        target_sha = (target_ws or {}).get("head_sha")
        cur_locked_ver = locked.get("version") if locked else req.get("version")
        cur_git_rev = (locked.get("git_rev") if locked and locked.get("git_rev") else req.get("git_rev"))

        reasons: List[str] = []
        if ws_python_ok and target_ws and req["kind"] == "git-pin" and target_sha and cur_git_rev and not target_sha.startswith(cur_git_rev) and cur_git_rev != target_sha:
            reasons.append("DEP-GIT-PIN-BEHIND")
        if target_ver and cur_locked_ver and _compare_versions(cur_locked_ver, target_ver) == -1:
            if locked:
                reasons.append("DEP-PIN-BEHIND-WORKSPACE" if (target_ws and ws_python_ok) else "DEP-LOCK-BEHIND-PYPI")
            elif req["kind"] == "exact":
                reasons.append("DEP-EXACT-PIN-BEHIND")
            elif req["kind"] == "constraint":
                reasons.append("DEP-FLOOR-BEHIND")
        if not ws_python_ok:
            reasons.append("DEP-PYTHON-INCOMPATIBLE")
        elif incompat_pypi_ver and (not target_ver or _compare_versions(cur_locked_ver, target_ver) != -1):
            reasons.append("DEP-PYTHON-INCOMPATIBLE")
        if target_ws and ws_python_ok and pypi_ver and target_ws.get("version") and _compare_versions(pypi_ver, target_ws["version"]) == -1:
            reasons.append("DEP-PYPI-STALE-VS-SOURCE")

        if reasons:
            stale_dependencies.append({
                "name": req["name"],
                "normalized": norm,
                "group": req["group"],
                "declaration_kind": req["kind"],
                "declared_version": req["version"],
                "declared_git_rev": req["git_rev"],
                "locked_version": locked.get("version") if locked else None,
                "locked_git_rev": locked.get("git_rev") if locked else None,
                "workspace_version": target_ws["version"] if target_ws else None,
                "workspace_head_sha": target_sha,
                "workspace_repository": target_ws["repository"] if target_ws else None,
                "workspace_python_compatible": ws_python_ok,
                "target_requires_python": target_ws.get("requires_python") if target_ws else None,
                "pypi_version": pypi_ver,
                "incompatible_pypi_version": incompat_pypi_ver,
                "reasons": reasons,
            })

    # Also check internal-dependencies catalog packages tracked only in uv.lock.
    for entry in info["internal_catalog"]:
        norm = normalize_package_name(entry.get("name", ""))
        if not norm or norm in seen_norms or (pkg_filter and norm not in pkg_filter):
            continue
        locked = info["locked"].get(norm)
        target_ws = ws_pkgs.get(norm)
        ws_python_ok = _is_python_compatible(repo_min_py, target_ws.get("requires_python")) if target_ws else True
        pypi_ver, _ = _pypi_for(norm, repo_min_py)
        target_ver = pypi_ver or (target_ws.get("version") if (target_ws and ws_python_ok) else None)
        if locked and target_ver and _compare_versions(locked.get("version"), target_ver) == -1:
            stale_dependencies.append({
                "name": entry["name"],
                "normalized": norm,
                "group": "internal-catalog",
                "declaration_kind": "catalog",
                "declared_version": None,
                "declared_git_rev": None,
                "locked_version": locked.get("version"),
                "locked_git_rev": locked.get("git_rev"),
                "workspace_version": target_ws["version"] if target_ws else None,
                "workspace_head_sha": (target_ws or {}).get("head_sha"),
                "workspace_repository": entry.get("repository"),
                "workspace_python_compatible": ws_python_ok,
                "target_requires_python": target_ws.get("requires_python") if target_ws else None,
                "pypi_version": pypi_ver,
                "incompatible_pypi_version": None,
                "reasons": ["DEP-PIN-BEHIND-WORKSPACE" if (target_ws and ws_python_ok) else "DEP-LOCK-BEHIND-PYPI"],
            })

    # Check standard-version drift against new-project.
    standard_drift: Optional[Dict[str, Any]] = None
    gov = info["governance_standard"]
    np_target = ws_stds.get("wellmanifest/new-project")
    if gov and np_target and _compare_versions(gov.get("version"), np_target.get("version")) == -1:
        standard_drift = {
            "code": "DEP-STANDARD-BEHIND",
            "standard_id": gov.get("id"),
            "current_version": gov.get("version"),
            "target_version": np_target.get("version"),
            "target_revision": np_target.get("revision"),
        }

    # Check if repo imports workspace packages absent from .github/internal-dependencies.json.
    cat_names = {normalize_package_name(x.get("name", "")) for x in info["internal_catalog"]}
    missing_from_catalog = []
    if info["internal_catalog"]:
        for req in info["declared"]:
            if req["normalized"] in ws_pkgs and req["normalized"] not in cat_names:
                missing_from_catalog.append(req["normalized"])

    admitted = (info["repository"] in validator_admitted) if validator_admitted is not None else None
    needs_attention = bool(
        stale_dependencies
        or standard_drift
        or info["dependabot"]["governance_conflict"]
        or info["hardcoded_pins"]
        or missing_from_catalog
    )
    blockers: List[str] = []
    if not info["clean"]:
        blockers.append("working tree is dirty")
    if info["primary_write_blocker"]:
        blockers.append(info["primary_write_blocker"])
    if admitted is False:
        blockers.append("repository not enrolled in direct-pr-registry.json")

    return {
        "repository": info["repository"],
        "path": info["path"],
        "clean": info["clean"],
        "dirty_count": info["dirty_count"],
        "has_ticket_allocator": info["has_ticket_allocator"],
        "has_uv_lock": info["has_uv_lock"],
        "admitted_pr_validator": admitted,
        "ready_for_worktree_sync": info["clean"] and (info["primary_write_blocker"] is None),
        "needs_attention": needs_attention,
        "blockers": blockers,
        "stale_dependencies": stale_dependencies,
        "standard_drift": standard_drift,
        "dependabot": info["dependabot"],
        "hardcoded_pins": info["hardcoded_pins"],
        "missing_from_internal_catalog": sorted(set(missing_from_catalog)),
        "evaluatedAt": eval_now,
    }


def build_dependency_update_plan(
    audit_report: Dict[str, Any],
    *,
    now: Optional[str] = None,
    ttl_seconds: int = 3600,
) -> Dict[str, Any]:
    """Convert an audit result into schema-conformant propose-only dependency update plans."""
    eval_dt = _parse_rfc3339(now) if now else datetime.now(timezone.utc).replace(microsecond=0)
    obs_iso = eval_dt.isoformat().replace("+00:00", "Z")
    exp_iso = (eval_dt + timedelta(seconds=max(60, min(86400, ttl_seconds)))).isoformat().replace("+00:00", "Z")
    repo_root = Path(audit_report["path"])
    rc_head, head_sha = _git_output(repo_root, "rev-parse", "HEAD")
    base_digest = head_sha if rc_head == 0 and re.fullmatch(r"[0-9a-f]{40}", head_sha) else "0" * 40
    adapter_digest = hashlib.sha256(f"wellman:{__version__}".encode("utf-8")).hexdigest()
    repo_uri = f"https://github.com/{audit_report['repository']}"
    plans: List[Dict[str, Any]] = []

    for item in audit_report.get("stale_dependencies", []):
        ws_compat = item.get("workspace_python_compatible", True)
        cur_ver = item.get("locked_version") or item.get("declared_version") or "0.0.0"
        cand_ver = item.get("pypi_version") if not ws_compat else (item.get("workspace_version") or item.get("pypi_version"))
        if not cand_ver:
            continue
        cur_pin_kind = "git-sha1" if item.get("locked_git_rev") or item.get("declared_git_rev") else "sha256"
        cur_pin_digest = (
            (item.get("locked_git_rev") or item.get("declared_git_rev") or "").ljust(40, "0")[:40]
            if cur_pin_kind == "git-sha1"
            else hashlib.sha256(f"{item['normalized']}=={cur_ver}".encode("utf-8")).hexdigest()
        )
        cand_pin_kind = "git-sha1" if (ws_compat and item.get("workspace_head_sha")) else "sha256"
        cand_pin_digest = (
            item["workspace_head_sha"]
            if cand_pin_kind == "git-sha1"
            else hashlib.sha256(f"{item['normalized']}=={cand_ver}".encode("utf-8")).hexdigest()
        )
        plan_obj = {
            "schema": INCUBATOR_PLAN_SCHEMA,
            "subject": {
                "repository": repo_uri,
                "baseRevision": {"kind": "git-sha1", "digest": base_digest},
            },
            "dependency": {
                "ecosystem": "python",
                "name": item["normalized"],
                "source": (
                    f"https://github.com/{item['workspace_repository']}"
                    if (ws_compat and item.get("workspace_repository"))
                    else "https://pypi.org/simple"
                ),
            },
            "adapter": {
                "id": DEFAULT_ADAPTER_ID,
                "revision": {"kind": "sha256", "digest": adapter_digest},
            },
            "current": {"version": str(cur_ver), "pin": {"kind": cur_pin_kind, "digest": cur_pin_digest}},
            "candidate": {"version": str(cand_ver), "pin": {"kind": cand_pin_kind, "digest": cand_pin_digest}},
            "observation": {
                "observedAt": obs_iso,
                "expiresAt": exp_iso,
                "evidence": f"urn:wellman:dependency-audit:{audit_report['repository']}:{item['normalized']}",
            },
            "assessment": {"direction": "upgrade", "compatibility": "compatible", "prerelease": False},
            "policy": {
                "selection": "latest-compatible",
                "mode": "propose-only",
                "allowPrerelease": False,
                "allowedCompatibility": ["compatible"],
                "maxObservationAgeSeconds": ttl_seconds,
                "requiredChecks": ["governance-check", "pytest", "independent-review"],
                "requiredPlatforms": ["linux"],
            },
        }
        plans.append(plan_obj)

    return {
        "schema": PLAN_SCHEMA,
        "executionAuthorized": False,
        "repository": audit_report["repository"],
        "path": audit_report["path"],
        "generatedAt": obs_iso,
        "planCount": len(plans),
        "plans": plans,
    }


def audit_fleet_dependencies(
    root: Path,
    *,
    recursive: Optional[bool] = None,
    workspace_root: Optional[Path] = None,
    catalog_path: Optional[Path] = None,
    include_pypi: bool = False,
    packages: Optional[Sequence[str]] = None,
    validator_registry_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Audit all repositories beneath root for dependency, standard, and pin drift."""
    ws_root = (workspace_root or root).resolve()
    workspace_sources = discover_workspace_sources(ws_root)
    validator_admitted = _load_validator_registry(validator_registry_path)
    repos = _discover_fleet_repositories(root, recursive)
    entries = [
        audit_repository_dependencies(
            repo_path,
            workspace_sources=workspace_sources,
            include_pypi=include_pypi,
            target_packages=packages,
            validator_admitted=validator_admitted,
        )
        for repo_path in repos
    ]
    outdated = [e for e in entries if e["needs_attention"]]
    return {
        "schema": FLEET_DEPS_SCHEMA,
        "root": str(Path(root).resolve()),
        "workspace_root": str(ws_root),
        "include_pypi": include_pypi,
        "total_repositories": len(entries),
        "outdated_repositories": len(outdated),
        "clean_outdated_repositories": sum(1 for e in outdated if e["clean"]),
        "dirty_repositories": sum(1 for e in entries if not e["clean"]),
        "dependabot_conflicts": sum(1 for e in entries if e["dependabot"]["governance_conflict"]),
        "hardcoded_pin_repositories": sum(1 for e in entries if e["hardcoded_pins"]),
        "standard_drift_repositories": sum(1 for e in entries if e["standard_drift"] is not None),
        "known_workspace_packages": len(workspace_sources["packages"]),
        "repositories": entries,
    }


def emit_dependency_update_tickets(fleet_report: Dict[str, Any]) -> Dict[str, Any]:
    """Export Planfile-compatible governed remediation requests for outdated repositories."""
    tickets: List[Dict[str, Any]] = []
    for entry in fleet_report.get("repositories", []):
        if not entry.get("needs_attention"):
            continue
        repo_name = entry["repository"]
        stale_names = [s["normalized"] for s in entry.get("stale_dependencies", [])]
        tid = "DEP-" + hashlib.sha256(f"{repo_name}:{entry['path']}".encode("utf-8")).hexdigest()[:8]
        reasons: List[str] = []
        if stale_names:
            reasons.append("stale deps: " + ", ".join(stale_names))
        if entry.get("standard_drift"):
            sd = entry["standard_drift"]
            reasons.append(f"standard {sd['current_version']} -> {sd['target_version']}")
        if entry.get("dependabot", {}).get("governance_conflict"):
            reasons.append("dependabot.yml governance conflict")
        if entry.get("hardcoded_pins"):
            reasons.append("hardcoded wellman version pins")

        tickets.append({
            "id": tid,
            "name": f"[DEPS] {repo_name}: upgrade ({'; '.join(reasons[:2])})",
            "title": f"[DEPS] {repo_name}: upgrade ({'; '.join(reasons[:2])})",
            "description": f"Repository `{repo_name}` (`{entry['path']}`): " + "; ".join(reasons),
            "priority": "high" if entry.get("dependabot", {}).get("governance_conflict") else "medium",
            "tier": "hygiene",
            "labels": ["wellmanifest", "dependency-updates"],
            "target_repo": repo_name,
            "target_path": entry["path"],
            "status": "blocked",
            "schema": "planfile.tickets/v1",
            "execution": {
                "queue": "dependency-updates",
                "state": "blocked",
                "last_error": "native_admission_required",
            },
            "source": {
                "tool": "wellman",
                "context": {
                    "native_admission_required": True,
                    "target_repo": repo_name,
                    "target_path": entry["path"],
                    "stale_packages": stale_names,
                },
            },
        })
    return {
        "schema": "planfile.tickets/v1",
        "source": "wellman.fleet-deps",
        "count": len(tickets),
        "tickets": tickets,
    }


def _rewrite_pyproject_dependencies(
    text: str,
    replacements: Dict[str, Dict[str, Any]],
) -> Tuple[str, List[Dict[str, Any]]]:
    changes: List[Dict[str, Any]] = []
    out_lines: List[str] = []
    # Allow opposite quotes inside a single-line TOML string literal (e.g. "pkg>=1.0; python_version >= '3.10'").
    str_lit_re = re.compile(r'"([^"\n]+)"|\'([^\'\n]+)\'')
    for line in text.splitlines(keepends=True):
        new_line = line
        for match in str_lit_re.finditer(line):
            quote = '"' if match.group(1) is not None else "'"
            candidate = match.group(1) if match.group(1) is not None else match.group(2)
            parsed = parse_requirement_spec(candidate)
            if not parsed or parsed["normalized"] not in replacements:
                continue
            target = replacements[parsed["normalized"]]
            updated_spec = candidate
            if parsed["kind"] == "git-pin" and target.get("workspace_head_sha") and parsed["git_rev"] != target["workspace_head_sha"]:
                updated_spec = candidate.replace(
                    f"@{parsed['git_rev']}",
                    f"@{target['workspace_head_sha']}",
                    1,
                )
            elif parsed["kind"] in {"exact", "constraint"} and target.get("version") and _compare_versions(parsed.get("version"), target["version"]) == -1:
                updated_spec = re.sub(
                    rf"({re.escape(str(parsed['operator']))}\s*){re.escape(str(parsed['version']))}",
                    rf"\g<1>{target['version']}",
                    candidate,
                    count=1,
                )
            if updated_spec != candidate:
                new_line = new_line.replace(f"{quote}{candidate}{quote}", f"{quote}{updated_spec}{quote}", 1)
                changes.append({
                    "file": "pyproject.toml",
                    "package": parsed["normalized"],
                    "before": candidate,
                    "after": updated_spec,
                })
        out_lines.append(new_line)
    return "".join(out_lines), changes


def _unrelated_dirty_paths(root: Path) -> List[str]:
    rc, status_out = _git_output(root, "status", "--porcelain", "--untracked-files=all", strip=False)
    if rc != 0:
        return ["<git-status-failed>"]
    unrelated: List[str] = []
    for raw in status_out.splitlines():
        if not raw.strip():
            continue
        rel = raw[3:].strip().split(" -> ")[-1].strip('"')
        if (
            rel in {"project/TICKETS.md", "TODO.md"}
            or rel.startswith("project/ticket-")
            or rel.startswith(".subactor/")
        ):
            continue
        unrelated.append(rel)
    return unrelated


def apply_worktree_dependency_updates(
    root: Path,
    *,
    workspace_sources: Optional[Dict[str, Any]] = None,
    packages: Optional[Sequence[str]] = None,
    include_pypi: bool = False,
    sync_catalog: bool = False,
    relock: bool = False,
    apply: bool = False,
) -> Dict[str, Any]:
    """Prepare or apply bounded dependency updates strictly inside a clean ticket worktree."""
    root = root.resolve()
    blocker = _primary_checkout_write_blocker(root)
    info = discover_repo_dependencies(root)
    blockers: List[str] = []
    if blocker:
        blockers.append(blocker)
    if not info["clean"]:
        unrelated = _unrelated_dirty_paths(root) if blocker is None else ["working tree is dirty"]
        if unrelated:
            blockers.append(
                "working tree has unrelated dirty changes: " + ", ".join(unrelated[:5])
                if blocker is None
                else "working tree is dirty"
            )

    audit = audit_repository_dependencies(
        root,
        workspace_sources=workspace_sources,
        include_pypi=include_pypi,
        target_packages=packages,
    )
    replacements: Dict[str, Dict[str, Any]] = {}
    for item in audit["stale_dependencies"]:
        ws_compat = item.get("workspace_python_compatible", True)
        if not ws_compat and not item.get("pypi_version"):
            continue
        ver = (
            item.get("pypi_version")
            if (include_pypi and item.get("pypi_version")) or not ws_compat
            else item.get("workspace_version")
        )
        cur_ver = item.get("locked_version") or item.get("declared_version")
        if not ver and not (ws_compat and item.get("workspace_head_sha")):
            continue
        if ver and cur_ver and _compare_versions(cur_ver, ver) != -1 and not (ws_compat and item.get("declaration_kind") == "git-pin"):
            continue
        replacements[item["normalized"]] = {
            "version": ver,
            "workspace_head_sha": item.get("workspace_head_sha") if ws_compat else None,
        }

    planned_changes: List[Dict[str, Any]] = []
    pyproject_path = root / "pyproject.toml"
    new_pyproject_text: Optional[str] = None
    if pyproject_path.is_file() and replacements:
        pp_text, pp_err = _read_bounded_text(root, pyproject_path)
        if not pp_err and pp_text is not None:
            rewritten, pp_changes = _rewrite_pyproject_dependencies(pp_text, replacements)
            if pp_changes:
                planned_changes.extend(pp_changes)
                new_pyproject_text = rewritten

    cat_path = root / ".github" / "internal-dependencies.json"
    new_cat_bytes: Optional[bytes] = None
    if sync_catalog and cat_path.is_file() and audit["missing_from_internal_catalog"] and workspace_sources:
        c_text, c_err = _read_bounded_text(root, cat_path)
        if not c_err and c_text is not None:
            cat_doc = _load_unique_json(c_text)
            if isinstance(cat_doc, dict) and isinstance(cat_doc.get("packages"), list):
                added = list(cat_doc["packages"])
                for norm in audit["missing_from_internal_catalog"]:
                    ws = workspace_sources["packages"].get(norm)
                    if ws and _REPO_SLUG_RE.fullmatch(ws["repository"]):
                        added.append({
                            "name": norm,
                            "repository": ws["repository"],
                            "registry": "pypi",
                            "versioning": "semver",
                        })
                        planned_changes.append({
                            "file": ".github/internal-dependencies.json",
                            "package": norm,
                            "action": "add-catalog-entry",
                        })
                cat_doc["packages"] = added
                new_cat_bytes = (json.dumps(cat_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    if blockers or not apply:
        return {
            "repository": info["repository"],
            "path": str(root),
            "applied": False,
            "dry_run": not apply,
            "blockers": blockers,
            "planned_changes": planned_changes,
            "relock_ran": False,
        }

    if new_pyproject_text is not None:
        pyproject_path.write_text(new_pyproject_text, encoding="utf-8")
    if new_cat_bytes is not None:
        cat_path.write_bytes(new_cat_bytes)

    relock_ran = False
    relock_error: Optional[str] = None
    if relock and info["has_uv_lock"]:
        uv_bin = shutil.which("uv")
        if not uv_bin:
            relock_error = "uv executable not found on PATH"
        else:
            upgrade_args: List[str] = []
            for pkg in sorted(replacements):
                upgrade_args.extend(["--upgrade-package", pkg])
            if upgrade_args:
                proc = subprocess.run(
                    [uv_bin, "lock", *upgrade_args],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=120,
                )
                relock_ran = proc.returncode == 0
                if proc.returncode != 0:
                    relock_error = proc.stderr.strip() or f"uv lock exited with {proc.returncode}"

    return {
        "repository": info["repository"],
        "path": str(root),
        "applied": bool(planned_changes or relock_ran),
        "dry_run": False,
        "blockers": [],
        "applied_changes": planned_changes,
        "relock_ran": relock_ran,
        "relock_error": relock_error,
    }


def _print_payload(payload: Dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    if payload.get("schema") == FLEET_DEPS_SCHEMA:
        print(
            f"fleet-deps: repos={payload['total_repositories']} "
            f"outdated={payload['outdated_repositories']} "
            f"clean_outdated={payload['clean_outdated_repositories']} "
            f"dependabot_conflicts={payload['dependabot_conflicts']} "
            f"standard_drift={payload['standard_drift_repositories']}"
        )
        for repo in payload.get("repositories", []):
            if not repo.get("needs_attention"):
                continue
            deps = ", ".join(s["normalized"] for s in repo.get("stale_dependencies", [])) or "-"
            std = repo.get("standard_drift")
            std_msg = f" std={std['current_version']}->{std['target_version']}" if std else ""
            print(f"  {repo['repository']} clean={repo['clean']} deps=[{deps}]{std_msg}")
        return
    if payload.get("schema") == RESULT_SCHEMA:
        status = "CONFORMANT" if payload["conformant"] else "NON_CONFORMANT"
        print(f"{status} (executionAuthorized={payload['executionAuthorized']})")
        for item in payload.get("findings", []):
            print(f"  [{item.get('code')}] {item.get('path')}: {item.get('message')}")
        return
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _resolve_ws(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    ws_root = getattr(args, "workspace_root", None)
    if not ws_root:
        return None
    return discover_workspace_sources(Path(ws_root))


def cmd_deps_check(args: argparse.Namespace) -> int:
    admitted = _load_validator_registry(
        Path(args.validator_registry) if args.validator_registry else None
    )
    report = audit_repository_dependencies(
        Path(args.root),
        workspace_sources=_resolve_ws(args),
        include_pypi=args.pypi,
        target_packages=args.package or None,
        validator_admitted=admitted,
    )
    _print_payload(report, args.json)
    if args.fail_on_outdated and report["needs_attention"]:
        return 2
    return 0


def cmd_deps_plan(args: argparse.Namespace) -> int:
    report = audit_repository_dependencies(
        Path(args.root),
        workspace_sources=_resolve_ws(args),
        include_pypi=args.pypi,
        target_packages=args.package or None,
    )
    plan_doc = build_dependency_update_plan(report)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(plan_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _print_payload(plan_doc, args.json)
    return 0


def cmd_deps_sync(args: argparse.Namespace) -> int:
    result = apply_worktree_dependency_updates(
        Path(args.root),
        workspace_sources=_resolve_ws(args),
        packages=args.package or None,
        include_pypi=args.pypi,
        sync_catalog=args.sync_catalog,
        relock=args.relock,
        apply=args.apply,
    )
    _print_payload(result, args.json)
    if args.apply and result.get("blockers"):
        return 2
    if result.get("relock_error"):
        return 2
    return 0


def cmd_deps_validate_plan(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    try:
        plan_doc = _load_unique_json(plan_path.read_text(encoding="utf-8"))
        reg_doc = (
            _load_unique_json(Path(args.registry).read_text(encoding="utf-8"))
            if args.registry
            else None
        )
    except Exception as exc:
        err = {"schema": RESULT_SCHEMA, "conformant": False, "executionAuthorized": False, "error": str(exc), "findings": []}
        _print_payload(err, args.json)
        return 1
    res = validate_update_plan(plan_doc, registry=reg_doc, now=args.now)
    _print_payload(res, args.json)
    return 0 if res["conformant"] else 1


def cmd_fleet_deps(args: argparse.Namespace) -> int:
    report = audit_fleet_dependencies(
        Path(args.root),
        recursive=args.recursive,
        workspace_root=Path(args.workspace_root) if args.workspace_root else None,
        include_pypi=args.pypi,
        packages=args.package or None,
        validator_registry_path=Path(args.validator_registry) if args.validator_registry else None,
    )
    _print_payload(report, args.json)
    if args.emit_planfile:
        tickets_doc = emit_dependency_update_tickets(report)
        target_path = Path(args.emit_planfile)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(json.dumps(tickets_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.fail_on_outdated and report["outdated_repositories"] > 0:
        return 2
    return 0


def add_parser(subparsers: Any) -> None:
    """Register `wellman deps` subcommands on the root CLI parser."""
    p_deps = subparsers.add_parser("deps", help="Audit, plan, and safely sync package dependencies")
    deps_sub = p_deps.add_subparsers(dest="deps_command", required=True)

    for cmd_name, handler, help_text in (
        ("check", cmd_deps_check, "Audit dependencies, governance pins, and Dependabot conflicts"),
        ("plan", cmd_deps_plan, "Generate a propose-only dependency update plan JSON"),
        ("sync", cmd_deps_sync, "Dry-run or apply dependency updates inside a clean ticket worktree"),
    ):
        sp = deps_sub.add_parser(cmd_name, help=help_text)
        sp.add_argument("--root", "-r", default=".")
        sp.add_argument("--workspace-root", help="Workspace root of sibling checkouts (e.g. ~/github)")
        sp.add_argument("--package", "-p", action="append", default=[], help="Restrict to specific package name")
        sp.add_argument("--pypi", action="store_true", help="Also query PyPI stable releases (online)")
        sp.add_argument("--json", action="store_true")
        if cmd_name == "check":
            sp.add_argument("--validator-registry", help="Optional path to direct-pr-registry.json")
            sp.add_argument("--fail-on-outdated", action="store_true")
        elif cmd_name == "plan":
            sp.add_argument("--output", "-o", help="Optional file path to write the plan JSON")
        elif cmd_name == "sync":
            sp.add_argument("--sync-catalog", action="store_true", help="Add imported sibling packages to .github/internal-dependencies.json")
            sp.add_argument("--relock", action="store_true", help="Run `uv lock --upgrade-package` after updating manifests")
            sp.add_argument("--apply", action="store_true", help="Write changes inside a linked ticket worktree")
        sp.set_defaults(func=handler)

    sp_val = deps_sub.add_parser("validate-plan", help="Validate a dependency update plan JSON")
    sp_val.add_argument("plan", help="Path to plan JSON")
    sp_val.add_argument("--registry", help="Optional adapter registry JSON")
    sp_val.add_argument("--now", help="Explicit RFC3339 UTC timestamp")
    sp_val.add_argument("--json", action="store_true")
    sp_val.set_defaults(func=cmd_deps_validate_plan)


def add_fleet_deps_parser(fleet_commands: Any) -> None:
    """Register `wellman fleet deps` subcommand."""
    sp = fleet_commands.add_parser("deps", help="Audit dependency and standard drift across a repository fleet")
    sp.add_argument("--root", "-r", default=".")
    sp.add_argument("--workspace-root", help="Optional root of sibling source repositories")
    sp.add_argument("--recursive", dest="recursive", action="store_true", default=None)
    sp.add_argument("--no-recursive", dest="recursive", action="store_false")
    sp.add_argument("--package", "-p", action="append", default=[])
    sp.add_argument("--pypi", action="store_true")
    sp.add_argument("--validator-registry", help="Optional path to direct-pr-registry.json")
    sp.add_argument("--emit-planfile", help="Export governed Planfile remediation tickets JSON")
    sp.add_argument("--fail-on-outdated", action="store_true")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_fleet_deps)

