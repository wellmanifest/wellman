"""Offline conformance for Live. Checks describe evidence and never grant authority."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator, SchemaError

ROOT = Path(__file__).resolve().parents[1]
LOGS_SHA256 = "72e16ac823359879e01722e1e3e7017f50524c8cdf54e8eaec9d8802bc804e36"
VERSION = "0.1.0"
REASONS = {
    "confirmed": "reproduced",
    "corrected": "wrong_class",
    "false_positive": "expected_behavior",
    "inconclusive": "insufficient_evidence",
}
MAX_SIZE = 8 * 1024 * 1024
MUTABLE = frozenset({"opinions", "ticket", "review", "revision", "previous_sha256"})


class Invalid(ValueError):
    """Stable error code, independent of user-supplied content."""


def require(expression, code):
    if not expression:
        raise Invalid(code)


def canonical(value) -> bytes:
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def decode(raw: bytes):
    def pairs(fields):
        obj = {}
        for key, value in fields:
            require(key not in obj, "LIVE-DUPLICATE-KEY")
            obj[key] = value
        return obj

    def reject(_):
        raise Invalid("LIVE-NUMBER")

    require(len(raw) <= MAX_SIZE, "LIVE-SIZE")
    try:
        return json.loads(
            raw.decode("utf-8"), object_pairs_hook=pairs, parse_float=reject, parse_constant=reject
        )
    except Invalid:
        raise
    except (ValueError, RecursionError) as exc:
        raise Invalid("LIVE-JSON") from exc


def read(path: Path):
    require(not path.is_symlink() and path.is_file(), "LIVE-PATH")
    with path.open("rb") as stream:
        raw = stream.read(MAX_SIZE + 1)
    require(len(raw) <= MAX_SIZE, "LIVE-SIZE")
    return raw


def case_id(signature: str, episode: int) -> str:
    return digest(["wellmanifest.live/case/v1", signature, episode])


def _walk(value):
    """Reject alternate integer encodings and control characters, including final LF."""
    if type(value) is str:
        require(value.isascii() and value.isprintable(), "LIVE-TEXT")
    elif type(value) is dict:
        for key, item in value.items():
            _walk(key)
            _walk(item)
    elif type(value) is list:
        for item in value:
            _walk(item)
    else:
        require(value is None or type(value) is int, "LIVE-TYPE")


def _local_references(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"$ref", "$dynamicRef", "$recursiveRef"}:
                require(isinstance(child, str) and child.startswith("#/$defs/"), "LIVE-SCHEMA-REF")
            _local_references(child)
    elif isinstance(value, list):
        for child in value:
            _local_references(child)


def _book(root, code):
    require(re.fullmatch(r"LIVE-[A-Z]+-001", code), "LIVE-CODE")
    base = root / "errors" / "runbooks"
    require(not base.is_symlink() and not base.parent.is_symlink(), "LIVE-PATH")
    raw = read(base / (code + ".md"))
    text = raw.decode()
    tick = chr(96) * 3
    fences = re.findall(
        r"^" + tick + r"log-error-dsl\n([^\n]+)\n" + tick + r"$", text, re.MULTILINE
    )
    require(len(fences) == 1, "LIVE-RUNBOOK-DSL")
    row = decode(fences[0].encode())
    require(
        row["schema"] == "wellmanifest.logs/error/v1"
        and row["code"] == code
        and text.startswith(f"# {code}: {row['title']}\n"),
        "LIVE-RUNBOOK-CODE",
    )
    for section in (
        "Error DSL",
        "Situation",
        "Meaning",
        "Safe resolution",
        "Verification",
        "Do not",
        "Related events",
    ):
        marker = f"## {section}\n"
        require(
            text.count(marker) == 1 and text.split(marker)[1].split("\n## ")[0].strip(),
            "LIVE-RUNBOOK-SECTION",
        )
    prose = text.replace(fences[0], "")
    for field in ("causes", "remediation", "verification", "doNot", "relatedEventTypes"):
        require(
            isinstance(row[field], list) and all(row[field]) and row[field], "LIVE-RUNBOOK-STEPS"
        )
        require(all(item in prose for item in row[field]), "LIVE-RUNBOOK-STEPS")
    return hashlib.sha256(raw).hexdigest()


class Catalog:
    """Load the selected trusted pack. Only records come from the producer."""

    def __init__(self, root: Path = ROOT):
        self.root = root.resolve(strict=True)
        require(not (self.root / "models").is_symlink(), "LIVE-PATH")
        self.schema = decode(read(self.root / "models/live.schema.json"))
        # This constructor loads the installed pack, never a schema named by a record.
        require(
            self.schema["$id"] == "https://wellmanifest.dev/schemas/live/record/v1",
            "LIVE-SCHEMA-ID",
        )
        require(not (self.root / "errors").is_symlink(), "LIVE-PATH")
        _local_references(self.schema)
        Draft202012Validator.check_schema(self.schema)
        self.validator = Draft202012Validator(self.schema)
        self.rules = self.schema["x-live-taxonomy"]
        require(set(self.schema["$defs"]["signal"]["enum"]) == set(self.rules), "LIVE-VOCABULARY")
        codes = sorted({item["code"] for item in self.rules.values()})
        catalog = decode(read(self.root / "errors/catalog.v1.json"))
        require(
            catalog
            == {
                "schema": "wellmanifest.logs/adopter-error-catalog/v1",
                "contractSha256": LOGS_SHA256,
                "namespace": "LIVE",
                "errorsDirectory": "runbooks",
                "diagnosticCodes": codes,
            },
            "LIVE-CATALOG",
        )
        directory = self.root / "errors/runbooks"
        require(
            sorted(p.name for p in directory.iterdir()) == [c + ".md" for c in codes],
            "LIVE-RUNBOOK-SET",
        )
        index = read(self.root / "errors/README.md").decode()
        self.books = {}
        for code in codes:
            require(f"](runbooks/{code}.md)" in index, "LIVE-INDEX")
            self.books[code] = _book(self.root, code)
        for signal, spec in self.rules.items():
            require(re.fullmatch(r"[a-z][a-z_]{1,48}", signal), "LIVE-SIGNAL")
            require(
                set(spec)
                == {"code", "severity", "category", "summary", "action", "cause", "check"},
                "LIVE-TAXONOMY",
            )
            for key in ("cause", "check", "category"):
                require(re.fullmatch(r"[a-z][a-z_]{1,48}", spec[key]), "LIVE-TAXONOMY")
            for key in ("summary", "action"):
                require(re.fullmatch(r"[A-Za-z0-9 ,.'-]{8,240}", spec[key]), "LIVE-DESCRIPTION")
        self.fingerprint = digest([self.schema, self.books])

    def initial(
        self, *, origin, source, signal, observed_at_us, evidence_sha256, signature, episode=1
    ):
        require(signal in self.rules, "LIVE-SIGNAL")
        rule = self.rules[signal]
        cid = case_id(signature, episode)
        code = rule["code"]
        value = {
            "schema": "wellmanifest.live/record/v1",
            "catalog_version": VERSION,
            "authority": "none",
            "origin": origin,
            "source": source,
            "signal": signal,
            "case_id": cid,
            "episode": episode,
            "observed_at_us": observed_at_us,
            "signature": signature,
            "evidence_sha256": evidence_sha256,
            "revision": 1,
            "previous_sha256": None,
            "card": "live://case/" + cid,
            "code": code,
            "severity": rule["severity"],
            "category": rule["category"],
            "runbook": f"errors/runbooks/{code}.md",
            "runbook_sha256": self.books[code],
            "opinions": [],
            "ticket": None,
            "review": None,
        }
        self.validate(value)
        return value

    def validate(self, row, *, public=False):
        _walk(row)
        require(self.validator.is_valid(row), "LIVE-SCHEMA")
        require(not public or row["origin"] == "synthetic", "LIVE-PRIVATE")
        cid = case_id(row["signature"], row["episode"])
        require(row["case_id"] == cid and row["card"] == "live://case/" + cid, "LIVE-CARD")
        code = row["code"]
        spec = self.rules[row["signal"]]
        for field in ("category", "severity", "code"):
            require(row[field] == spec[field], "LIVE-CLASS")
        require(
            row["runbook"] == f"errors/runbooks/{code}.md"
            and row["runbook_sha256"] == self.books[code],
            "LIVE-RUNBOOK",
        )
        ticket = row["ticket"]
        if ticket:
            require(ticket["link"] == "planfile://ticket/" + ticket["id"], "LIVE-TICKET")
        models = [item["model"] for item in row["opinions"]]
        require(models == sorted(set(models)), "LIVE-OPINIONS")
        review = row["review"]
        if review:
            require(ticket and review["corrected_signal"] != row["signal"], "LIVE-CORRECTION")
            require(review["evidence_sha256"] != row["evidence_sha256"], "LIVE-EVIDENCE")
        return row

    def revise(self, previous, **changes):
        require(set(changes) <= {"review", "opinions", "ticket"}, "LIVE-IMMUTABLE")
        self.validate(previous)
        row = dict(previous, revision=previous["revision"] + 1, previous_sha256=digest(previous))
        row.update(changes)
        self.validate(row)
        self.transition(previous, row)
        return row

    @staticmethod
    def transition(old, new):
        require(
            new["revision"] == old["revision"] + 1 and new["previous_sha256"] == digest(old),
            "LIVE-CHAIN",
        )
        require(all(new[k] == old[k] for k in old.keys() - MUTABLE), "LIVE-IMMUTABLE")
        require(any(old[k] != new[k] for k in ("review", "ticket", "opinions")), "LIVE-NOOP")
        if old["ticket"]:
            require(new["ticket"] and old["ticket"]["id"] == new["ticket"]["id"], "LIVE-REBIND")
        old_opinions = {r["model"]: r for r in old["opinions"]}
        current = {r["model"]: r for r in new["opinions"]}
        for name, opinion in old_opinions.items():
            require(
                name in current and (opinion["status"] != "accepted" or current[name] == opinion),
                "LIVE-OPINION-REWRITE",
            )
        if old["review"] and old["review"] != new["review"]:
            require(
                new["review"]
                and old["review"]["evidence_sha256"] != new["review"]["evidence_sha256"],
                "LIVE-REVIEW-EVIDENCE",
            )

    def verify(self, rows, *, public=False):
        require(isinstance(rows, list) and 1 <= len(rows) <= 10000, "LIVE-EMPTY")
        previous, tickets, reviewed = {}, {}, Counter()
        for row in rows:
            self.validate(row, public=public)
            cid = row["case_id"]
            if cid in previous:
                self.transition(previous[cid], row)
            else:
                require(row["revision"] == 1 and row["previous_sha256"] is None, "LIVE-FIRST")
            if row["ticket"]:
                tid = row["ticket"]["id"]
                require(tickets.setdefault(tid, cid) == cid, "LIVE-TICKET-REUSE")
            previous[cid] = row
        for row in previous.values():
            if row["review"]:
                reviewed[row["review"]["verdict"]] += 1
        return {
            "schema": "wellmanifest.live/conformance/v1",
            "valid": True,
            "authority": "none",
            "records": len(rows),
            "cases": len(previous),
            "tickets": len(tickets),
            "verdicts": dict(reviewed),
            "catalog_sha256": self.fingerprint,
            "data_sha256": digest(rows),
        }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=VERSION)
    cli.add_argument("--records", type=Path, default=ROOT / "models/cases.json")
    cli.add_argument(
        "--private", action="store_true", help="Allow local records in a private store"
    )
    cli.add_argument(
        "--facts", action="store_true", help="Emit Boolean inputs for the public catalog policy"
    )
    args = cli.parse_args(argv)
    try:
        result = Catalog().verify(decode(read(args.records)), public=not args.private)
        if args.facts:
            result = {
                "RECORDS_VALID": result["valid"],
                "ALL_CASES_LINKED": result["tickets"] == result["cases"],
                "VERDICTS_COVERED": set(result["verdicts"]) == set(REASONS),
                "PUBLIC_EXAMPLES": not args.private,
            }
        print(canonical(result).decode())
        return 0
    except Invalid as exc:
        code = str(exc)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, SchemaError):
        code = "LIVE-INPUT"
    print(json.dumps({"valid": False, "code": code, "authority": "none"}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
