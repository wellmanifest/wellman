"""Conformance checks for wellmanifest/cache project `.cache` files."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import List

SCHEMA = "wellmanifest.cache/v1"
KINDS = {"file", "directory", "any"}
DISPOSITIONS = {"temporary", "generated", "evidence", "durable", "protected"}
CLEANUP = {"after-success", "manual", "never"}
ALLOWED_CLEANUP = {
    "temporary": {"after-success", "manual"},
    "generated": {"after-success", "manual"},
    "evidence": {"manual", "never"},
    "durable": {"never"},
    "protected": {"never"},
}
ENTRY_FIELDS = {"pattern", "kind", "disposition", "cleanup", "reason"}
TOP_FIELDS = {"schema", "project", "entries"}
PROTECTED_PREFIXES = (".git", ".subactor", ".worktrees")


def validate_cache_document(document: object, source: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    if not isinstance(document, dict):
        return [("GOV-CACHE-002", "document must be a JSON object")]
    extra = sorted(set(document) - TOP_FIELDS)
    if extra:
        issues.append(("GOV-CACHE-003", "unknown top-level fields: " + ", ".join(extra)))
    if document.get("schema") != SCHEMA:
        issues.append(("GOV-CACHE-004", f"schema must be {SCHEMA}"))
    if "project" in document:
        project = document["project"]
        if not isinstance(project, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", project):
            issues.append(("GOV-CACHE-005", "project must match [A-Za-z0-9_.:/-]{1,128}"))
    entries = document.get("entries")
    if not isinstance(entries, list):
        issues.append(("GOV-CACHE-006", "entries must be an array"))
        return issues
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        location = f"entries[{index}]"
        if not isinstance(entry, dict):
            issues.append(("GOV-CACHE-007", f"{location}: entry must be an object"))
            continue
        missing = sorted(ENTRY_FIELDS - set(entry))
        unknown = sorted(set(entry) - ENTRY_FIELDS)
        if missing:
            issues.append(("GOV-CACHE-008", f"{location}: missing fields: " + ", ".join(missing)))
        if unknown:
            issues.append(("GOV-CACHE-009", f"{location}: unknown fields: " + ", ".join(unknown)))
        if missing or unknown:
            continue
        pattern = entry["pattern"]
        if not isinstance(pattern, str) or not pattern.strip() or len(pattern) > 512:
            issues.append(("GOV-CACHE-010", f"{location}: invalid pattern"))
        else:
            if pattern.startswith("/") or "\\" in pattern or (len(pattern) > 1 and pattern[1] == ":"):
                issues.append(("GOV-CACHE-011", f"{location}: pattern must be relative POSIX"))
            parts = pattern.split("/")
            if any(part in {"", ".", ".."} or "\x00" in part for part in parts):
                issues.append(("GOV-CACHE-012", f"{location}: pattern contains a noncanonical path component"))
            if any("**" in part and part != "**" for part in parts):
                issues.append(("GOV-CACHE-012", f"{location}: ** must be an entire component"))
            if pattern == ".cache" or parts[0] == ".cache.json":
                issues.append(("GOV-CACHE-013", f"{location}: pattern cannot target a reserved cache declaration location"))
            if any(pattern == prefix or pattern.startswith(prefix + "/")
                   or pattern.split("/")[0] == prefix for prefix in PROTECTED_PREFIXES):
                issues.append(("GOV-CACHE-014", f"{location}: pattern targets protected repository state"))
            if pattern in seen:
                issues.append(("GOV-CACHE-015", f"{location}: duplicate pattern"))
            seen.add(pattern)
        kind, disposition, cleanup, reason = (
            entry["kind"], entry["disposition"], entry["cleanup"], entry["reason"],
        )
        if not isinstance(kind, str) or kind not in KINDS:
            issues.append(("GOV-CACHE-016", f"{location}: invalid kind"))
        if not isinstance(disposition, str) or disposition not in DISPOSITIONS:
            issues.append(("GOV-CACHE-017", f"{location}: invalid disposition"))
        if not isinstance(cleanup, str) or cleanup not in CLEANUP:
            issues.append(("GOV-CACHE-018", f"{location}: invalid cleanup policy"))
        if (isinstance(disposition, str) and disposition in DISPOSITIONS
                and isinstance(cleanup, str) and cleanup in CLEANUP
                and cleanup not in ALLOWED_CLEANUP[disposition]):
            issues.append(("GOV-CACHE-019", f"{location}: cleanup {cleanup} is not allowed for {disposition}"))
        if (not isinstance(reason, str) or not reason.strip() or len(reason) > 240
                or "\n" in reason or "\r" in reason):
            issues.append(("GOV-CACHE-020", f"{location}: reason must be a single bounded line"))
    return issues


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _read_regular_file(path: Path) -> bytes:
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode)
            or getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("cache declaration must be a regular file")
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode)
                or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)):
            raise OSError("cache declaration changed before reading")
        return stream.read()


def _location_kind(path: Path) -> str:
    if path.is_symlink():
        return "unsafe"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "missing"
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return "unsafe"
    if stat.S_ISREG(info.st_mode):
        return "file"
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    return "unsafe"


def _project_declaration(root: Path) -> tuple[Path | None, str | None]:
    primary, alternate = root / ".cache", root / ".cache.json"
    try:
        primary_kind, alternate_kind = _location_kind(primary), _location_kind(alternate)
    except OSError as error:
        return primary, str(error)
    if primary_kind == "file" and alternate_kind == "missing":
        return primary, None
    if primary_kind == "directory" and alternate_kind == "file":
        return alternate, None
    if primary_kind == "missing" and alternate_kind == "missing":
        return None, None
    if primary_kind == "directory" and alternate_kind == "missing":
        return primary, "Preserve the .cache directory; a regular .cache.json declaration is required."
    return primary, "Ambiguous or unsafe cache declaration locations."


def check_cache(root: Path, *, required: bool = False) -> List["Finding"]:
    from wellman.validator import Finding

    path, issue = _project_declaration(root)
    if path is None and issue is None and not required:
        return []
    if path is None or issue is not None:
        return [Finding(
            code="GOV-CACHE-001",
            message=issue or "Repository requires wellmanifest/cache but root declaration is missing.",
            path=path.name if path else ".cache",
            remediation="Use a regular .cache file, or .cache.json beside a real .cache directory. Preserve existing data.",
        )]
    try:
        raw = _read_regular_file(path).decode("utf-8")
        if raw.startswith("\ufeff"):
            raise ValueError("UTF-8 BOM is forbidden")
        if "\r" in raw:
            raise ValueError("only LF line endings are canonical")
        document = json.loads(raw, object_pairs_hook=_unique_fields)
        current, current_issue = _project_declaration(root)
        if current_issue is not None or current != path:
            raise ValueError("declaration locations changed during validation")
    except (OSError, ValueError, RecursionError) as error:
        return [Finding(
            code="GOV-CACHE-002",
            message=f"Project {path.name} is unreadable or invalid JSON: {error}",
            path=path.name,
            remediation="Rewrite the selected declaration as UTF-8 LF JSON matching wellmanifest.cache/v1.",
        )]
    findings = []
    for code, message in validate_cache_document(document, path.name):
        findings.append(Finding(
            code=code,
            message=f"Project {path.name} violates wellmanifest/cache: " + message,
            path=path.name,
            remediation="Correct the declaration entry according to wellmanifest/cache/spec/CACHE.md.",
        ))
    return findings
