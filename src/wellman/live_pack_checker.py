"""S1 conformance for the public wellmanifest/live catalog.

The bundled operations/check.py and the schema pin are from the same
wellmanifest/live revision, 3891129b96121287ea761dc59111496a0461ab20.
Only the standard's public data paths are inputs. Do not execute repository
scripts, contact Planfile, load a model or read a runtime incident store.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List

from wellman.validator import Finding

SCHEMA_SHA256 = "f9587a8804cfc3b0ab65a1b5cb7d660b84fbcf41cf09cba27ce1cd0463675ad0"
SCHEMA = "models/live.schema.json"
RECORDS = "models/cases.json"


def _error(code: str, path: str, message: str) -> Finding:
    return Finding(
        code="GOV-" + code,
        path=path,
        message=message,
        severity="ERROR",
        remediation="Check the published schema, runbooks and synthetic records against wellmanifest/live.",
    )


def check_live_pack(root: Path, *, require_present: bool = True) -> List[Finding]:
    """Select registered packs and published catalogs, never ordinary consumers."""
    # The canonical diagnostic runbook also identifies a catalog when a
    # regression deletes its schema. Never traverse a symlink for discovery.
    books = root / "errors/runbooks"
    if not require_present and not books.parent.is_symlink() and not books.is_symlink():
        marker = books / "LIVE-CONTRACT-001.md"
        require_present = marker.is_symlink() or marker.is_file()
    schema = root / SCHEMA
    if schema.parent.is_symlink():
        if not require_present:
            return []
        return [_error("LIVE-PATH", SCHEMA, "The model directory must be local.")]
    if not schema.is_symlink() and not schema.exists():
        if not require_present:
            return []
        return [_error("LIVE-MISSING", SCHEMA, "The required Live catalog schema is missing.")]
    try:
        from wellman._bundled import live_check as live
    except ImportError:
        return [_error("LIVE-CHECKER", SCHEMA, "The packaged Live checker is unavailable.")]

    path = SCHEMA
    try:
        # Validate the pin before the JSON Schema validator sees any input.
        if hashlib.sha256(live.read(schema)).hexdigest() != SCHEMA_SHA256:
            return [_error("LIVE-SCHEMA-PIN", path, "The schema differs from the supported Live revision.")]
        path = "errors/catalog.v1.json"
        # Catalog enumerates the runbooks before opening them. Check parents
        # first so an external directory is never used for enumeration.
        if (root / "errors").is_symlink() or (root / "errors/runbooks").is_symlink():
            return [_error("LIVE-PATH", path, "The catalog and runbooks must be local.")]
        catalog = live.Catalog(root)
        path = RECORDS
        report = catalog.verify(live.decode(live.read(root / RECORDS)), public=True)
    except live.Invalid as error:
        # Invalid carries a fixed diagnostic code from the bundled checker.
        return [_error(str(error), path, "The public Live catalog failed conformance.")]
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, live.SchemaError):
        return [_error("LIVE-INVALID", path, "Cannot validate the bounded local Live data.")]

    # The published policy additionally requires histories for all verdicts
    # and a unique ticket link for each case. The runtime can have pending cases.
    findings = []
    if report["tickets"] != report["cases"]:
        findings.append(_error("LIVE-LINKS-001", path, "Each public case needs a distinct Planfile ticket."))
    if set(report["verdicts"]) != set(live.REASONS):
        findings.append(_error("LIVE-REVIEW-001", path, "Public examples must cover all four review outcomes."))
    return findings
