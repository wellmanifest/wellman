"""Exact-head check attestations and release evidence verification (STD-04).

`wellman check --json` reports findings for whatever the checkout holds,
including untracked edits and ignored build output (a stale `dist/` wheel
yields PYTHON-DIST errors that no commit contains). This module binds a
check result to one exact subject:

* ``attest`` runs the conformance checks only in a pristine checkout: a clean
  working tree and no ignored local build output (``dist/``, ``build/``,
  ``*.egg-info``). It records the repository, ``headSha``, ``treeSha``, the
  wellman version, the check scope, the findings and their digest, and an
  ``evidenceDigest`` over the whole document (tamper evidence, not a
  signature).
* ``verify`` is the release gate. Missing, unreadable, tampered, stale
  (different head or tree), failing or out-of-scope evidence blocks the
  release.

This is machine-readable evidence for the
``wellmanifest/validation-attestation`` standard, not an approval: it is not
signed, single-use or independent of the producer (standard sections 3 and 5
belong to the Validator).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "wellman.check-attestation/v1"
LOCAL_BUILD_OUTPUTS = ("dist", "build")
BLOCKED_EXIT = 2
_GITHUB_REMOTE = re.compile(r"(?:github\.com[:/])([^/\s]+/[^/\s]+?)(?:\.git)?/?$")


class AttestationBlocked(RuntimeError):
    """The checkout cannot produce or satisfy exact-head evidence."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise AttestationBlocked("WELLMAN-ATTEST-001", f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def canonical_digest(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _repository(root: Path) -> str | None:
    result = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True,
                            check=False)
    match = _GITHUB_REMOTE.search(result.stdout.strip()) if result.returncode == 0 else None
    return match.group(1) if match else None


def local_build_outputs(root: Path) -> list[str]:
    """Ignored build output that would make findings depend on more than the head."""
    present = [name for name in LOCAL_BUILD_OUTPUTS if (root / name).exists()]
    present += sorted(path.name for path in root.glob("*.egg-info"))
    present += sorted(f"src/{path.name}" for path in (root / "src").glob("*.egg-info")) if (root / "src").is_dir() else []
    return present


def exact_subject(root: str | Path) -> dict[str, Any]:
    """Resolve the exact subject, or raise when the checkout is not pristine."""
    checkout = Path(root).resolve()
    head = _git(checkout, "rev-parse", "HEAD").strip()
    tree = _git(checkout, "rev-parse", "HEAD^{tree}").strip()
    dirty = [line[3:] for line in _git(checkout, "status", "--porcelain=v1", "--untracked-files=all").splitlines()
             if line.strip()]
    if dirty:
        raise AttestationBlocked("WELLMAN-ATTEST-002",
                                 f"working tree differs from {head[:12]}: {', '.join(sorted(dirty)[:20])}")
    outputs = local_build_outputs(checkout)
    if outputs:
        raise AttestationBlocked("WELLMAN-ATTEST-003",
                                 f"ignored local build output is not part of {head[:12]}: {', '.join(outputs)}; "
                                 "attest from a fresh checkout or remove it")
    return {"repository": _repository(checkout), "headSha": head, "treeSha": tree}


