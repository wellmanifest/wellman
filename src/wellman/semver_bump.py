"""Material-change SemVer bump enforcement (SEMVER-025) and carrier parity (SEMVER-026)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

from wellman.validator import Finding

BUMP_POLICY_SCHEMA = "wellmanifest.semver/bump-policy/v1"
VALID_FORMATS = frozenset({"plain", "toml-project", "json-version", "python-dunder", "c-define"})
_MAX_FILE_BYTES = 2 * 1024 * 1024

SEMVER_RE = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<prerelease>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+(?P<buildmetadata>[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)
SAFE_RELPATH_RE = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.(?:/|$))(?!.*\\).+$")

DEFAULT_NON_MATERIAL_PATHS: Tuple[str, ...] = (
    "project/**",
    "TODO.md",
    "CHANGELOG.md",
    "README.md",
    "docs/**",
    ".governance/**",
    ".subactor/**",
    ".githooks/**",
    ".github/**",
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".cursor/**",
    ".aider.conf.yml",
    ".wellmanifest/**",
    "standards/**",
    "tests/**",
    "test/**",
    "errors/**",
    "*.md",
)

_ALLOWED_POLICY_KEYS = frozenset({
    "$schema",
    "schema",
    "version",
    "authority",
    "effect_model",
    "enforcement",
    "primary_version_file",
    "default_bump",
    "require_changelog",
    "synchronized_files",
    "material_paths",
    "non_material_paths",
    "excluded_dirs",
})


def _git_env() -> Dict[str, str]:
    # Keep the executor's repository discovery boundary. Inherited repository,
    # worktree, index and configuration overrides must still be discarded.
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_") or key == "GIT_CEILING_DIRECTORIES"
    }


def _has_symlink(root: Path, candidate: Path) -> bool:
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


def _read_text_bounded(root: Path, rel_path: str) -> Tuple[Optional[str], Optional[str]]:
    if not SAFE_RELPATH_RE.fullmatch(rel_path):
        return None, f"unsafe relative path '{rel_path}'"
    target = root / rel_path
    if _has_symlink(root, target):
        return None, f"refusing symlink path '{rel_path}'"
    if not target.is_file():
        return None, f"missing file '{rel_path}'"
    try:
        st = target.stat()
    except OSError as exc:
        return None, f"cannot stat '{rel_path}': {exc}"
    if st.st_size > _MAX_FILE_BYTES:
        return None, f"file '{rel_path}' exceeds {_MAX_FILE_BYTES} bytes"
    try:
        raw = target.read_bytes()
    except OSError as exc:
        return None, f"cannot read '{rel_path}': {exc}"
    if len(raw) > _MAX_FILE_BYTES:
        return None, f"file '{rel_path}' exceeds {_MAX_FILE_BYTES} bytes"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return None, f"file '{rel_path}' is not UTF-8: {exc}"


def _load_unique_json_text(text: str) -> Dict[str, Any]:
    def hook(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        obj: Dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"duplicate JSON key '{k}'")
            obj[k] = v
        return obj

    data = json.loads(text, object_pairs_hook=hook)
    if not isinstance(data, dict):
        raise ValueError("expected JSON object")
    return data


def _strip_dot_slash(value: str) -> str:
    clean = value.replace("\\", "/")
    while clean.startswith("./"):
        clean = clean[2:]
    return clean.lstrip("/")


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    norm = _strip_dot_slash(pattern)
    parts: List[str] = ["^"]
    idx = 0
    while idx < len(norm):
        ch = norm[idx]
        if ch == "*":
            if idx + 1 < len(norm) and norm[idx + 1] == "*":
                if idx + 2 < len(norm) and norm[idx + 2] == "/":
                    parts.append("(?:.+/)?")
                    idx += 3
                    continue
                parts.append(".*")
                idx += 2
                continue
            parts.append("[^/]*")
        elif ch == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(ch))
        idx += 1
    parts.append("$")
    return re.compile("".join(parts))


def _matches_any(rel_path: str, patterns: Sequence[str]) -> bool:
    clean = _strip_dot_slash(rel_path)
    return any(_glob_to_regex(pat).fullmatch(clean) is not None for pat in patterns)


def parse_semver(raw: str) -> Tuple[int, int, int, Tuple[str, ...], Optional[str]]:
    """Parse a SemVer 2.0.0 string into comparable components."""
    text = raw.strip()
    match = SEMVER_RE.fullmatch(text)
    if not match:
        raise ValueError(f"Invalid SemVer 2.0.0 version: {raw!r}")
    pre_raw = match.group("prerelease")
    pre = tuple(pre_raw.split(".")) if pre_raw else ()
    return (
        int(match.group("major")),
        int(match.group("minor")),
        int(match.group("patch")),
        pre,
        match.group("buildmetadata"),
    )


def _cmp_pre_id(left: str, right: str) -> int:
    if left.isdigit() and right.isdigit():
        li, ri = int(left), int(right)
        return -1 if li < ri else (1 if li > ri else 0)
    if left.isdigit() != right.isdigit():
        return -1 if left.isdigit() else 1
    return -1 if left < right else (1 if left > right else 0)


def compare_semver(left: str, right: str) -> int:
    """Compare two SemVer strings (-1 if left < right, 0 if equal, 1 if left > right)."""
    lmaj, lmin, lpat, lpre, _ = parse_semver(left)
    rmaj, rmin, rpat, rpre, _ = parse_semver(right)
    for lv, rv in ((lmaj, rmaj), (lmin, rmin), (lpat, rpat)):
        if lv != rv:
            return -1 if lv < rv else 1
    if not lpre and not rpre:
        return 0
    if not lpre:
        return 1
    if not rpre:
        return -1
    for li, ri in zip(lpre, rpre):
        cmp = _cmp_pre_id(li, ri)
        if cmp != 0:
            return cmp
    if len(lpre) != len(rpre):
        return -1 if len(lpre) < len(rpre) else 1
    return 0


def increment_semver(raw: str, part: str = "patch") -> str:
    """Increment major, minor, or patch component of a SemVer string."""
    maj, min_, pat, _, _ = parse_semver(raw)
    if part == "major":
        return f"{maj + 1}.0.0"
    if part == "minor":
        return f"{maj}.{min_ + 1}.0"
    if part == "patch":
        return f"{maj}.{min_}.{pat + 1}"
    raise ValueError(f"Unsupported SemVer part '{part}'")


def validate_bump_policy_doc(doc: Dict[str, Any], rel: str) -> List[Finding]:
    """Validate a wellmanifest.semver/bump-policy/v1 policy mapping."""
    findings: List[Finding] = []

    def err(code: str, msg: str, rem: str) -> None:
        findings.append(Finding(code=code, message=msg, severity="ERROR", path=rel, remediation=rem))

    unknown = sorted(set(doc) - _ALLOWED_POLICY_KEYS)
    if unknown:
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} has unknown bump-policy fields: {', '.join(unknown)}.",
            "Remove unsupported properties per schemas/bump-policy.schema.json.")
    if doc.get("schema") != BUMP_POLICY_SCHEMA:
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} schema must equal '{BUMP_POLICY_SCHEMA}'.",
            f"Set schema to '{BUMP_POLICY_SCHEMA}'.")
    if not SEMVER_RE.fullmatch(str(doc.get("version") or "")):
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} must declare valid SemVer 'version'.",
            "Set version to a valid SemVer 2.0.0 string.")
    if doc.get("authority") != "none" or doc.get("effect_model") != "read-only-conformance":
        err("SEMVER-POLICY-001", f"{rel} must keep authority='none' and effect_model='read-only-conformance'.",
            "Bump policy contracts are read-only conformance declarations without authority.")
    if doc.get("enforcement") not in ("enforce", "advisory"):
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} 'enforcement' must be 'enforce' or 'advisory'.",
            "Set enforcement to 'enforce' or 'advisory'.")
    primary = doc.get("primary_version_file")
    if not isinstance(primary, str) or not SAFE_RELPATH_RE.fullmatch(primary):
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} has unsafe or missing 'primary_version_file'.",
            "Declare a relative non-traversing path like 'VERSION'.")
    if doc.get("default_bump") not in ("patch", "minor", "major"):
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} 'default_bump' must be patch, minor, or major.",
            "Set default_bump to 'patch', 'minor', or 'major'.")
    if not isinstance(doc.get("require_changelog"), bool):
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} 'require_changelog' must be a boolean.",
            "Set require_changelog to true or false.")

    synced = doc.get("synchronized_files")
    if not isinstance(synced, list):
        err("GOV-SEMVER-POLICY-INVALID", f"{rel} 'synchronized_files' must be an array.",
            "Declare synchronized_files as a list of {path, format} objects.")
    else:
        for idx, item in enumerate(synced):
            if not isinstance(item, dict):
                err("GOV-SEMVER-POLICY-INVALID", f"{rel} synchronized_files[{idx}] must be an object.",
                    "Use {path, format} object.")
                continue
            extra = sorted(set(item) - {"path", "format", "key"})
            if extra:
                err("GOV-SEMVER-POLICY-INVALID", f"{rel} synchronized_files[{idx}] has unknown keys: {', '.join(extra)}.",
                    "Only path, format, and key are allowed.")
            sp = item.get("path")
            fmt = item.get("format")
            if not isinstance(sp, str) or not SAFE_RELPATH_RE.fullmatch(sp):
                err("GOV-SEMVER-POLICY-INVALID", f"{rel} synchronized_files[{idx}] invalid path '{sp}'.",
                    "Use a safe relative path.")
            if fmt not in VALID_FORMATS:
                err("GOV-SEMVER-POLICY-INVALID", f"{rel} synchronized_files[{idx}] invalid format '{fmt}'.",
                    f"Use one of: {', '.join(sorted(VALID_FORMATS))}.")

    for field in ("material_paths", "non_material_paths"):
        if field in doc:
            vals = doc[field]
            if not isinstance(vals, list) or any(not isinstance(p, str) or not SAFE_RELPATH_RE.fullmatch(p) for p in vals):
                err("GOV-SEMVER-POLICY-INVALID", f"{rel} '{field}' must be an array of safe relative path globs.",
                    f"Fix {field} entries.")
    if "excluded_dirs" in doc:
        vals = doc["excluded_dirs"]
        if not isinstance(vals, list) or any(not isinstance(d, str) or not d or "/" in d or "\\" in d for d in vals):
            err("GOV-SEMVER-POLICY-INVALID", f"{rel} 'excluded_dirs' must be directory names without separators.",
                "Use plain directory names in excluded_dirs.")

    return findings


def default_bump_policy() -> Dict[str, Any]:
    return {
        "schema": BUMP_POLICY_SCHEMA,
        "version": "0.2.0",
        "authority": "none",
        "effect_model": "read-only-conformance",
        "enforcement": "enforce",
        "primary_version_file": "VERSION",
        "default_bump": "patch",
        "require_changelog": False,
        "synchronized_files": [],
        "non_material_paths": list(DEFAULT_NON_MATERIAL_PATHS),
    }


def load_bump_policy(root: Path) -> Tuple[Optional[Dict[str, Any]], str, List[Finding]]:
    """Load .governance/semver-policy.json if present; otherwise return defaults."""
    for rel in (".governance/semver-policy.json", "semver-policy.json"):
        cand = root / rel
        if cand.exists() or cand.is_symlink():
            text, err = _read_text_bounded(root, rel)
            if err is not None or text is None:
                return None, rel, [Finding(
                    code="GOV-SEMVER-POLICY-INVALID",
                    message=f"Cannot read {rel}: {err}",
                    severity="ERROR",
                    path=rel,
                    remediation="Ensure bump policy file is a bounded regular UTF-8 JSON file.",
                )]
            try:
                doc = _load_unique_json_text(text)
            except Exception as exc:
                return None, rel, [Finding(
                    code="GOV-SEMVER-POLICY-INVALID",
                    message=f"Invalid JSON in {rel}: {exc}",
                    severity="ERROR",
                    path=rel,
                    remediation="Provide a valid JSON object without duplicate keys.",
                )]
            findings = validate_bump_policy_doc(doc, rel)
            if findings:
                return None, rel, findings
            return doc, rel, []
    return default_bump_policy(), "(default)", []


def _run_git(root: Path, *args: str) -> Tuple[int, str, str]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
        env=_git_env(),
    )
    return proc.returncode, proc.stdout, proc.stderr


def _read_source_text(
    root: Path,
    rel_path: str,
    *,
    git_ref: Optional[str] = None,
    staged: bool = False,
) -> Tuple[Optional[str], Optional[str]]:
    if staged:
        rc, out, err = _run_git(root, "show", f":{rel_path}")
        if rc == 0:
            return out, None
        return _read_text_bounded(root, rel_path)
    if git_ref and git_ref != "WORKTREE":
        rc, out, err = _run_git(root, "show", f"{git_ref}:{rel_path}")
        if rc != 0:
            return None, f"missing '{rel_path}' at {git_ref}"
        return out, None
    return _read_text_bounded(root, rel_path)


def _parse_toml_fallback(text: str) -> Dict[str, Any]:
    section = ""
    project: Dict[str, Any] = {}
    package: Dict[str, Any] = {}
    dyn: Dict[str, Any] = {}
    hatch_ver: Dict[str, Any] = {}
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" not in line:
            continue
        key, val = [p.strip() for p in line.split("=", 1)]
        key = key.strip("\"'")
        if key == "dynamic" and section == "project" and val.startswith("[") and val.endswith("]"):
            items = [x.strip().strip("\"'") for x in val[1:-1].split(",") if x.strip()]
            project["dynamic"] = items
            continue
        if key == "version" and val.startswith("{") and val.endswith("}"):
            m = re.search(r'file\s*=\s*["\']([^"\']+)["\']', val)
            if m:
                target = dyn if section == "tool.setuptools.dynamic" else {}
                target["version"] = {"file": m.group(1)}
            continue
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            unquoted = val[1:-1]
            if section == "project":
                project[key] = unquoted
            elif section == "package":
                package[key] = unquoted
            elif section == "tool.hatch.version" and key == "path":
                hatch_ver["path"] = unquoted
    out: Dict[str, Any] = {}
    if project:
        out["project"] = project
    if package:
        out["package"] = package
    tool: Dict[str, Any] = {}
    if dyn:
        tool["setuptools"] = {"dynamic": dyn}
    if hatch_ver:
        tool["hatch"] = {"version": hatch_ver}
    if tool:
        out["tool"] = tool
    return out


def _parse_toml_text(text: str) -> Dict[str, Any]:
    if tomllib is not None:
        doc = tomllib.loads(text)
        return doc if isinstance(doc, dict) else {}
    return _parse_toml_fallback(text)


def extract_carrier_version_from_text(
    text: str,
    spec: Dict[str, Any],
    *,
    primary_version_file: str = "VERSION",
    primary_version: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], bool]:
    """Extract (version, error, is_dynamic_reference) from carrier file text."""
    fmt = str(spec.get("format") or "plain")
    key = spec.get("key")
    path_label = str(spec.get("path") or "<carrier>")

    if fmt == "plain":
        val = text.strip()
        if not val:
            return None, f"{path_label} is empty", False
        return val, None, False

    if fmt == "json-version":
        try:
            doc = _load_unique_json_text(text)
        except Exception as exc:
            return None, f"invalid JSON in {path_label}: {exc}", False
        field = str(key or "version")
        val = doc.get(field)
        if not isinstance(val, str) or not val.strip():
            return None, f"{path_label} missing '{field}' string", False
        return val.strip(), None, False

    if fmt == "toml-project":
        try:
            doc = _parse_toml_text(text)
        except Exception as exc:
            return None, f"invalid TOML in {path_label}: {exc}", False
        proj = doc.get("project") if isinstance(doc.get("project"), dict) else {}
        pkg = doc.get("package") if isinstance(doc.get("package"), dict) else {}
        dynamic = proj.get("dynamic") if isinstance(proj.get("dynamic"), list) else []
        tool = doc.get("tool") if isinstance(doc.get("tool"), dict) else {}
        if "version" in dynamic:
            st_dyn = ((tool.get("setuptools") or {}).get("dynamic") or {}) if isinstance(tool.get("setuptools"), dict) else {}
            st_ver = st_dyn.get("version") if isinstance(st_dyn, dict) else None
            hatch_ver = ((tool.get("hatch") or {}).get("version") or {}) if isinstance(tool.get("hatch"), dict) else {}
            ref_file = (
                st_ver.get("file") if isinstance(st_ver, dict)
                else (hatch_ver.get("path") if isinstance(hatch_ver, dict) else None)
            )
            if isinstance(ref_file, str) and PurePosixPath(ref_file).as_posix() == PurePosixPath(primary_version_file).as_posix():
                return primary_version, None, True
            if isinstance(ref_file, str):
                return primary_version, None, True
        ver = proj.get("version") or pkg.get("version")
        if not isinstance(ver, str) or not ver.strip():
            return None, f"{path_label} missing static or dynamic version", False
        return ver.strip(), None, False

    if fmt == "python-dunder":
        attr = str(key or "__version__")
        pat = re.compile(rf"^{re.escape(attr)}\s*=\s*['\"]([^'\"]+)['\"]", re.MULTILINE)
        match = pat.search(text)
        if not match:
            return None, f"{path_label} missing {attr} assignment", False
        return match.group(1).strip(), None, False

    if fmt == "c-define":
        keys = [str(key)] if key else ["FIRMWARE_VERSION", "APP_VERSION", "VERSION"]
        for k in keys:
            pat = re.compile(rf"^\s*#define\s+{re.escape(k)}\s+\"([^\"]+)\"", re.MULTILINE)
            match = pat.search(text)
            if match:
                return match.group(1).strip(), None, False
        return None, f"{path_label} missing #define {'/'.join(keys)}", False

    return None, f"unsupported carrier format '{fmt}'", False


def read_carrier_version(
    root: Path,
    spec: Dict[str, Any],
    *,
    git_ref: Optional[str] = None,
    staged: bool = False,
    primary_version_file: str = "VERSION",
    primary_version: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], bool]:
    rel_path = str(spec.get("path") or "")
    text, err = _read_source_text(root, rel_path, git_ref=git_ref, staged=staged)
    if err is not None or text is None:
        return None, err, False
    return extract_carrier_version_from_text(
        text,
        spec,
        primary_version_file=primary_version_file,
        primary_version=primary_version,
    )


def check_version_sync(
    root: Path,
    policy: Optional[Dict[str, Any]] = None,
    *,
    git_ref: Optional[str] = None,
    staged: bool = False,
) -> List[Finding]:
    """Validate primary SemVer and carrier synchronization (SEMVER-026)."""
    if policy is None:
        loaded, _, load_findings = load_bump_policy(root)
        if load_findings or loaded is None:
            return load_findings
        policy = loaded

    primary = str(policy.get("primary_version_file") or "VERSION")
    findings: List[Finding] = []
    prim_ver, prim_err, _ = read_carrier_version(
        root,
        {"path": primary, "format": "plain"},
        git_ref=git_ref,
        staged=staged,
        primary_version_file=primary,
    )
    if prim_err is not None or prim_ver is None:
        findings.append(Finding(
            code="GOV-SEMVER-MISSING",
            message=f"Primary version file '{primary}' could not be read: {prim_err}",
            severity="ERROR",
            path=primary,
            remediation=f"Create '{primary}' with a valid SemVer 2.0.0 version string.",
        ))
        return findings

    if not SEMVER_RE.fullmatch(prim_ver):
        findings.append(Finding(
            code="GOV-SEMVER-VERSION-INVALID",
            message=f"Primary version file '{primary}' contains invalid SemVer '{prim_ver}'.",
            severity="ERROR",
            path=primary,
            remediation=f"Write a valid SemVer 2.0.0 string in '{primary}'.",
        ))
        return findings

    for item in policy.get("synchronized_files") or []:
        if not isinstance(item, dict):
            continue
        c_path = str(item.get("path") or "")
        c_ver, c_err, _ = read_carrier_version(
            root,
            item,
            git_ref=git_ref,
            staged=staged,
            primary_version_file=primary,
            primary_version=prim_ver,
        )
        if c_err is not None or c_ver is None:
            findings.append(Finding(
                code="SEMVER-026",
                message=f"Synchronized version carrier '{c_path}' unreadable or missing version: {c_err}",
                severity="ERROR",
                path=c_path,
                remediation=f"Ensure '{c_path}' declares version matching '{primary}' ({prim_ver}).",
            ))
        elif c_ver != prim_ver:
            findings.append(Finding(
                code="SEMVER-026",
                message=f"Version drift in '{c_path}': found '{c_ver}', expected '{prim_ver}' from '{primary}'.",
                severity="ERROR",
                path=c_path,
                remediation=f"Synchronize '{c_path}' to '{prim_ver}' (e.g. via `wellman bump`).",
            ))
    return findings


def check_bump_against_base(
    root: Path,
    *,
    base: Optional[str] = None,
    head: str = "HEAD",
    staged: bool = False,
) -> Tuple[Dict[str, Any], List[Finding]]:
    """Evaluate SEMVER-025 (material change increment) and SEMVER-026 (carrier parity)."""
    policy, policy_path, load_findings = load_bump_policy(root)
    if load_findings or policy is None:
        return {"ok": False, "policy": policy_path, "status": "invalid_policy"}, load_findings

    primary = str(policy.get("primary_version_file") or "VERSION")
    enforcement = str(policy.get("enforcement") or "enforce")
    sev = "WARNING" if enforcement == "advisory" else "ERROR"
    synced_paths = {str(x.get("path")) for x in policy.get("synchronized_files") or [] if isinstance(x, dict)}
    carrier_paths = {primary} | synced_paths

    if staged:
        rc, out, err = _run_git(root, "diff", "--cached", "--name-only")
        if rc != 0:
            return {"ok": False, "status": "git_error"}, [Finding(
                code="SEMVER-025", message=f"git diff --cached failed: {err.strip()}", severity="ERROR", path=primary
            )]
        changed_paths = [line.strip() for line in out.splitlines() if line.strip()]
        base_ref: Optional[str] = "HEAD" if _run_git(root, "rev-parse", "--verify", "HEAD")[0] == 0 else None
        head_ref = "STAGED"
    else:
        target_base = base or "origin/main"
        merge_head = "HEAD" if head == "WORKTREE" else head
        rc_mb, mb_out, mb_err = _run_git(root, "merge-base", target_base, merge_head)
        if rc_mb != 0:
            return {"ok": False, "status": "git_error"}, [Finding(
                code="SEMVER-025",
                message=f"git merge-base {target_base} {merge_head} failed: {mb_err.strip()}",
                severity="ERROR",
                path=primary,
            )]
        merge_base = mb_out.strip()
        if head == "WORKTREE":
            rc, out, err = _run_git(root, "diff", "--name-only", merge_base)
        else:
            rc, out, err = _run_git(root, "diff", "--name-only", f"{merge_base}..{head}")
        if rc != 0:
            return {"ok": False, "status": "git_error"}, [Finding(
                code="SEMVER-025", message=f"git diff failed: {err.strip()}", severity="ERROR", path=primary
            )]
        changed_paths = [line.strip() for line in out.splitlines() if line.strip()]
        base_ref = merge_base
        head_ref = head

    material_globs = list(policy.get("material_paths") or [])
    non_material_globs = list(policy.get("non_material_paths") or DEFAULT_NON_MATERIAL_PATHS)

    material_files: List[str] = []
    non_material_files: List[str] = []
    for raw_path in changed_paths:
        norm = _strip_dot_slash(PurePosixPath(raw_path.replace("\\", "/")).as_posix())
        if norm in carrier_paths:
            non_material_files.append(norm)
            continue
        is_material = _matches_any(norm, material_globs) if material_globs else not _matches_any(norm, non_material_globs)
        if is_material:
            material_files.append(norm)
        else:
            non_material_files.append(norm)

    findings: List[Finding] = []
    head_ver, head_err, _ = read_carrier_version(
        root,
        {"path": primary, "format": "plain"},
        git_ref=None if staged else head_ref,
        staged=staged,
        primary_version_file=primary,
    )
    base_ver: Optional[str] = None
    base_present = False
    if base_ref is not None:
        bv, berr, _ = read_carrier_version(
            root,
            {"path": primary, "format": "plain"},
            git_ref=base_ref,
            staged=False,
            primary_version_file=primary,
        )
        if berr is None and bv is not None:
            base_ver = bv
            base_present = True

    if material_files:
        if head_err is not None or head_ver is None or not SEMVER_RE.fullmatch(head_ver):
            findings.append(Finding(
                code="SEMVER-025",
                message=f"Material changes ({len(material_files)} files) require a valid SemVer version in '{primary}': {head_err or head_ver}",
                severity=sev,
                path=primary,
                remediation=f"Add or fix '{primary}' and increment its version (e.g. `wellman bump`).",
            ))
        elif base_present and base_ver is not None:
            if not SEMVER_RE.fullmatch(base_ver):
                findings.append(Finding(
                    code="SEMVER-025",
                    message=f"Base version in '{primary}' ({base_ver!r}) is not valid SemVer.",
                    severity=sev,
                    path=primary,
                ))
            elif compare_semver(head_ver, base_ver) <= 0:
                sample = ", ".join(material_files[:5]) + ("..." if len(material_files) > 5 else "")
                findings.append(Finding(
                    code="SEMVER-025",
                    message=(
                        f"Material changes ({sample}) require strict SemVer increment in '{primary}' "
                        f"above base '{base_ver}', got '{head_ver}'."
                    ),
                    severity=sev,
                    path=primary,
                    remediation=f"Run `wellman bump --patch` (or --minor/--major) in this ticket branch.",
                ))

    sync_findings = check_version_sync(
        root,
        policy,
        git_ref=None if staged else head_ref,
        staged=staged,
    )
    # If carrier sync runs on advisory policy, preserve SEMVER-026 ERROR parity per invariant unless missing VERSION on non-material repo.
    if material_files or head_ver is not None:
        findings.extend(sync_findings)

    if material_files and policy.get("require_changelog") and head_ver and SEMVER_RE.fullmatch(head_ver):
        cl_text, cl_err = _read_source_text(root, "CHANGELOG.md", git_ref=None if staged else head_ref, staged=staged)
        if cl_err is not None or cl_text is None or head_ver not in cl_text:
            findings.append(Finding(
                code="SEMVER-024",
                message=f"require_changelog is enabled and CHANGELOG.md does not mention '{head_ver}'.",
                severity=sev,
                path="CHANGELOG.md",
                remediation=f"Add a release section/entry for {head_ver} in CHANGELOG.md.",
            ))

    status = "ok"
    if not material_files:
        status = "skipped_non_material"
    elif not base_present and head_ver and not any(f.severity == "ERROR" for f in findings):
        status = "initial_version_adoption"

    has_error = any(f.severity == "ERROR" for f in findings)
    summary = {
        "ok": not has_error,
        "status": status,
        "policy": policy_path,
        "enforcement": enforcement,
        "primary_version_file": primary,
        "base_version": base_ver,
        "head_version": head_ver,
        "material_files": material_files,
        "non_material_files": non_material_files,
        "findings": [
            {
                "code": f.code,
                "severity": f.severity,
                "message": f.message,
                "path": f.path,
                "remediation": f.remediation,
            }
            for f in findings
        ],
    }
    return summary, findings


def _replace_carrier_text(text: str, spec: Dict[str, Any], new_version: str) -> Tuple[str, Optional[str]]:
    fmt = str(spec.get("format") or "plain")
    key = spec.get("key")
    path_label = str(spec.get("path") or "<carrier>")

    if fmt == "plain":
        return f"{new_version}\n", None

    if fmt == "json-version":
        field = str(key or "version")
        try:
            doc = _load_unique_json_text(text)
        except Exception as exc:
            return text, f"invalid JSON in {path_label}: {exc}"
        cur_val = doc.get(field)
        if not isinstance(cur_val, str):
            return text, f"{path_label} missing \"{field}\" JSON property"
        pat = re.compile(rf'("{re.escape(field)}"\s*:\s*"){re.escape(cur_val)}(")')
        new_text, n = pat.subn(lambda m: f"{m.group(1)}{new_version}{m.group(2)}", text, count=1)
        if n == 0:
            return text, f"{path_label} missing \"{field}\" JSON property"
        return new_text, None

    if fmt == "toml-project":
        lines = text.splitlines(keepends=True)
        in_target_sec = False
        replaced = False
        ver_re = re.compile(r'^([ \t]*version\s*=\s*["\'])([^"\']+)(["\'].*)$')
        out_lines: List[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                sec = stripped[1:-1].strip()
                in_target_sec = sec in ("project", "package")
            elif in_target_sec and not replaced:
                m = ver_re.match(line.rstrip("\r\n"))
                if m:
                    eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                    line = f"{m.group(1)}{new_version}{m.group(3)}{eol}"
                    replaced = True
            out_lines.append(line)
        if not replaced:
            return text, f"{path_label} missing static version under [project] or [package]"
        return "".join(out_lines), None

    if fmt == "python-dunder":
        attr = str(key or "__version__")
        pat = re.compile(rf'^({re.escape(attr)}\s*=\s*["\'])([^"\']+)(["\'])', re.MULTILINE)
        if not pat.search(text):
            return text, f"{path_label} missing {attr} assignment"
        return pat.sub(lambda m: f"{m.group(1)}{new_version}{m.group(3)}", text, count=1), None

    if fmt == "c-define":
        keys = [str(key)] if key else ["FIRMWARE_VERSION", "APP_VERSION", "VERSION"]
        for k in keys:
            pat = re.compile(rf'^([ \t]*#define\s+{re.escape(k)}\s+")([^"]+)(")', re.MULTILINE)
            if pat.search(text):
                return pat.sub(lambda m: f"{m.group(1)}{new_version}{m.group(3)}", text, count=1), None
        return text, f"{path_label} missing #define {'/'.join(keys)}"

    return text, f"unsupported format '{fmt}'"


def apply_bump(
    root: Path,
    *,
    part: Optional[str] = None,
    set_version: Optional[str] = None,
    dry_run: bool = False,
    allow_main: bool = False,
) -> Dict[str, Any]:
    """Atomically bump primary VERSION and synchronized carriers in a repository checkout."""
    root = root.resolve()
    rc_br, br_out, _ = _run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    branch = br_out.strip() if rc_br == 0 else None
    if not allow_main and branch in ("main", "master"):
        return {
            "ok": False,
            "error": f"Refusing to bump version on protected branch '{branch}' without --allow-main (use a ticket worktree).",
            "updated_files": [],
            "skipped_dynamic_files": [],
        }

    policy, policy_path, load_findings = load_bump_policy(root)
    if load_findings or policy is None:
        return {
            "ok": False,
            "error": "; ".join(f.message for f in load_findings),
            "policy": policy_path,
            "updated_files": [],
            "skipped_dynamic_files": [],
        }

    primary = str(policy.get("primary_version_file") or "VERSION")
    chosen_part = part or str(policy.get("default_bump") or "patch")
    cur_ver, cur_err, _ = read_carrier_version(
        root, {"path": primary, "format": "plain"}, primary_version_file=primary
    )
    if cur_err is not None or cur_ver is None:
        return {
            "ok": False,
            "error": f"Cannot read primary version file '{primary}': {cur_err}",
            "updated_files": [],
            "skipped_dynamic_files": [],
        }
    if not SEMVER_RE.fullmatch(cur_ver):
        return {
            "ok": False,
            "error": f"Primary version '{cur_ver}' in '{primary}' is not valid SemVer.",
            "updated_files": [],
            "skipped_dynamic_files": [],
        }

    if set_version is not None:
        if not SEMVER_RE.fullmatch(set_version.strip()):
            return {
                "ok": False,
                "error": f"Requested version '{set_version}' is not valid SemVer.",
                "updated_files": [],
                "skipped_dynamic_files": [],
            }
        next_ver = set_version.strip()
        if compare_semver(next_ver, cur_ver) <= 0:
            return {
                "ok": False,
                "error": f"Requested version '{next_ver}' must be strictly greater than '{cur_ver}'.",
                "updated_files": [],
                "skipped_dynamic_files": [],
            }
    else:
        next_ver = increment_semver(cur_ver, chosen_part)

    targets: List[Dict[str, Any]] = [{"path": primary, "format": "plain"}]
    for item in policy.get("synchronized_files") or []:
        if isinstance(item, dict) and str(item.get("path")) != primary:
            targets.append(item)

    pending_writes: List[Tuple[Path, str]] = []
    updated_files: List[str] = []
    skipped_dynamic: List[str] = []

    for spec in targets:
        rel_path = str(spec["path"])
        text, r_err = _read_text_bounded(root, rel_path)
        if r_err is not None or text is None:
            return {
                "ok": False,
                "error": f"Cannot read carrier '{rel_path}': {r_err}",
                "updated_files": [],
                "skipped_dynamic_files": skipped_dynamic,
            }
        _, _, is_dyn = extract_carrier_version_from_text(
            text, spec, primary_version_file=primary, primary_version=cur_ver
        )
        if is_dyn:
            skipped_dynamic.append(rel_path)
            continue
        new_text, rep_err = _replace_carrier_text(text, spec, next_ver)
        if rep_err is not None:
            return {
                "ok": False,
                "error": f"Cannot update carrier '{rel_path}': {rep_err}",
                "updated_files": [],
                "skipped_dynamic_files": skipped_dynamic,
            }
        pending_writes.append((root / rel_path, new_text))
        updated_files.append(rel_path)

    if not dry_run:
        for dest, content in pending_writes:
            dest.write_text(content, encoding="utf-8")
        post_findings = check_version_sync(root, policy)
        if post_findings:
            return {
                "ok": False,
                "old_version": cur_ver,
                "new_version": next_ver,
                "dry_run": dry_run,
                "updated_files": updated_files,
                "skipped_dynamic_files": skipped_dynamic,
                "error": "; ".join(f.message for f in post_findings),
            }

    return {
        "ok": True,
        "policy": policy_path,
        "old_version": cur_ver,
        "new_version": next_ver,
        "dry_run": dry_run,
        "updated_files": updated_files,
        "skipped_dynamic_files": skipped_dynamic,
    }


def _cmd_check_bump(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    summary, findings = check_bump_against_base(
        root,
        base=args.base,
        head=args.head,
        staged=args.staged,
    )
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        status = "PASS" if summary["ok"] else "FAIL"
        print(
            f"SEMVER BUMP CHECK: {status} ({summary['status']}) "
            f"[{summary.get('base_version')} -> {summary.get('head_version')}]"
        )
        for f in findings:
            print(f"  [{f.severity}] {f.code} ({f.path}): {f.message}")
    return 0 if summary["ok"] else 1


def _cmd_bump(args: argparse.Namespace) -> int:
    part: Optional[str] = None
    if getattr(args, "major", False):
        part = "major"
    elif getattr(args, "minor", False):
        part = "minor"
    elif getattr(args, "patch", False):
        part = "patch"

    result = apply_bump(
        Path(args.root),
        part=part,
        set_version=args.set,
        dry_run=args.dry_run,
        allow_main=args.allow_main,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["ok"]:
            prefix = "[dry-run] " if result["dry_run"] else ""
            print(f"{prefix}Bumped {result['old_version']} -> {result['new_version']}")
            for path in result["updated_files"]:
                print(f"  updated: {path}")
            for path in result["skipped_dynamic_files"]:
                print(f"  dynamic (via primary): {path}")
        else:
            print(f"Bump failed: {result.get('error')}", file=sys.stderr)
    return 0 if result["ok"] else 1


def _configure_bump_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", "-r", default=".", help="Target repository root path")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--patch", action="store_true", help="Increment patch version")
    group.add_argument("--minor", action="store_true", help="Increment minor version")
    group.add_argument("--major", action="store_true", help="Increment major version")
    group.add_argument("--set", help="Set explicit strict SemVer version (e.g. 1.2.3)")
    parser.add_argument("--dry-run", action="store_true", help="Preview version updates without writing files")
    parser.add_argument("--allow-main", action="store_true", help="Allow running directly on main/master branch")
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    parser.set_defaults(func=_cmd_bump)


def add_parser(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register `wellman semver ...` and top-level `wellman bump` CLI commands."""
    p_semver = subparsers.add_parser("semver", help="SemVer material-change bump checks and atomic version helper")
    semver_sub = p_semver.add_subparsers(dest="semver_command", required=True)

    p_check = semver_sub.add_parser("check-bump", help="Check SEMVER-025/026 bump and carrier sync rules")
    p_check.add_argument("--root", "-r", default=".", help="Target repository root path")
    p_check.add_argument("--base", help="Base ref/SHA for comparison (default: origin/main)")
    p_check.add_argument("--head", default="HEAD", help="Head ref/SHA or WORKTREE (default: HEAD)")
    p_check.add_argument("--staged", action="store_true", help="Inspect staged Git changes against HEAD")
    p_check.add_argument("--json", action="store_true", help="Output result as JSON")
    p_check.set_defaults(func=_cmd_check_bump)

    p_sub_bump = semver_sub.add_parser("bump", help="Atomically bump VERSION and declared synchronized carriers")
    _configure_bump_parser(p_sub_bump)

    p_bump = subparsers.add_parser("bump", help="Alias for `wellman semver bump`")
    _configure_bump_parser(p_bump)
