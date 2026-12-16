"""Offline conformance of executable NL API registries and observed plans.

Run python -m wellman.nl_api_contract --standard-root PATH --registry FILE
[--cases FILE]. Never import code from the inspected project or call a driver.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

SCHEMAS = {
    "schemas/api-registry.schema.json": "0717f48e189ce9eed952f43815156ce2bc5dcaa6760b3999608c82b95797291d",
    "standard/api-contracts.schema.json": "c10536b3474f983eefeded69ac8565eeae1baedae25b522728e3569ce636d377",
}


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _load(path, digest=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4_194_304:
        raise ValueError("Expected bounded regular JSON file")
    raw = path.read_bytes()
    if digest and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("NL API schema revision mismatch")
    doc = json.loads(raw, object_pairs_hook=_unique)
    _canonical(doc)
    return doc


def check_registry(root, registry):
    for name, digest in SCHEMAS.items():
        schema = _load(root / name, digest)
        if "$defs" in schema and "registry" in schema["$defs"]:
            schema = {"$defs": schema["$defs"], "$ref": "#/$defs/registry"}
        Draft202012Validator(schema).validate(registry)
    services = {s["id"] for s in registry["services"]}
    if len(services) != len(registry["services"]):
        raise ValueError("Duplicate service ID")
    seen, signatures, operations = set(), {}, {}
    for ep in registry["endpoints"]:
        key = (ep["id"], ep["protocol"])
        if key in seen or ep["service"] not in services:
            raise ValueError("Duplicate surface or unresolved service")
        seen.add(key)
        alias = ep.get("mcp", {})
        if "name" in alias and "tool" in alias and alias["name"] != alias["tool"]:
            raise ValueError("Conflicting MCP tool identifiers")
        fields = ep.get("parameters", [])
        params = {p["name"]: [p["type"], p["required"], p.get("enum")] for p in fields}
        if len(params) != len(fields) or any(not name.strip() for name in params):
            raise ValueError("Ambiguous input parameters")
        sig = _canonical([ep["readOnly"], sorted(ep.get("roles", [])), params])
        if signatures.setdefault(ep["id"], sig) != sig:
            raise ValueError("Operation contract differs across surfaces")
        operations[ep["id"]] = ep
    return operations


def check_cases(doc, operations):
    """Compare every declared adapter to an independent expected observation."""
    surfaces, cases = doc["surfaces"], doc["cases"]
    if (not isinstance(surfaces, list) or len(set(surfaces)) < 2 or len(set(surfaces)) != len(surfaces)
            or not all(isinstance(s, str) and s.strip() for s in surfaces)
            or not isinstance(cases, list) or not cases):
        raise ValueError("Expected cases for at least two distinct surfaces")
    for case in cases:
        expected, observed = case["expected"], case["observed"]
        if not isinstance(observed, dict) or set(observed) != set(surfaces):
            raise ValueError("Missing or unexpected observation")
        if expected["execution_allowed"] is not False:
            raise ValueError("Planning cannot authorize execution")
        if expected["status"] == "proposed":
            if set(expected) != {"status", "operation", "arguments", "effect", "execution_allowed"}:
                raise ValueError("Incomplete plan")
            ep = operations[expected["operation"]]
            if expected["effect"] != ("read" if ep["readOnly"] else "write"):
                raise ValueError("Effect mismatch")
            fields = ep.get("parameters", [])
            Draft202012Validator({
                "type": "object", "additionalProperties": False,
                "properties": {p["name"]: {k: p[k] for k in ("type", "enum") if k in p} for p in fields},
                "required": [p["name"] for p in fields if p["required"]],
            }).validate(expected["arguments"])
        elif (expected["status"] not in {"clarify", "blocked", "unsupported"}
              or set(expected) != {"status", "execution_allowed"}):
            raise ValueError("Invalid non-executable decision")
        if any(_canonical(expected) != _canonical(item) for item in observed.values()):
            raise ValueError("Observed plan differs from expected decision")
    return len(cases)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--standard-root", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--cases", type=Path)
    args = parser.parse_args(argv)
    try:
        operations = check_registry(args.standard_root, _load(args.registry))
        count = check_cases(_load(args.cases), operations) if args.cases else 0
    except (OSError, ValueError, TypeError, KeyError, ValidationError, RecursionError) as exc:
        # Never echo supplied values or model output.
        reason = "invalid document"
        if isinstance(exc, ValidationError):
            reason = "schema violation"
        elif type(exc) is ValueError and str(exc).startswith(("Observed", "Missing", "Duplicate", "NL API", "Effect", "Conflicting")):
            reason = str(exc)
        print(json.dumps({"valid": False, "code": "GOV-NL-API-CONTRACT", "reason": reason}))
        return 1
    print(json.dumps({"valid": True, "operations": len(operations), "cases": count,
                      "parity": "observed" if count else "not_checked", "runtime_enforcement": "not_checked"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
