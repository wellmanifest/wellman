"""Static validation of the closed POA process variant, before graph checks."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Optional

from .selection_contracts import ContractError, _check
from .validator import load_bundled_schema


# The canonical POA schema is bundled verbatim. Its source digest is checked in
# tests so an update can review the two conditional effect rules with the schema.
_QUERY_WRITES = {"local_write", "external_write", "destructive"}
_APPROVAL_EFFECTS = {"external_write", "credential_use", "quota_consumption", "remote_session", "destructive"}
_CREDENTIAL = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{20,}|"
    r"\bgithub_pat_[A-Za-z0-9_]{20,}|\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|"
    r"(?:password|passwd|token|secret|api[-_]?key)\s*[:=]\s*[^\s,;]{4,}", re.I,
)


@lru_cache(maxsize=1)
def _schema() -> dict:
    schema = load_bundled_schema("poa-process.schema.v1.json")
    if not schema or "process" not in schema.get("$defs", {}):
        raise ContractError("POA process schema unavailable")
    return schema


def _validate_text(value: Any, field: str = "") -> None:
    if isinstance(value, list):
        for item in value:
            _validate_text(item, field)
    elif isinstance(value, dict):
        for key, item in value.items():
            _validate_text(item, key)
    elif isinstance(value, str):
        value.encode("utf-8")
        if _CREDENTIAL.search(value) or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ContractError("Invalid POA text")
        if field == "title" or ":" not in value:
            return
        if "://" in value:
            authority, _, rest = value.partition("://")[2].partition("/")
            if authority in {"", ".", ".."}:
                raise ContractError("Invalid POA reference authority")
        else:
            rest = value.partition(":")[2]
        if any(part in {"", ".", ".."} for part in re.split("[/:]", rest)):
            raise ContractError("Invalid POA reference segment")


def canonical_process_error(document: dict) -> Optional[str]:
    """Return a bounded diagnostic without echoing input values or invoking a step."""
    try:
        schema = _schema()
        _check(document, schema["$defs"]["process"], schema)
        _validate_text(document)
    except (ContractError, UnicodeError, RecursionError):
        return "The document does not conform to the closed poa.process/v1 contract."
    # The shared schema checker handles structure and bounds. These are the
    # conditional assertions in processStep.allOf.
    for step in document["steps"]:
        effects = set(step["effects"])
        if step["kind"] == "query" and (step["idempotency"] != "read_only" or effects & _QUERY_WRITES):
            return "A POA query must be read-only and cannot declare a write effect."
        if effects & _APPROVAL_EFFECTS and not step["requires_approval"]:
            return "This POA step declares an effect requiring explicit approval."
    return None
