"""Regression and conformance tests for wellmanifest/autonomy integration (issue #123)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from wellman.applicability import CAPABILITIES, RULES
from wellman.autonomy_pack_checker import (
    AUTONOMY_STANDARD_REVISION,
    SOURCE_ENVIRONMENT,
    check_autonomy_pack,
)
from wellman.cli import main as cli_main
from wellman.registry import get_standard
from wellman.runner import ConformanceRunner


def _autonomy_checkout() -> Path:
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
    pytest.skip(f"wellmanifest/autonomy missing pinned commit {AUTONOMY_STANDARD_REVISION}")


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
    pack = get_standard("wellmanifest/autonomy")
    assert pack is not None
    assert pack.id == "wellmanifest/autonomy"
    assert get_standard("autonomy") == pack
    assert CAPABILITIES["autonomy"] == "contract:autonomy-ticket-admission"
    assert "wellmanifest/autonomy" in RULES


def test_non_adopted_repo_emits_no_autonomy_findings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(_autonomy_checkout()))
    _init_repo(tmp_path, adopt=False)
    findings = ConformanceRunner(tmp_path).run_all()
    assert not [f for f in findings if f.code.startswith("GOV-AUTONOMY-")]


def test_adopted_repo_passes_valid_ticket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(_autonomy_checkout()))
    _init_repo(tmp_path, adopt=True)
    ticket_file = _write_json(tmp_path / "project" / "ticket-123" / "intake.json", _valid_ticket())
    subprocess.run(["git", "-C", str(tmp_path), "add", str(ticket_file)], check=True)

    findings = check_autonomy_pack(tmp_path, required=True)
    assert findings == []


def test_adopted_repo_flags_incomplete_and_rejected_tickets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(_autonomy_checkout()))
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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(SOURCE_ENVIRONMENT, str(_autonomy_checkout()))
    valid_path = _write_json(tmp_path / "valid.json", _valid_ticket("ticket-500", revision=1))
    inc_path = _write_json(tmp_path / "incomplete.json", _incomplete_ticket("ticket-501"))
    fixed_path = _write_json(tmp_path / "corrected.json", _valid_ticket("ticket-501", revision=2))
    bad_op_data = _valid_ticket("ticket-502")
    bad_op_data["route"]["operation"] = "unknown_op"
    bad_op_path = _write_json(tmp_path / "bad_op.json", bad_op_data)

    # Valid ticket -> exit 0
    assert cli_main(["intake", str(valid_path), "--root", str(tmp_path), "--json"]) == 0
    payload_ok = json.loads(capsys.readouterr().out)
    assert payload_ok["admitted"] is True
    assert payload_ok["grantsAuthority"] is False
    assert payload_ok["standardRevision"] == AUTONOMY_STANDARD_REVISION

    # Incomplete ticket -> exit 1 + idempotent replay
    assert cli_main(["intake", str(inc_path), "--root", str(tmp_path), "--json"]) == 1
    first = json.loads(capsys.readouterr().out)["decisions"][0]
    assert first["decision"] == "needs_input"
    assert "MISSING_GOAL" in first["reasons"]

    assert cli_main(["intake", str(inc_path), "--root", str(tmp_path), "--json"]) == 1
    second = json.loads(capsys.readouterr().out)["decisions"][0]
    assert second["fingerprint"] == first["fingerprint"]
    assert second["reasons"] == first["reasons"]

    # Corrected ticket retaining same ticketId -> exit 0
    assert cli_main(["intake", str(fixed_path), "--root", str(tmp_path), "--json"]) == 0
    fixed = json.loads(capsys.readouterr().out)["decisions"][0]
    assert fixed["admitted"] is True
    assert fixed["ticketId"] == "ticket-501"
    assert fixed["revision"] == 2

    # Known executor with unknown operation -> exit 1 rejected
    assert cli_main(["intake", str(bad_op_path), "--root", str(tmp_path), "--json"]) == 1
    rej = json.loads(capsys.readouterr().out)["decisions"][0]
    assert rej["decision"] == "rejected"
    assert "UNSUPPORTED_OPERATION" in rej["reasons"]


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