def _sorted_findings(findings: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((dict(item) for item in findings),
                  key=lambda item: (item.get("code", ""), item.get("path", ""), item.get("message", "")))


def build_attestation(subject: dict[str, Any], findings: Iterable[dict[str, Any]], *, scope: str,
                      tool_version: str, created_at: str | None = None) -> dict[str, Any]:
    """Assemble a ``wellman.check-attestation/v1`` document."""
    ordered = _sorted_findings(findings)
    errors = sum(1 for item in ordered if item.get("severity") == "ERROR")
    warnings = sum(1 for item in ordered if item.get("severity") == "WARNING")
    document = {
        "schema": SCHEMA,
        "approval": False,
        "tool": {"name": "wellman", "version": tool_version},
        "subject": dict(subject),
        "scope": scope,
        "result": {
            "valid": errors == 0,
            "errorCount": errors,
            "warningCount": warnings,
            "findingsDigest": canonical_digest(ordered),
        },
        "findings": ordered,
        "createdAt": created_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    document["evidenceDigest"] = canonical_digest(document)
    return document


def attest(root: str | Path, *, standard: str | None = None) -> dict[str, Any]:
    """Run the conformance checks on a pristine checkout and attest the result."""
    from wellman import __version__
    from wellman.runner import ConformanceRunner

    checkout = Path(root).resolve()
    subject = exact_subject(checkout)
    runner = ConformanceRunner(checkout)
    findings = runner.run_standard(standard) if standard else runner.run_all()
    after = exact_subject(checkout)
    if after != subject:
        raise AttestationBlocked("WELLMAN-ATTEST-004", "the checkout changed while the checks ran")
    return build_attestation(subject, [finding.to_dict() for finding in findings],
                             scope=standard or "implemented-checks", tool_version=__version__)


def _schema() -> dict[str, Any]:
    return json.loads((Path(__file__).parent / "schemas" / "check-attestation.schema.json").read_text(encoding="utf-8"))


def verify(document: Any, *, head: str, tree: str | None = None, scope: str | None = None,
           tool_version: str | None = None) -> list[dict[str, str]]:
    """Release-gate reasons; an empty list means the evidence admits the release."""
    from jsonschema import Draft202012Validator

    reasons: list[dict[str, str]] = []

    def block(code: str, message: str) -> None:
        reasons.append({"code": code, "message": message})

    if document is None:
        block("WELLMAN-EVIDENCE-001", "no check attestation was supplied")
        return reasons
    errors = sorted(Draft202012Validator(_schema()).iter_errors(document), key=lambda error: list(error.path))
    if errors:
        block("WELLMAN-EVIDENCE-002", f"attestation does not match {SCHEMA}: {errors[0].message}")
        return reasons
    body = {key: value for key, value in document.items() if key != "evidenceDigest"}
    if canonical_digest(body) != document["evidenceDigest"]:
        block("WELLMAN-EVIDENCE-003", "evidenceDigest does not match the document (modified after attestation)")
    if canonical_digest(_sorted_findings(document["findings"])) != document["result"]["findingsDigest"]:
        block("WELLMAN-EVIDENCE-003", "findingsDigest does not match the findings")
    counted = sum(1 for item in document["findings"] if item.get("severity") == "ERROR")
    if counted != document["result"]["errorCount"] or document["result"]["valid"] != (counted == 0):
        block("WELLMAN-EVIDENCE-003", "result counts do not match the findings")
    subject = document["subject"]
    if subject["headSha"] != head:
        block("WELLMAN-EVIDENCE-004", f"attestation is for {subject['headSha'][:12]}, release head is {head[:12]}")
    if tree is not None and subject["treeSha"] != tree:
        block("WELLMAN-EVIDENCE-004", f"attestation tree {subject['treeSha'][:12]} differs from {tree[:12]}")
    if scope is not None and document["scope"] != scope:
        block("WELLMAN-EVIDENCE-006", f"attestation scope {document['scope']!r} is not the required {scope!r}")
    if tool_version is not None and document["tool"]["version"] != tool_version:
        block("WELLMAN-EVIDENCE-006",
              f"attestation was produced by wellman {document['tool']['version']}, required {tool_version}")
    if not document["result"]["valid"]:
        block("WELLMAN-EVIDENCE-005", f"attested checks failed with {document['result']['errorCount']} error(s)")
    return reasons


def _load(path: str | None) -> Any:
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        return {"unreadable": str(error)}


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wellman.check_attestation", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("attest", help="Attest wellman check for the exact HEAD of a pristine checkout")
    make.add_argument("--root", default=".")
    make.add_argument("--standard")
    make.add_argument("--output", required=True)
    gate = commands.add_parser("verify", help="Release gate: admit only matching, passing evidence")
    gate.add_argument("--attestation", required=True)
    gate.add_argument("--root", default=".", help="Checkout whose HEAD is being released")
    gate.add_argument("--head", help="Release head; defaults to HEAD of --root")
    gate.add_argument("--scope", default="implemented-checks")
    gate.add_argument("--tool-version", help="Require evidence from this wellman version")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "attest":
        try:
            document = attest(args.root, standard=args.standard)
        except AttestationBlocked as error:
            print(f"{error.code} BLOCKED: {error}", file=sys.stderr)
            return BLOCKED_EXIT
        Path(args.output).write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"output": args.output, **document["result"], "headSha": document["subject"]["headSha"]}))
        return 0 if document["result"]["valid"] else 1

    root = Path(args.root).resolve()
    try:
        head = args.head or _git(root, "rev-parse", "HEAD").strip()
        tree = _git(root, "rev-parse", f"{head}^{{tree}}").strip()
    except AttestationBlocked as error:
        print(f"{error.code} BLOCKED: {error}", file=sys.stderr)
        return BLOCKED_EXIT
    reasons = verify(_load(args.attestation), head=head, tree=tree, scope=args.scope, tool_version=args.tool_version)
    for reason in reasons:
        print(f"{reason['code']} BLOCKED: {reason['message']}", file=sys.stderr)
    print(json.dumps({"admitted": not reasons, "headSha": head, "reasons": reasons}))
    return 0 if not reasons else 1


if __name__ == "__main__":
    sys.exit(main())
