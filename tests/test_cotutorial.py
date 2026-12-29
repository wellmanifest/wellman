"""Tests for `wellman cotutorial` runbook planning, fail-closed mutation gates, and receipt capture."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import pytest

from wellman import cotutorial as ct
from wellman.cli import main


def _write_fake_cotutorial(tmp_path: Path, exit_code: int = 0) -> Path:
    script = tmp_path / "fake-cotutorial"
    log_path = tmp_path / "invoked-argv.json"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, pathlib, sys\n"
        f"pathlib.Path({str(log_path)!r}).write_text(json.dumps(sys.argv[1:]))\n"
        "argv = sys.argv[1:]\n"
        "if '--receipt-out' in argv and '--dry-run' not in argv:\n"
        "    out = pathlib.Path(argv[argv.index('--receipt-out') + 1])\n"
        "    plan = json.loads(pathlib.Path(argv[-1]).read_text())\n"
        "    out.parent.mkdir(parents=True, exist_ok=True)\n"
        "    out.write_text(json.dumps({\n"
        "        'schema': 'cotutorial.run-receipt/v1',\n"
        "        'runId': 'run_test_1234',\n"
        f"        'overallStatus': 'completed' if {exit_code} == 0 else 'failed',\n"
        "        'planSha256': plan.get('plan_hash'),\n"
        "    }))\n"
        f"raise SystemExit({exit_code})\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def test_list_runbooks_json(capsys):
    assert main(["cotutorial", "list", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == ct.LIST_SCHEMA
    assert payload["grantsAuthority"] is False
    assert payload["runbooks"] == list(ct.RUNBOOKS)


def test_plan_worktree_retire_preview_vs_apply(tmp_path, capsys):
    assert main(["cotutorial", "plan", "worktree-retire", "--root", str(tmp_path), "--ticket", "ticket-566", "--json"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["schema"] == ct.TUTORIAL_SCHEMA
    assert preview["plan_hash"] == ct.compute_plan_hash(preview)
    assert [step["id"] for step in preview["steps"]] == ["settle-lease", "prune-worktree"]
    assert all(step["kind"] == "read" for step in preview["steps"])
    assert all(step["probe"] == {"type": "shell", "command": step["actions"][0]["cmd"]} for step in preview["steps"])
    assert "--apply" not in preview["steps"][0]["actions"][0]["cmd"]
    preview_prune = preview["steps"][1]["actions"][0]["cmd"]
    assert "--repo " in preview_prune
    assert "--target-branch main" in preview_prune
    assert "--dry-run" in preview_prune
    assert "--json" in preview_prune
    assert "--root " not in preview_prune
    assert "--ticket " not in preview_prune
    assert "--apply" not in preview_prune

    assert main(["cotutorial", "plan", "worktree-retire", "--root", str(tmp_path), "--ticket", "ticket-566", "--apply", "--json"]) == 0
    mutating = json.loads(capsys.readouterr().out)
    assert all(step["kind"] == "write" for step in mutating["steps"])
    assert all(step["probe"] is None for step in mutating["steps"])
    assert "--apply" in mutating["steps"][0]["actions"][0]["cmd"]
    apply_prune = mutating["steps"][1]["actions"][0]["cmd"]
    assert "--repo " in apply_prune
    assert "--target-branch main" in apply_prune
    assert "--json" in apply_prune
    assert "--dry-run" not in apply_prune
    assert "--root " not in apply_prune
    assert "--ticket " not in apply_prune
    assert "--apply" not in apply_prune


def test_plan_docs_deliverable_both_and_fleet_runbooks(tmp_path, capsys):
    assert main([
        "cotutorial", "plan", "docs-deliverable",
        "--root", str(tmp_path),
        "--deliverable", "docs/report.md",
        "--mode", "both",
        "--kind", "analysis",
        "--id", "DOC-1",
        "--receipt", ".subactor/receipts/docs-prep.json",
        "--json",
    ]) == 0
    docs_plan = json.loads(capsys.readouterr().out)
    assert [s["id"] for s in docs_plan["steps"]] == ["prepare-docs", "complete-docs"]
    assert docs_plan["steps"][0]["kind"] == "write"
    assert docs_plan["steps"][1]["depends_on"] == ["prepare-docs"]

    assert main(["cotutorial", "plan", "fleet-check", "--root", str(tmp_path), "--standard", "docs", "--json"]) == 0
    fleet_check = json.loads(capsys.readouterr().out)
    assert [s["id"] for s in fleet_check["steps"]] == ["discover-fleet", "check-fleet"]
    assert all(s["kind"] == "read" for s in fleet_check["steps"])
    assert "fleet discover --root " in fleet_check["steps"][0]["probe"]["command"]
    assert "fleet check --root " in fleet_check["steps"][1]["probe"]["command"]
    assert "--standard" not in fleet_check["steps"][1]["probe"]["command"]

    assert main(["cotutorial", "plan", "fleet-adopt", "--root", str(tmp_path), "--json"]) == 0
    fleet_preview = json.loads(capsys.readouterr().out)
    assert [s["id"] for s in fleet_preview["steps"]] == ["discover-fleet", "plan-fleet"]
    assert "fleet plan --root " in fleet_preview["steps"][1]["probe"]["command"]
    assert " baseline --json" in fleet_preview["steps"][1]["probe"]["command"]

    assert main(["cotutorial", "plan", "fleet-adopt", "--root", str(tmp_path), "--standard", "docs", "--apply", "--json"]) == 0
    fleet_apply = json.loads(capsys.readouterr().out)
    assert [s["id"] for s in fleet_apply["steps"]] == ["discover-fleet", "plan-fleet", "adopt-fleet", "verify-fleet"]
    assert fleet_apply["steps"][2]["kind"] == "write"
    assert "fleet adopt --root " in fleet_apply["steps"][2]["actions"][0]["cmd"]
    assert " docs --apply" in fleet_apply["steps"][2]["actions"][0]["cmd"]
    assert "fleet check --root " in fleet_apply["steps"][3]["probe"]["command"]


def test_plan_output_and_validation_refusals(tmp_path, capsys):
    out_file = tmp_path / ".subactor" / "recovery" / "plan.json"
    assert main([
        "cotutorial", "plan", "fleet-check",
        "--root", str(tmp_path),
        "--output", str(out_file),
        "--json",
    ]) == 0
    capsys.readouterr()
    assert json.loads(out_file.read_text(encoding="utf-8"))["schema"] == ct.TUTORIAL_SCHEMA

    for argv in (
        ["cotutorial", "plan", "worktree-retire", "--root", str(tmp_path), "--ticket", "ticket-abc"],
        ["cotutorial", "plan", "worktree-retire", "--root", str(tmp_path), "--ticket", "../bad"],
        ["cotutorial", "plan", "docs-deliverable", "--root", str(tmp_path), "--deliverable", "../escape.md"],
        ["cotutorial", "plan", "docs-deliverable", "--root", str(tmp_path), "--deliverable", "/etc/passwd"],
    ):
        assert main(argv) == 2

    cyclic = {
        "schema": ct.TUTORIAL_SCHEMA,
        "id": "cyclic",
        "title": "Cyclic plan",
        "steps": [
            {"id": "a", "actor": "machine", "kind": "read", "depends_on": ["b"], "actions": [{"cmd": "echo a"}]},
            {"id": "b", "actor": "machine", "kind": "read", "depends_on": ["a"], "actions": [{"cmd": "echo b"}]},
        ],
    }
    cyclic_file = tmp_path / "cyclic.json"
    cyclic_file.write_text(json.dumps(cyclic), encoding="utf-8")
    assert main(["cotutorial", "run", "--root", str(tmp_path), "--plan", str(cyclic_file)]) == 2

    bad_schema_file = tmp_path / "bad.json"
    bad_schema_file.write_text(json.dumps({"schema": "other/v1"}), encoding="utf-8")
    assert main(["cotutorial", "run", "--root", str(tmp_path), "--plan", str(bad_schema_file)]) == 2


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="POSIX symlinks required")
def test_plan_output_refuses_symlink_escape(tmp_path):
    target = tmp_path / "outside"
    target.mkdir()
    link = tmp_path / "link"
    os.symlink(target, link)
    assert main(["cotutorial", "plan", "fleet-check", "--root", str(tmp_path), "--output", str(link / "plan.json")]) == 2


def test_run_fail_closed_mutation_gates_and_delegation(tmp_path, capsys):
    fake_bin = _write_fake_cotutorial(tmp_path, exit_code=0)
    plan = ct.build_runbook("worktree-retire", root=tmp_path, ticket="ticket-566", apply=True)
    settle_cmd = plan["steps"][0]["actions"][0]["cmd"]
    prune_cmd = plan["steps"][1]["actions"][0]["cmd"]
    log_path = tmp_path / "invoked-argv.json"

    # 1. Missing --yes refuses without invoking subprocess
    assert main([
        "cotutorial", "run", "worktree-retire",
        "--root", str(tmp_path), "--ticket", "ticket-566", "--apply",
        "--cotutorial-bin", str(fake_bin), "--json",
    ]) == 2
    assert not log_path.exists()
    capsys.readouterr()

    # 2. --yes without --cmd refuses without invoking subprocess
    assert main([
        "cotutorial", "run", "worktree-retire",
        "--root", str(tmp_path), "--ticket", "ticket-566", "--apply", "--yes",
        "--cotutorial-bin", str(fake_bin), "--json",
    ]) == 2
    assert not log_path.exists()
    capsys.readouterr()

    # 3. Mismatched --cmd refuses without invoking subprocess
    assert main([
        "cotutorial", "run", "worktree-retire",
        "--root", str(tmp_path), "--ticket", "ticket-566", "--apply", "--yes",
        "--cmd", f"settle-lease=WRONG",
        "--cmd", f"prune-worktree={prune_cmd}",
        "--cotutorial-bin", str(fake_bin), "--json",
    ]) == 2
    assert not log_path.exists()
    capsys.readouterr()

    # 4. Exact --yes and --cmd allowlist delegates and verifies cotutorial.run-receipt/v1
    receipt_out = tmp_path / ".subactor" / "recovery" / "custom-receipt.json"
    assert main([
        "cotutorial", "run", "worktree-retire",
        "--root", str(tmp_path), "--ticket", "ticket-566", "--apply", "--yes",
        "--cmd", f"settle-lease={settle_cmd}",
        "--cmd", f"prune-worktree={prune_cmd}",
        "--receipt-out", str(receipt_out),
        "--cotutorial-bin", str(fake_bin), "--json",
    ]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == ct.REPORT_SCHEMA
    assert report["grantsAuthority"] is False
    assert report["receiptVerified"] is True
    assert report["receiptStatus"] == "completed"
    assert report["runId"] == "run_test_1234"
    invoked = json.loads(log_path.read_text(encoding="utf-8"))
    assert invoked[:5] == ["run", "--executor", "shell", "--allow-shell-probes", "--receipt-out"]
    assert "--yes" in invoked
    assert f"settle-lease={settle_cmd}" in invoked
    assert f"prune-worktree={prune_cmd}" in invoked


def test_run_dry_run_and_read_only_and_missing_binary(tmp_path, monkeypatch, capsys):
    fake_bin = _write_fake_cotutorial(tmp_path, exit_code=0)
    assert main([
        "cotutorial", "run", "worktree-retire",
        "--root", str(tmp_path), "--ticket", "ticket-566", "--apply", "--dry-run",
        "--cotutorial-bin", str(fake_bin), "--json",
    ]) == 0
    dry_report = json.loads(capsys.readouterr().out)
    assert dry_report["receiptVerified"] is False

    assert main([
        "cotutorial", "run", "fleet-check",
        "--root", str(tmp_path),
        "--cotutorial-bin", str(fake_bin), "--json",
    ]) == 0
    read_report = json.loads(capsys.readouterr().out)
    assert read_report["receiptVerified"] is True

    monkeypatch.setattr("shutil.which", lambda _name: None)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "no-home")
    assert main(["cotutorial", "run", "fleet-check", "--root", str(tmp_path), "--json"]) == 127
    missing_report = json.loads(capsys.readouterr().out)
    assert missing_report["receiptVerified"] is False


def test_command_timeout_forwarded_and_validated(tmp_path: Path, capsys):
    fake_bin = _write_fake_cotutorial(tmp_path, exit_code=0)
    log_path = tmp_path / "invoked-argv.json"

    assert main([
        "cotutorial", "run", "fleet-check",
        "--root", str(tmp_path),
        "--cotutorial-bin", str(fake_bin),
        "--command-timeout", "120",
        "--json",
    ]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["grantsAuthority"] is False
    argv = json.loads(log_path.read_text(encoding="utf-8"))
    idx = argv.index("--command-timeout")
    assert argv[idx + 1] == "120"

    assert main([
        "cotutorial", "run", "fleet-check",
        "--root", str(tmp_path),
        "--cotutorial-bin", str(fake_bin),
        "--json",
    ]) == 0
    capsys.readouterr()
    argv_default = json.loads(log_path.read_text(encoding="utf-8"))
    assert "--command-timeout" not in argv_default

    for bad in ("0", "-5"):
        assert main([
            "cotutorial", "run", "fleet-check",
            "--root", str(tmp_path),
            "--cotutorial-bin", str(fake_bin),
            "--command-timeout", bad,
            "--json",
        ]) == 2
        err_payload = json.loads(capsys.readouterr().out)
        assert "command_timeout" in err_payload["error"]

    with pytest.raises(ct.CotutorialBridgeError, match="command_timeout"):
        ct.run_cotutorial_plan(
            root=tmp_path,
            runbook="fleet-check",
            cotutorial_bin=str(fake_bin),
            command_timeout=True,
        )
