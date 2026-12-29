"""Built-in CoTutorial bridge for governed Wellman runbooks and run receipts."""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence

from wellman.adoption import safe_path

TUTORIAL_SCHEMA = "cotutorial.tutorial/v1"
RECEIPT_SCHEMA = "cotutorial.run-receipt/v1"
REPORT_SCHEMA = "wellman.cotutorial-run-report/v1"
LIST_SCHEMA = "wellman.cotutorial-runbooks/v1"
RUNBOOKS = ("worktree-retire", "docs-deliverable", "fleet-check", "fleet-adopt")

_TICKET_RE = re.compile(r"^ticket-[0-9]{3,}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_SLUG_SANITIZE_RE = re.compile(r"[^a-z0-9._-]+")


class CotutorialBridgeError(ValueError):
    """Fail-closed validation or mutation-allowlist violation."""


def _safe_no_symlinks(path: Path) -> Path:
    try:
        return safe_path(path)
    except ValueError as error:
        raise CotutorialBridgeError(str(error)) from error


def _validate_safe_token(value: str, label: str, pattern: "re.Pattern[str]" = _TOKEN_RE) -> str:
    if (
        not isinstance(value, str)
        or not value
        or ".." in value
        or any(ord(ch) < 32 for ch in value)
        or not pattern.fullmatch(value)
    ):
        raise CotutorialBridgeError(f"invalid {label}: {value!r}")
    return value


def _validate_relative_path(value: str, label: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or "\\" in value
        or value.startswith(("/", "!"))
        or ":" in value
        or any(ord(ch) < 32 for ch in value)
    ):
        raise CotutorialBridgeError(f"invalid repository-relative {label}: {value!r}")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise CotutorialBridgeError(f"invalid repository-relative {label}: {value!r}")
    return value


def _slug_fragment(value: str) -> str:
    cleaned = _SLUG_SANITIZE_RE.sub("-", value.lower()).strip("-")
    return cleaned or "target"


def compute_plan_hash(plan: Dict[str, Any]) -> str:
    """Compute the canonical SHA-256 matching cotutorial.models.Tutorial."""
    steps_payload: List[Dict[str, Any]] = []
    for step in plan.get("steps", []):
        entry: Dict[str, Any] = {
            "id": step["id"],
            "actor": step.get("actor", "machine"),
            "kind": step.get("kind", "read"),
            "depends_on": step.get("depends_on", []),
            "probe": step.get("probe"),
            "requires_grant": bool(step.get("requires_grant", False)),
        }
        if step.get("human_input"):
            entry["human_input"] = step["human_input"]
        if step.get("actions"):
            entry["actions"] = step["actions"]
        steps_payload.append(entry)
    payload = {
        "schema": plan["schema"],
        "id": plan["id"],
        "title": plan["title"],
        "steps": steps_payload,
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def validate_tutorial_plan(plan: Any) -> List[Dict[str, Any]]:
    """Validate cotutorial.tutorial/v1 structure and acyclic step dependencies."""
    if not isinstance(plan, dict):
        raise CotutorialBridgeError("tutorial plan must be a JSON object")
    if plan.get("schema") != TUTORIAL_SCHEMA:
        raise CotutorialBridgeError(f"plan schema must be {TUTORIAL_SCHEMA}")
    for key in ("id", "title"):
        val = plan.get(key)
        if not isinstance(val, str) or not val.strip():
            raise CotutorialBridgeError(f"plan requires non-empty '{key}'")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        raise CotutorialBridgeError("plan requires a non-empty 'steps' list")

    by_id: Dict[str, Dict[str, Any]] = {}
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise CotutorialBridgeError(f"step {index} must be an object")
        step_id = step.get("id")
        if not isinstance(step_id, str) or not step_id.strip():
            raise CotutorialBridgeError(f"step {index} requires non-empty 'id'")
        if step_id in by_id:
            raise CotutorialBridgeError(f"duplicate step id: {step_id}")
        actor = step.get("actor", "machine")
        kind = step.get("kind", "read")
        if actor not in ("machine", "human"):
            raise CotutorialBridgeError(f"step '{step_id}' has invalid actor: {actor!r}")
        if kind not in ("read", "write", "manual"):
            raise CotutorialBridgeError(f"step '{step_id}' has invalid kind: {kind!r}")
        deps = step.get("depends_on", [])
        if not isinstance(deps, list) or any(not isinstance(dep, str) or not dep for dep in deps):
            raise CotutorialBridgeError(f"step '{step_id}' has invalid depends_on list")
        actions = step.get("actions", [])
        if actions is not None:
            if not isinstance(actions, list):
                raise CotutorialBridgeError(f"step '{step_id}' actions must be a list")
            for action in actions:
                if not isinstance(action, dict):
                    raise CotutorialBridgeError(f"step '{step_id}' action must be an object")
        by_id[step_id] = step

    indegree: Dict[str, int] = {sid: 0 for sid in by_id}
    dependents: Dict[str, List[str]] = {sid: [] for sid in by_id}
    for sid, step in by_id.items():
        for dep in step.get("depends_on", []):
            if dep not in by_id:
                raise CotutorialBridgeError(f"step '{sid}' depends on unknown step '{dep}'")
            if dep == sid:
                raise CotutorialBridgeError(f"step '{sid}' cannot depend on itself")
            indegree[sid] += 1
            dependents[dep].append(sid)

    queue: deque[str] = deque(sid for sid, deg in indegree.items() if deg == 0)
    ordered: List[Dict[str, Any]] = []
    while queue:
        sid = queue.popleft()
        ordered.append(by_id[sid])
        for nxt in dependents[sid]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if len(ordered) != len(by_id):
        raise CotutorialBridgeError("tutorial plan contains a dependency cycle")
    return ordered


def _make_step(
    *,
    step_id: str,
    title: str,
    kind: str,
    description: str,
    cmd: str,
    depends_on: Optional[List[str]] = None,
) -> Dict[str, Any]:
    probe: Optional[Dict[str, Any]] = (
        {"type": "shell", "command": cmd} if kind == "read" else None
    )
    return {
        "id": step_id,
        "title": title,
        "actor": "machine",
        "kind": kind,
        "depends_on": list(depends_on or []),
        "probe": probe,
        "bang_links": [],
        "bang_commands": [],
        "boundary_code": None,
        "requires_grant": False,
        "status": "pending",
        "human_input": {},
        "actions": [{"cmd": cmd, "expect": {"exit": 0}}],
        "triggers": [],
        "sensors": [],
        "description": description,
    }


def _resolve_gov_helper(root: Path, filename: str) -> Path:
    gov_path = root / ".governance" / filename
    scripts_path = root / "scripts" / filename
    if gov_path.exists():
        return gov_path
    if scripts_path.exists():
        return scripts_path
    return gov_path


def _build_worktree_retire(
    *,
    root: Path,
    ticket: Optional[str],
    apply: bool,
) -> Dict[str, Any]:
    if not ticket:
        raise CotutorialBridgeError("worktree-retire runbook requires --ticket")
    ticket_id = _validate_safe_token(ticket, "ticket", _TICKET_RE)
    root_q = shlex.quote(str(root))
    ticket_q = shlex.quote(ticket_id)
    release_script = shlex.quote(str(_resolve_gov_helper(root, "terminal_lease_release.py")))
    prune_script = shlex.quote(str(_resolve_gov_helper(root, "prune_merged_worktrees.py")))
    apply_flag = " --apply" if apply else ""
    prune_dry_run = "" if apply else " --dry-run"
    step_kind = "write" if apply else "read"

    settle_cmd = f"python3 {release_script} --root {root_q} --settle-verified --ticket {ticket_q}{apply_flag}"
    prune_cmd = f"python3 {prune_script} --repo {root_q} --target-branch main{prune_dry_run} --json"

    return {
        "schema": TUTORIAL_SCHEMA,
        "id": f"wellman-worktree-retire-{ticket_id}{'-apply' if apply else '-preview'}",
        "title": f"Settle and prune merged worktree for {ticket_id}",
        "summary": (
            f"{'Apply' if apply else 'Preview read-only'} verified terminal lease settlement "
            f"and merged worktree pruning for {ticket_id}."
        ),
        "generator": "wellman-cotutorial",
        "tags": ["wellman", "cotutorial", "worktree-retire", ticket_id],
        "steps": [
            _make_step(
                step_id="settle-lease",
                title=f"{'Settle' if apply else 'Preview settlement for'} {ticket_id} lease",
                kind=step_kind,
                description="Delegate terminal lease verification and settlement to pinned terminal_lease_release.py.",
                cmd=settle_cmd,
            ),
            _make_step(
                step_id="prune-worktree",
                title=f"{'Prune' if apply else 'Preview pruning for'} clean {ticket_id} worktree",
                kind=step_kind,
                description="Delegate merged worktree pruning to pinned prune_merged_worktrees.py.",
                cmd=prune_cmd,
                depends_on=["settle-lease"],
            ),
        ],
    }


def _build_docs_deliverable(
    *,
    root: Path,
    deliverable: Optional[str],
    mode: str,
    kind: Optional[str],
    document_id: Optional[str],
    receipt: Optional[str],
) -> Dict[str, Any]:
    if not deliverable:
        raise CotutorialBridgeError("docs-deliverable runbook requires --deliverable")
    rel_deliverable = _validate_relative_path(deliverable, "deliverable")
    if mode not in ("prepare", "complete", "both"):
        raise CotutorialBridgeError(f"invalid docs-deliverable mode: {mode!r}")

    root_q = shlex.quote(str(root))
    deliv_q = shlex.quote(rel_deliverable)
    prep_parts = ["wellman", "docs", "prepare", "--root", root_q, "--deliverable", deliv_q]
    if kind:
        prep_parts.extend(["--kind", shlex.quote(_validate_safe_token(kind, "kind"))])
    if document_id:
        prep_parts.extend(["--id", shlex.quote(_validate_safe_token(document_id, "document id"))])
    prep_kind = "read"
    if receipt:
        rel_receipt = _validate_relative_path(receipt, "receipt")
        if not rel_receipt.startswith(".subactor/receipts/"):
            raise CotutorialBridgeError("docs --receipt must live under .subactor/receipts/")
        prep_parts.extend(["--receipt", shlex.quote(rel_receipt)])
        prep_kind = "write"

    steps: List[Dict[str, Any]] = []
    if mode in ("prepare", "both"):
        steps.append(
            _make_step(
                step_id="prepare-docs",
                title=f"Prepare documentation deliverable {rel_deliverable}",
                kind=prep_kind,
                description="Run wellman docs prepare via the pinned Docs runtime.",
                cmd=" ".join(prep_parts),
            )
        )
    if mode in ("complete", "both"):
        comp_cmd = f"wellman docs complete --root {root_q} --deliverable {deliv_q}"
        steps.append(
            _make_step(
                step_id="complete-docs",
                title=f"Complete documentation deliverable {rel_deliverable}",
                kind="read",
                description="Verify completion and deliverable binding via wellman docs complete.",
                cmd=comp_cmd,
                depends_on=["prepare-docs"] if mode == "both" else [],
            )
        )

    return {
        "schema": TUTORIAL_SCHEMA,
        "id": f"wellman-docs-deliverable-{_slug_fragment(rel_deliverable)}",
        "title": f"Wellman Docs runbook for {rel_deliverable}",
        "summary": f"Execute pinned Docs workflow ({mode}) for {rel_deliverable}.",
        "generator": "wellman-cotutorial",
        "tags": ["wellman", "cotutorial", "docs-deliverable"],
        "steps": steps,
    }


def _build_fleet_check(
    *,
    root: Path,
    standard: Optional[str],
) -> Dict[str, Any]:
    root_q = shlex.quote(str(root))
    std_note = ""
    if standard:
        std_note = f" (requested standard filter: {_validate_safe_token(standard, 'standard')})"
    return {
        "schema": TUTORIAL_SCHEMA,
        "id": "wellman-fleet-check",
        "title": f"Discover and check repository fleet under {root.name}",
        "summary": "Read-only fleet discovery and standards compliance verification.",
        "generator": "wellman-cotutorial",
        "tags": ["wellman", "cotutorial", "fleet-check"],
        "steps": [
            _make_step(
                step_id="discover-fleet",
                title="Discover repositories",
                kind="read",
                description="Discover repositories under target root.",
                cmd=f"wellman fleet discover --root {root_q} --json",
            ),
            _make_step(
                step_id="check-fleet",
                title="Verify fleet standards compliance",
                kind="read",
                description=f"Run deterministic wellman fleet check across discovered repositories{std_note}.",
                cmd=f"wellman fleet check --root {root_q} --json",
                depends_on=["discover-fleet"],
            ),
        ],
    }


def _build_fleet_adopt(
    *,
    root: Path,
    standard: Optional[str],
    profile: Optional[str],
    apply: bool,
) -> Dict[str, Any]:
    root_q = shlex.quote(str(root))
    target_raw = profile or standard or "baseline"
    target_q = shlex.quote(_validate_safe_token(target_raw, "target"))

    steps: List[Dict[str, Any]] = [
        _make_step(
            step_id="discover-fleet",
            title="Discover fleet repositories",
            kind="read",
            description="List repositories under target root.",
            cmd=f"wellman fleet discover --root {root_q} --json",
        ),
        _make_step(
            step_id="plan-fleet",
            title="Plan fleet standard adoption",
            kind="read",
            description="Generate deterministic fleet adoption plan.",
            cmd=f"wellman fleet plan --root {root_q} {target_q} --json",
            depends_on=["discover-fleet"],
        ),
    ]
    if apply:
        steps.append(
            _make_step(
                step_id="adopt-fleet",
                title="Apply fleet adoption",
                kind="write",
                description="Execute approved fleet adoption mutations.",
                cmd=f"wellman fleet adopt --root {root_q} {target_q} --apply",
                depends_on=["plan-fleet"],
            )
        )
        steps.append(
            _make_step(
                step_id="verify-fleet",
                title="Verify post-adoption fleet compliance",
                kind="read",
                description="Re-check fleet compliance after adoption.",
                cmd=f"wellman fleet check --root {root_q} --json",
                depends_on=["adopt-fleet"],
            )
        )
    return {
        "schema": TUTORIAL_SCHEMA,
        "id": f"wellman-fleet-adopt{'-apply' if apply else '-preview'}",
        "title": f"{'Adopt' if apply else 'Plan'} standards across repository fleet under {root.name}",
        "summary": "Governed CoTutorial workflow for fleet planning, adoption, and verification.",
        "generator": "wellman-cotutorial",
        "tags": ["wellman", "cotutorial", "fleet-adopt"],
        "steps": steps,
    }


def build_runbook(
    runbook: str,
    *,
    root: Path,
    ticket: Optional[str] = None,
    deliverable: Optional[str] = None,
    mode: str = "prepare",
    kind: Optional[str] = None,
    document_id: Optional[str] = None,
    receipt: Optional[str] = None,
    standard: Optional[str] = None,
    profile: Optional[str] = None,
    apply: bool = False,
) -> Dict[str, Any]:
    """Build and validate a cotutorial.tutorial/v1 runbook for a standard workflow."""
    resolved_root = _safe_no_symlinks(root)
    if runbook == "worktree-retire":
        plan = _build_worktree_retire(root=resolved_root, ticket=ticket, apply=apply)
    elif runbook == "docs-deliverable":
        plan = _build_docs_deliverable(
            root=resolved_root,
            deliverable=deliverable,
            mode=mode,
            kind=kind,
            document_id=document_id,
            receipt=receipt,
        )
    elif runbook == "fleet-check":
        plan = _build_fleet_check(root=resolved_root, standard=standard)
    elif runbook == "fleet-adopt":
        plan = _build_fleet_adopt(
            root=resolved_root, standard=standard, profile=profile, apply=apply
        )
    else:
        raise CotutorialBridgeError(
            f"unknown runbook {runbook!r}; expected one of: {', '.join(RUNBOOKS)}"
        )
    validate_tutorial_plan(plan)
    plan["plan_hash"] = compute_plan_hash(plan)
    return plan


def parse_cmd_allowlist(raw_cmds: Sequence[str]) -> Dict[str, str]:
    """Parse repeatable STEP_ID=COMMAND bindings without allowing conflicts."""
    allowlist: Dict[str, str] = {}
    for entry in raw_cmds:
        if not isinstance(entry, str) or "=" not in entry:
            raise CotutorialBridgeError(
                f"invalid --cmd binding {entry!r}; expected STEP_ID=COMMAND"
            )
        step_id, command = entry.split("=", 1)
        step_id = step_id.strip()
        command = command.strip()
        if not step_id or not command:
            raise CotutorialBridgeError(
                f"invalid --cmd binding {entry!r}; STEP_ID and COMMAND must be non-empty"
            )
        if step_id in allowlist and allowlist[step_id] != command:
            raise CotutorialBridgeError(
                f"conflicting --cmd bindings supplied for step '{step_id}'"
            )
        allowlist[step_id] = command
    return allowlist


def _resolve_cotutorial_binary(explicit: Optional[str]) -> Optional[Path]:
    if explicit:
        candidate = _safe_no_symlinks(Path(explicit))
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            raise CotutorialBridgeError(f"cotutorial binary is not executable: {explicit}")
        return candidate
    found = shutil.which("cotutorial")
    if found:
        return Path(found)
    fallback = Path.home() / ".local" / "bin" / "cotutorial"
    if fallback.is_file() and os.access(fallback, os.X_OK):
        return fallback
    return None


def _write_json_safe(path: Path, payload: Dict[str, Any]) -> Path:
    resolved = _safe_no_symlinks(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return resolved


def _read_receipt(receipt_path: Path) -> Dict[str, Any]:
    if not receipt_path.is_file():
        return {"verified": False, "status": None, "run_id": None, "plan_hash": None}
    try:
        data = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"verified": False, "status": None, "run_id": None, "plan_hash": None}
    if not isinstance(data, dict) or data.get("schema") != RECEIPT_SCHEMA:
        return {"verified": False, "status": None, "run_id": None, "plan_hash": None}
    return {
        "verified": True,
        "status": data.get("overallStatus") or data.get("status"),
        "run_id": data.get("runId") or data.get("run_id"),
        "plan_hash": data.get("planSha256") or data.get("plan_hash"),
    }


def _collect_step_commands(steps: List[Dict[str, Any]]) -> Dict[str, str]:
    commands: Dict[str, str] = {}
    for step in steps:
        actions = step.get("actions") or []
        cmds = [action.get("cmd") for action in actions if isinstance(action, dict) and action.get("cmd")]
        if step.get("kind") == "write" and len(cmds) != 1:
            raise CotutorialBridgeError(
                f"mutating step '{step['id']}' must declare exactly one exact command"
            )
        if cmds:
            commands[step["id"]] = str(cmds[0]).strip()
    return commands


def _validate_run_permissions(
    *,
    steps: List[Dict[str, Any]],
    step_commands: Dict[str, str],
    allowlist: Dict[str, str],
    yes: bool,
    dry_run: bool,
) -> List[str]:
    if dry_run:
        return []
    known_ids = {step["id"] for step in steps}
    unknown = [sid for sid in allowlist if sid not in known_ids]
    if unknown:
        raise CotutorialBridgeError(f"--cmd references unknown step id(s): {', '.join(unknown)}")
    for sid, supplied in allowlist.items():
        expected = step_commands.get(sid)
        if expected is None or supplied != expected:
            raise CotutorialBridgeError(
                f"--cmd allowlist mismatch for step '{sid}': expected exact plan command"
            )

    mutating = [step["id"] for step in steps if step.get("kind") == "write"]
    if mutating:
        if not yes:
            raise CotutorialBridgeError(
                "mutating runbook requires explicit --yes and per-step --cmd STEP_ID=COMMAND "
                f"allowlist ({', '.join(mutating)}); use `wellman cotutorial plan` for preview"
            )
        missing = [sid for sid in mutating if sid not in allowlist]
        if missing:
            raise CotutorialBridgeError(
                f"mutating step(s) missing explicit --cmd STEP_ID=COMMAND allowlist: {', '.join(missing)}"
            )

    bindings: List[str] = []
    for step in steps:
        sid = step["id"]
        cmd = step_commands.get(sid)
        if not cmd:
            continue
        if step.get("kind") == "write":
            bindings.append(f"{sid}={allowlist[sid]}")
        else:
            bindings.append(f"{sid}={cmd}")
    return bindings


def run_cotutorial_plan(
    *,
    root: Path,
    runbook: Optional[str] = None,
    plan_file: Optional[Path] = None,
    plan_out: Optional[Path] = None,
    receipt_out: Optional[Path] = None,
    ticket: Optional[str] = None,
    deliverable: Optional[str] = None,
    mode: str = "prepare",
    kind: Optional[str] = None,
    document_id: Optional[str] = None,
    receipt: Optional[str] = None,
    standard: Optional[str] = None,
    profile: Optional[str] = None,
    apply: bool = False,
    yes: bool = False,
    dry_run: bool = False,
    raw_cmds: Sequence[str] = (),
    cotutorial_bin: Optional[str] = None,
    command_timeout: Optional[int] = None,
) -> Dict[str, Any]:
    """Validate permissions fail-closed and delegate execution to CoTutorial."""
    if bool(runbook) == bool(plan_file):
        raise CotutorialBridgeError("pass either <runbook> or --plan FILE, not both")
    if command_timeout is not None and (type(command_timeout) is not int or command_timeout < 1):
        raise CotutorialBridgeError("command_timeout must be a positive integer")

    resolved_root = _safe_no_symlinks(root)
    recovery_dir = resolved_root / ".subactor" / "recovery"

    if plan_file is not None:
        resolved_plan_path = _safe_no_symlinks(plan_file)
        if not resolved_plan_path.is_file():
            raise CotutorialBridgeError(f"plan file does not exist: {plan_file}")
        try:
            plan = json.loads(resolved_plan_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise CotutorialBridgeError(f"unreadable plan file {plan_file}: {error}") from error
        validate_tutorial_plan(plan)
        if not plan.get("plan_hash"):
            plan["plan_hash"] = compute_plan_hash(plan)
    else:
        assert runbook is not None
        plan = build_runbook(
            runbook,
            root=resolved_root,
            ticket=ticket,
            deliverable=deliverable,
            mode=mode,
            kind=kind,
            document_id=document_id,
            receipt=receipt,
            standard=standard,
            profile=profile,
            apply=apply,
        )
        default_plan_path = recovery_dir / f"cotutorial-{plan['id']}.json"
        resolved_plan_path = _safe_no_symlinks(plan_out if plan_out is not None else default_plan_path)

    steps = list(plan["steps"])
    step_commands = _collect_step_commands(steps)
    allowlist = parse_cmd_allowlist(raw_cmds)
    cmd_bindings = _validate_run_permissions(
        steps=steps,
        step_commands=step_commands,
        allowlist=allowlist,
        yes=yes,
        dry_run=dry_run,
    )

    binary = _resolve_cotutorial_binary(cotutorial_bin)
    if binary is None:
        return {
            "schema": REPORT_SCHEMA,
            "grantsAuthority": False,
            "returncode": 127,
            "error": "cotutorial CLI binary not found on PATH or ~/.local/bin/cotutorial",
            "planPath": str(resolved_plan_path),
            "planHash": plan.get("plan_hash"),
            "receiptPath": None,
            "receiptVerified": False,
            "receiptStatus": None,
            "runId": None,
            "stdout": "",
            "stderr": "",
        }

    if plan_file is None or plan_out is not None:
        resolved_plan_path = _write_json_safe(resolved_plan_path, plan)

    default_receipt = recovery_dir / f"cotutorial-{plan['id']}-receipt.json"
    resolved_receipt = _safe_no_symlinks(receipt_out if receipt_out is not None else default_receipt)
    resolved_receipt.parent.mkdir(parents=True, exist_ok=True)

    argv: List[str] = [
        str(binary),
        "run",
        "--executor",
        "shell",
        "--allow-shell-probes",
        "--receipt-out",
        str(resolved_receipt),
    ]
    if dry_run:
        argv.append("--dry-run")
    if yes:
        argv.append("--yes")
    if command_timeout is not None:
        argv.extend(["--command-timeout", str(command_timeout)])
    for binding in cmd_bindings:
        argv.extend(["--cmd", binding])
    argv.append(str(resolved_plan_path))

    proc = subprocess.run(
        argv,
        cwd=str(resolved_root),
        capture_output=True,
        text=True,
        check=False,
    )
    receipt_meta = _read_receipt(resolved_receipt)
    return {
        "schema": REPORT_SCHEMA,
        "grantsAuthority": False,
        "returncode": proc.returncode,
        "planPath": str(resolved_plan_path),
        "planHash": plan.get("plan_hash"),
        "receiptPath": str(resolved_receipt),
        "receiptVerified": receipt_meta["verified"],
        "receiptStatus": receipt_meta["status"],
        "runId": receipt_meta["run_id"],
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def _cmd_list(args: argparse.Namespace) -> int:
    payload = {
        "schema": LIST_SCHEMA,
        "grantsAuthority": False,
        "runbooks": list(RUNBOOKS),
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for name in RUNBOOKS:
            print(name)
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    try:
        plan = build_runbook(
            args.runbook,
            root=Path(args.root),
            ticket=args.ticket,
            deliverable=args.deliverable,
            mode=args.mode,
            kind=args.kind,
            document_id=args.document_id,
            receipt=args.receipt,
            standard=args.standard,
            profile=args.profile,
            apply=args.apply,
        )
        if args.output:
            _write_json_safe(Path(args.output), plan)
    except CotutorialBridgeError as error:
        if args.json:
            print(json.dumps({"schema": REPORT_SCHEMA, "grantsAuthority": False, "error": str(error)}, indent=2))
        else:
            print(f"wellman cotutorial: {error}", file=sys.stderr)
        return 2

    if args.json or not args.output:
        print(json.dumps(plan, indent=2))
    else:
        print(f"Wrote {args.output} (plan_hash={plan['plan_hash']})")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        report = run_cotutorial_plan(
            root=Path(args.root),
            runbook=args.runbook,
            plan_file=Path(args.plan) if args.plan else None,
            plan_out=Path(args.plan_out) if args.plan_out else None,
            receipt_out=Path(args.receipt_out) if args.receipt_out else None,
            ticket=args.ticket,
            deliverable=args.deliverable,
            mode=args.mode,
            kind=args.kind,
            document_id=args.document_id,
            receipt=args.receipt,
            standard=args.standard,
            profile=args.profile,
            apply=args.apply,
            yes=args.yes,
            dry_run=args.dry_run,
            raw_cmds=args.cmd or (),
            cotutorial_bin=args.cotutorial_bin,
            command_timeout=args.command_timeout,
        )
    except CotutorialBridgeError as error:
        if args.json:
            print(json.dumps({"schema": REPORT_SCHEMA, "grantsAuthority": False, "error": str(error)}, indent=2))
        else:
            print(f"wellman cotutorial: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        if report.get("error"):
            print(f"wellman cotutorial: {report['error']}", file=sys.stderr)
        if report.get("stdout"):
            print(report["stdout"], end="" if report["stdout"].endswith("\n") else "\n")
        if report.get("stderr"):
            print(report["stderr"], end="" if report["stderr"].endswith("\n") else "\n", file=sys.stderr)
        print(
            f"receiptVerified={report['receiptVerified']} status={report['receiptStatus']} "
            f"receipt={report['receiptPath']}"
        )
    return int(report["returncode"])


def _add_runbook_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", "-r", default=".", help="Target repository or workspace root path")
    parser.add_argument("--ticket", help="Ticket id (e.g. ticket-566) for worktree-retire")
    parser.add_argument("--deliverable", help="Repository-relative document path for docs-deliverable")
    parser.add_argument(
        "--mode",
        choices=["prepare", "complete", "both"],
        default="prepare",
        help="Docs step mode for docs-deliverable (default: prepare)",
    )
    parser.add_argument("--kind", help="Optional document kind for docs-deliverable")
    parser.add_argument("--id", dest="document_id", help="Optional document id for docs-deliverable")
    parser.add_argument("--receipt", help="Optional .subactor/receipts/ output path for docs prepare")
    parser.add_argument("--standard", help="Optional standard filter for fleet-check / fleet-adopt")
    parser.add_argument("--profile", help="Optional governance profile for fleet-adopt")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Generate mutating write steps instead of read-only preview steps",
    )


def add_parser(subparsers: Any) -> None:
    """Register `wellman cotutorial` subcommands (`list`, `plan`, `run`)."""
    parser = subparsers.add_parser(
        "cotutorial",
        help="Emit and run standard governance cotutorial.tutorial/v1 runbooks with receipts",
    )
    commands = parser.add_subparsers(dest="cotutorial_command", required=True)

    p_list = commands.add_parser("list", help="List supported governance CoTutorial runbooks")
    p_list.add_argument("--json", action="store_true", help="Output runbooks as JSON")
    p_list.set_defaults(func=_cmd_list)

    p_plan = commands.add_parser("plan", help="Emit a read-only cotutorial.tutorial/v1 runbook")
    p_plan.add_argument("runbook", choices=RUNBOOKS, help="Governance runbook template")
    _add_runbook_args(p_plan)
    p_plan.add_argument("--output", "-o", help="Write the generated tutorial plan to this file")
    p_plan.add_argument("--json", action="store_true", help="Output tutorial plan JSON")
    p_plan.set_defaults(func=_cmd_plan)

    p_run = commands.add_parser(
        "run",
        help="Run a CoTutorial runbook with fail-closed mutation gates and receipt verification",
    )
    p_run.add_argument("runbook", nargs="?", choices=RUNBOOKS, help="Governance runbook template")
    p_run.add_argument("--plan", help="Existing cotutorial.tutorial/v1 JSON plan file")
    p_run.add_argument("--plan-out", help="Write generated tutorial plan to this path")
    _add_runbook_args(p_run)
    p_run.add_argument("--yes", action="store_true", help="Authorize mutating machine steps")
    p_run.add_argument("--dry-run", action="store_true", help="Validate and preview without mutating")
    p_run.add_argument(
        "--cmd",
        action="append",
        default=[],
        help="Explicit STEP_ID=COMMAND allowlist for mutating steps (repeatable)",
    )
    p_run.add_argument("--receipt-out", help="Path for cotutorial.run-receipt/v1 output")
    p_run.add_argument("--cotutorial-bin", help="Explicit cotutorial executable path")
    p_run.add_argument(
        "--command-timeout",
        type=int,
        default=None,
        help="Optional per-command timeout in seconds forwarded to cotutorial run",
    )
    p_run.add_argument("--json", action="store_true", help="Output execution report as JSON")
    p_run.set_defaults(func=_cmd_run)
