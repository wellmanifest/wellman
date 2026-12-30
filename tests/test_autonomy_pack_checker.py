"""Regression and conformance tests for wellmanifest/autonomy integration (issue #123)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from wellman import autonomy_pack_checker as pack
from wellman.applicability import CAPABILITIES, RULES
from wellman.autonomy_pack_checker import (
    AUTONOMY_STANDARD_REVISION,
    SOURCE_ENVIRONMENT,
    check_autonomy_pack,
)
from wellman.cli import main as cli_main
from wellman.registry import get_standard
from wellman.runner import ConformanceRunner

_STUB_CHECKER = '''import hashlib, json, pathlib, sys
SUPPORTED_OPS = {"code_implementation", "ticket_execution", "autonomous_coding"}
cmd = sys.argv[1]
if cmd == "self-test":
    print("PASS autonomy self-test")
    raise SystemExit(0)
if cmd == "validate":
    raise SystemExit(0)
if cmd == "intake":
    from datetime import datetime
    paths, i, at = [], 2, None
    while i < len(sys.argv):
        if sys.argv[i] == "--format":
            i += 2
            continue
        if sys.argv[i] == "--at":
            at = sys.argv[i + 1]
            i += 2
            continue
        if not sys.argv[i].startswith("--"):
            paths.append(sys.argv[i])
        i += 1
    eval_at = None
    if at is not None:
        try:
            eval_at = datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            eval_at = None
        if eval_at is None or eval_at.tzinfo is None:
            print("autonomy-check: error: evaluation time must be an RFC 3339 date-time with offset", file=sys.stderr)
            raise SystemExit(2)
    failed = False
    for raw in paths:
        recorded = pathlib.Path(raw + ".recorded")
        if recorded.is_file():
            answer = json.loads(recorded.read_text(encoding="utf-8"))
            print(json.dumps(answer))
            failed = failed or not answer["admitted"]
            continue
        doc = json.loads(pathlib.Path(raw).read_text(encoding="utf-8"))
        reasons, missing = [], []
        route = doc.get("route") or {}
        op = route.get("operation")
        if op not in SUPPORTED_OPS:
            reasons.append("UNSUPPORTED_OPERATION")
        if not doc.get("goal"):
            reasons.append("MISSING_GOAL")
            missing.append("goal")
        scope = doc.get("scope")
        if not scope:
            reasons.append("MISSING_SCOPE")
            missing.append("scope")
        else:
            for item in scope:
                if ".." in str(item).replace("\\\\", "/").split("/"):
                    reasons.append("ESCAPING_SCOPE")
        consent = doc.get("consent") or {}
        expires_raw = consent.get("expiresAt")
        if eval_at is not None and isinstance(expires_raw, str):
            expires_at = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
            if expires_at <= eval_at:
                reasons.append("EXPIRED_CONSENT")
        admitted = not reasons
        if any(r in ("UNSUPPORTED_OPERATION", "ESCAPING_SCOPE", "EXPIRED_CONSENT") for r in reasons):
            decision = "rejected"
        elif missing:
            decision = "needs_input"
        else:
            decision = "admitted"
        fp = hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        print(json.dumps({
            "admitted": admitted,
            "ticketId": doc.get("ticketId"),
            "revision": doc.get("revision", 1),
            "decision": decision,
            "reasons": sorted(set(reasons)),
            "missingFields": missing,
            "fieldOwners": {},
            "route": route,
            "fingerprint": fp,
            "draftPlanAllowed": decision != "rejected",
        }, sort_keys=True))
        if not admitted:
            failed = True
    raise SystemExit(1 if failed else 0)
raise SystemExit(2)
'''


def _find_real_autonomy_checkout() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        for rel in (Path("wellmanifest") / "autonomy", Path("autonomy")):
            candidate = parent / rel
            if not candidate.is_dir():
                continue
            probe = subprocess.run(
                ["git", "-C", str(candidate), "cat-file", "-e", f"{AUTONOMY_STANDARD_REVISION}^{{commit}}"],
                capture_output=True,
                check=False,
            )
            if probe.returncode == 0:
                return candidate
    return None


@pytest.fixture
def autonomy_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    real = _find_real_autonomy_checkout()
    if real is not None:
        monkeypatch.setenv(SOURCE_ENVIRONMENT, str(real))
        return AUTONOMY_STANDARD_REVISION

    source = tmp_path / "_pinned_autonomy"
    (source / "src").mkdir(parents=True)
    (source / "schemas").mkdir(parents=True)
    (source / "profiles").mkdir(parents=True)
    checker = source / "src" / "autonomy_check.py"
    checker.write_text(_STUB_CHECKER, encoding="utf-8")
    (source / "schemas" / "autonomous-ticket-intake.schema.json").write_text("{}", encoding="utf-8")
    (source / "profiles" / "default.json").write_text("{}", encoding="utf-8")
    identity = [
        "-c", "user.name=Test",
        "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false",
    ]
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    subprocess.run(["git", "-C", str(source), "add", "."], check=True)
    subprocess.run(["git", "-C", str(source), *identity, "commit", "-qm", "pinned autonomy"], check=True)
    pinned = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    checker.write_text("raise SystemExit(9)", encoding="utf-8")
    monkeypatch.setattr(pack, "AUTONOMY_STANDARD_REVISION", pinned)
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(source))
    return pinned


def _valid_ticket(ticket_id: str = "ticket-123", revision: int = 1) -> dict:
    return {
        "schema": "wellmanifest.autonomy/autonomous-ticket-intake/v1",
        "ticketId": ticket_id,
        "revision": revision,
        "repository": "wellmanifest/wellman",
        "route": {
            "executor": "wellman-coding-agent",
            "operation": "code_implementation",
        },
        "goal": "Validate autonomous coding ticket admission through wellman",
        "scope": ["src/wellman/autonomy_pack_checker.py", "tests/test_autonomy_pack_checker.py"],
        "successCriteria": ["pytest tests/test_autonomy_pack_checker.py passes"],
        "consent": {"status": "valid", "grantId": "grant-1"},
    }


def _incomplete_ticket(ticket_id: str = "ticket-123") -> dict:
    return {
        "schema": "wellmanifest.autonomy/autonomous-ticket-intake/v1",
        "ticketId": ticket_id,
        "revision": 1,
        "repository": "wellmanifest/wellman",
        "route": {
            "executor": "wellman-coding-agent",
            "operation": "code_implementation",
        },
    }


def _write_json(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def _init_repo(root: Path, *, adopt: bool = False) -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if adopt:
        _write_json(
            root / ".governance" / "standard-requirements.json",
            {"required": ["wellmanifest/autonomy"]},
        )


def test_autonomy_standard_is_registered_and_aliased() -> None:
    pack_entry = get_standard("wellmanifest/autonomy")
    assert pack_entry is not None
    assert pack_entry.id == "wellmanifest/autonomy"
    assert get_standard("autonomy") == pack_entry
    assert CAPABILITIES["autonomy"] == "contract:autonomy-ticket-admission"
    assert "wellmanifest/autonomy" in RULES


def test_non_adopted_repo_emits_no_autonomy_findings(
    tmp_path: Path, autonomy_source: str
) -> None:
    assert autonomy_source
    _init_repo(tmp_path, adopt=False)
    findings = ConformanceRunner(tmp_path).run_all()
    assert not [f for f in findings if f.code.startswith("GOV-AUTONOMY-")]


def test_adopted_repo_passes_valid_ticket(tmp_path: Path, autonomy_source: str) -> None:
    assert autonomy_source
    _init_repo(tmp_path, adopt=True)
    ticket_file = _write_json(tmp_path / "project" / "ticket-123" / "intake.json", _valid_ticket())
    subprocess.run(["git", "-C", str(tmp_path), "add", str(ticket_file)], check=True)

    findings = check_autonomy_pack(tmp_path, required=True)
    assert findings == []


def test_adopted_repo_flags_incomplete_and_rejected_tickets(
    tmp_path: Path, autonomy_source: str
) -> None:
    assert autonomy_source
    _init_repo(tmp_path, adopt=True)

    inc = _write_json(tmp_path / "project" / "ticket-200" / "intake.json", _incomplete_ticket("ticket-200"))
    bad_op = _valid_ticket("ticket-201")
    bad_op["route"]["operation"] = "drop_production_db"
    rej_op = _write_json(tmp_path / "project" / "ticket-201" / "intake.json", bad_op)
    bad_scope = _valid_ticket("ticket-202")
    bad_scope["scope"] = ["src/a.py", "../outside.py"]
    rej_scope = _write_json(tmp_path / "project" / "ticket-202" / "intake.json", bad_scope)
    subprocess.run(["git", "-C", str(tmp_path), "add", str(inc), str(rej_op), str(rej_scope)], check=True)

    findings = check_autonomy_pack(tmp_path, required=True)
    intake_findings = [f for f in findings if f.code == "GOV-AUTONOMY-INTAKE"]
    assert len(intake_findings) == 3
    by_path = {f.path: f.message for f in intake_findings}
    assert "MISSING_GOAL" in by_path["project/ticket-200/intake.json"]
    assert "MISSING_SCOPE" in by_path["project/ticket-200/intake.json"]
    assert "UNSUPPORTED_OPERATION" in by_path["project/ticket-201/intake.json"]
    assert "ESCAPING_SCOPE" in by_path["project/ticket-202/intake.json"]


def test_missing_pinned_standard_reports_not_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty_src = tmp_path / "empty-autonomy"
    empty_src.mkdir()
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(empty_src))
    repo = tmp_path / "repo"
    _init_repo(repo, adopt=True)

    findings = check_autonomy_pack(repo, required=True)
    assert len(findings) == 1
    assert findings[0].code == "GOV-AUTONOMY-NOT-RUN"
    assert findings[0].severity == "WARNING"


def test_cli_intake_valid_incomplete_replay_and_correction(
    tmp_path: Path, autonomy_source: str, capsys: pytest.CaptureFixture[str]
) -> None:
    valid_path = _write_json(tmp_path / "valid.json", _valid_ticket("ticket-500", revision=1))
    inc_path = _write_json(tmp_path / "incomplete.json", _incomplete_ticket("ticket-501"))
    fixed_path = _write_json(tmp_path / "corrected.json", _valid_ticket("ticket-501", revision=2))
    bad_op_data = _valid_ticket("ticket-502")
    bad_op_data["route"]["operation"] = "unknown_op"
    bad_op_path = _write_json(tmp_path / "bad_op.json", bad_op_data)

    assert cli_main(["intake", str(valid_path), "--root", str(tmp_path), "--json"]) == 0
    payload_ok = json.loads(capsys.readouterr().out)
    assert payload_ok["admitted"] is True
    assert payload_ok["grantsAuthority"] is False
    assert payload_ok["standardRevision"] == autonomy_source

    assert cli_main(["intake", str(inc_path), "--root", str(tmp_path), "--json"]) == 1
    first = json.loads(capsys.readouterr().out)["decisions"][0]
    assert first["decision"] == "needs_input"
    assert "MISSING_GOAL" in first["reasons"]

    assert cli_main(["intake", str(inc_path), "--root", str(tmp_path), "--json"]) == 1
    second = json.loads(capsys.readouterr().out)["decisions"][0]
    assert second["fingerprint"] == first["fingerprint"]
    assert second["reasons"] == first["reasons"]

    assert cli_main(["intake", str(fixed_path), "--root", str(tmp_path), "--json"]) == 0
    fixed = json.loads(capsys.readouterr().out)["decisions"][0]
    assert fixed["admitted"] is True
    assert fixed["ticketId"] == "ticket-501"
    assert fixed["revision"] == 2

    assert cli_main(["intake", str(bad_op_path), "--root", str(tmp_path), "--json"]) == 1
    rej = json.loads(capsys.readouterr().out)["decisions"][0]
    assert rej["decision"] == "rejected"
    assert "UNSUPPORTED_OPERATION" in rej["reasons"]


@pytest.mark.parametrize("changes, decision, reasons, draft_plan", [
    ({}, "admitted", [], True),
    ({"consent": None}, "needs_input", ["MISSING_CONSENT"], True),
    ({"consent": {"status": "valid"}}, "needs_input", ["MISSING_CONSENT"], True),
    ({"consent": None, "scope": None}, "needs_input", ["MISSING_CONSENT", "MISSING_SCOPE"], True),
    ({"successCriteria": ["The TBD label is removed"]}, "admitted", [], True),
    ({"scope": None}, "needs_input", ["MISSING_SCOPE"], True),
    ({"successCriteria": ["TBD"]}, "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"successCriteria": ["Declares no bounded acceptance; owner input is required"]},
     "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"successCriteria": ["Issue 'Fix the gate' declares no bounded acceptance; owner input is "
                          "required before this envelope becomes plannable work."]},
     "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"successCriteria": ["owner input is required"]},
     "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"successCriteria": ["Owner input is required."]},
     "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"successCriteria": ["owner decision is required"]},
     "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"successCriteria": ["Owner input is required only when budget exceeds 100 EUR, verified by unit tests"]},
     "admitted", [], True),
    ({"consent": {"status": "valid", "grantId": "grant-1", "expiresAt": "2020-01-01T00:00:00Z"}},
     "rejected", ["EXPIRED_CONSENT"], False),
    ({"consent": {"status": "valid", "grantId": "grant-1", "expiresAt": "2999-01-01T00:00:00Z"}},
     "admitted", [], True),
    ({"missingInputs": [{"field": "successCriteria", "code": "MISSING_SUCCESS_CRITERIA"}]},
     "needs_input", ["MISSING_SUCCESS_CRITERIA"], False),
    ({"consent": {"status": "missing"}}, "needs_input", ["MISSING_CONSENT"], True),
    ({"consent": {"status": "revoked"}}, "rejected", ["REVOKED_CONSENT"], False),
    ({"schema": None}, "rejected", ["MISSING_SCHEMA"], False),
    ({"note": "x"}, "rejected", ["UNKNOWN_FIELD"], False),
    ({"ticketId": None, "ticket_id": "ticket-1"}, "rejected",
     ["MISSING_TICKET_ID", "UNKNOWN_FIELD"], False),
])
def test_cli_intake_applies_the_pinned_contract(
    tmp_path: Path, autonomy_source: str, capsys: pytest.CaptureFixture[str],
    changes: dict, decision: str, reasons: list, draft_plan: bool,
) -> None:
    """The real pinned checker decides when it is available.

    Elsewhere the stub answers with the decision recorded here, so the test still
    proves that Wellman passes it on unchanged with the right exit code.
    """
    document = {key: value for key, value in {**_valid_ticket(), **changes}.items() if value is not None}
    path = _write_json(tmp_path / "intake.json", document)
    if autonomy_source != AUTONOMY_STANDARD_REVISION:
        _write_json(tmp_path / "intake.json.recorded", {
            "admitted": decision == "admitted", "decision": decision,
            "reasons": reasons, "draftPlanAllowed": draft_plan,
        })

    code = cli_main(["intake", str(path), "--root", str(tmp_path), "--json"])
    result = json.loads(capsys.readouterr().out)["decisions"][0]
    assert code == (0 if decision == "admitted" else 1)
    assert (result["decision"], result["reasons"]) == (decision, reasons)
    assert result["draftPlanAllowed"] is draft_plan


def test_cli_intake_missing_source_returns_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    empty_src = tmp_path / "empty-autonomy"
    empty_src.mkdir()
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(empty_src))
    valid_path = _write_json(tmp_path / "valid.json", _valid_ticket())

    assert cli_main(["intake", str(valid_path), "--root", str(tmp_path), "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "NOT_RUN"
    assert payload["grantsAuthority"] is False


@pytest.mark.parametrize("at,code_expected,admitted,decision,reasons,draft_plan", [
    ("2026-12-30T11:59:59Z", 0, True, "admitted", [], True),
    ("2026-12-30T12:00:00Z", 1, False, "rejected", ["EXPIRED_CONSENT"], False),
    ("2026-12-30T12:00:01Z", 1, False, "rejected", ["EXPIRED_CONSENT"], False),
])
def test_cli_intake_at_pins_consent_expiry_deterministically(
    tmp_path: Path, autonomy_source: str, capsys: pytest.CaptureFixture[str],
    at: str, code_expected: int, admitted: bool, decision: str, reasons: list, draft_plan: bool,
) -> None:
    document = {
        **_valid_ticket(),
        "consent": {"status": "valid", "grantId": "grant-1", "expiresAt": "2026-12-30T12:00:00Z"},
    }
    path = _write_json(tmp_path / "intake.json", document)
    code = cli_main(["intake", str(path), "--root", str(tmp_path), "--at", at, "--json"])
    payload = json.loads(capsys.readouterr().out)
    result = payload["decisions"][0]
    assert code == code_expected
    assert payload["evaluatedAt"] == at
    assert result["admitted"] is admitted
    assert result["decision"] == decision
    assert result["reasons"] == reasons
    assert result["draftPlanAllowed"] is draft_plan


def test_cli_intake_invalid_at_fails_closed(
    tmp_path: Path, autonomy_source: str, capsys: pytest.CaptureFixture[str],
) -> None:
    path = _write_json(tmp_path / "intake.json", _valid_ticket())
    code = cli_main(["intake", str(path), "--root", str(tmp_path), "--at", "not-a-timestamp", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["status"] == "NOT_RUN"
    assert payload["admitted"] is False
    assert payload["grantsAuthority"] is False
    assert "RFC 3339" in payload["error"]
