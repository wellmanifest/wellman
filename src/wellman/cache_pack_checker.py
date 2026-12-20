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
            if pattern == ".cache":
                issues.append(("GOV-CACHE-013", f"{location}: pattern cannot target .cache itself"))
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


def check_cache(root: Path, *, required: bool = False) -> List["Finding"]:
    from wellman.validator import Finding

    path = root / ".cache"
    if not path.exists() and not path.is_symlink():
        if not required:
            return []
        return [Finding(
            code="GOV-CACHE-001",
            message="Repository requires wellmanifest/cache but root .cache is missing.",
            path=".cache",
            remediation="Create .cache with `fixmem cache init .` or according to wellmanifest/cache/v1.",
        )]
    if path.is_symlink() or not path.is_file():
        return [Finding(
            code="GOV-CACHE-001",
            message="Project .cache must be a regular file, not a symlink or directory.",
            path=".cache",
            remediation="Replace .cache with a regular wellmanifest.cache/v1 JSON file.",
        )]
    try:
        raw = _read_regular_file(path).decode("utf-8")
        if raw.startswith("\ufeff"):
            raise ValueError("UTF-8 BOM is forbidden")
        if "\r" in raw:
            raise ValueError("only LF line endings are canonical")
        document = json.loads(raw, object_pairs_hook=_unique_fields)
    except (OSError, ValueError, RecursionError) as error:
        return [Finding(
            code="GOV-CACHE-002",
            message=f"Project .cache is unreadable or invalid JSON: {error}",
            path=".cache",
            remediation="Rewrite .cache as UTF-8 LF JSON matching wellmanifest.cache/v1.",
        )]
    findings = []
    for code, message in validate_cache_document(document, ".cache"):
        findings.append(Finding(
            code=code,
            message="Project .cache violates wellmanifest/cache: " + message,
            path=".cache",
            remediation="Correct the .cache entry according to wellmanifest/cache/spec/CACHE.md.",
        ))
    return findings
