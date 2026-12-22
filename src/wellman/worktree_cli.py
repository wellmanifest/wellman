"""Thin fail-closed CLI bridge wrapping pinned new-project worktree lifecycle scripts.

Every subcommand delegates directly to the repository's pinned `.governance/`
(or `scripts/` in the `wellmanifest/new-project` hub) script via argv without
`shell=True`. It never duplicates or bypasses lease, controller, review, or
merge authority (`grantsAuthority: false`).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

from wellman.adoption import safe_path

REPORT_SCHEMA = "wellman.worktree-command-report/v1"

_TICKET_RE = re.compile(r"^ticket-[0-9]{3,}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_STATUS_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


class WorktreeBridgeError(ValueError):
    """Fail-closed validation or missing explicit confirmation error."""


def _safe_no_symlinks(path: Path) -> Path:
    try:
        return safe_path(path)
    except ValueError as error:
        raise WorktreeBridgeError(str(error)) from error


def _validate_token(value: str, label: str, pattern: "re.Pattern[str]" = _TOKEN_RE) -> str:
    if (
        not isinstance(value, str)
        or not value
        or ".." in value
        or any(ord(ch) < 32 for ch in value)
        or not pattern.fullmatch(value)
    ):
        raise WorktreeBridgeError(f"invalid {label}: {value!r}")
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
        raise WorktreeBridgeError(f"invalid repository-relative {label}: {value!r}")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise WorktreeBridgeError(f"invalid repository-relative {label}: {value!r}")
    return value


def resolve_lifecycle_script(root: Path, filename: str, *, project_subdir: bool = False) -> Path:
    """Resolve a pinned repository-owned lifecycle script without following symlinks."""
    resolved_root = _safe_no_symlinks(root)
    candidates: List[Path] = (
        [resolved_root / "project" / filename]
        if project_subdir
        else [resolved_root / ".governance" / filename, resolved_root / "scripts" / filename]
    )
    for candidate in candidates:
        checked = _safe_no_symlinks(candidate)
        if checked.is_file():
            return checked
    joined = ", ".join(str(path) for path in candidates)
    raise FileNotFoundError(f"required lifecycle script not found: {joined}")


def _emit_report(payload: Dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    if payload.get("error"):
        print(f"wellman worktree: {payload['error']}", file=sys.stderr)
        return
    if payload.get("dryRun"):
        print(f"DRY-RUN argv: {payload['argv']}")
        return
    if payload.get("stdout"):
        print(payload["stdout"], end="" if payload["stdout"].endswith("\n") else "\n")
    if payload.get("stderr"):
        print(payload["stderr"], end="" if payload["stderr"].endswith("\n") else "\n", file=sys.stderr)


def _execute(
    *,
    action: str,
    root: Path,
    argv: List[str],
    dry_run: bool,
    as_json: bool,
    runner: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
) -> int:
    if dry_run:
        _emit_report(
            {
                "schema": REPORT_SCHEMA,
                "action": action,
                "grantsAuthority": False,
                "dryRun": True,
                "returncode": 0,
                "root": str(root),
                "argv": argv,
                "stdout": "",
                "stderr": "",
            },
            as_json,
        )
        return 0
    run_fn = runner if runner is not None else subprocess.run
    proc = run_fn(argv, cwd=str(root), capture_output=True, text=True, check=False)
    _emit_report(
        {
            "schema": REPORT_SCHEMA,
            "action": action,
            "grantsAuthority": False,
            "dryRun": False,
            "returncode": proc.returncode,
            "root": str(root),
            "argv": argv,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        },
        as_json,
    )
    return int(proc.returncode)


def _error_response(action: str, message: str, code: int, as_json: bool) -> int:
    _emit_report(
        {
            "schema": REPORT_SCHEMA,
            "action": action,
            "grantsAuthority": False,
            "dryRun": False,
            "returncode": code,
            "error": message,
        },
        as_json,
    )
    return code


def build_allocate_argv(
    *,
    root: Path,
    workstream: str,
    title: str,
    agent: str,
    paths: Sequence[str] = (),
    kind: Optional[str] = None,
    priority: Optional[str] = None,
    origin: Optional[str] = None,
    writer_actor: Optional[str] = None,
    writer_session: Optional[str] = None,
    refresh_remote: bool = False,
) -> List[str]:
    """Build exact argv delegating to project/new-ticket.sh."""
    bash_bin = shutil.which("bash")
    if not bash_bin:
        raise FileNotFoundError("bash executable is required to invoke project/new-ticket.sh")
    script = resolve_lifecycle_script(root, "new-ticket.sh", project_subdir=True)
    if not title or any(ord(ch) < 32 for ch in title):
        raise WorktreeBridgeError("allocate requires a non-empty single-line --title")
    argv: List[str] = [
        bash_bin,
        str(script),
        "--workstream",
        _validate_token(workstream, "workstream"),
        "--title",
        title,
        "--agent",
        _validate_token(agent, "agent"),
    ]
    if refresh_remote:
        argv.append("--refresh-remote")
    if kind:
        argv.extend(["--kind", _validate_token(kind, "kind")])
    if priority:
        argv.extend(["--priority", _validate_token(priority, "priority")])
    if origin:
        argv.extend(["--origin", _validate_token(origin, "origin")])
    if writer_actor:
        argv.extend(["--writer-actor", _validate_token(writer_actor, "writer-actor")])
    if writer_session:
        argv.extend(["--writer-session", _validate_token(writer_session, "writer-session")])
    for raw_path in paths:
        argv.extend(["--path", _validate_relative_path(raw_path, "path")])
    return argv


def build_activity_argv(
    *,
    root: Path,
    ticket: str,
    active_status: str = "IN_PROGRESS",
) -> List[str]:
    """Build exact argv delegating to ticket_activity.py resolve."""
    resolved_root = _safe_no_symlinks(root)
    script = resolve_lifecycle_script(resolved_root, "ticket_activity.py")
    ticket_id = _validate_token(ticket, "ticket", _TICKET_RE)
    status = _validate_token(active_status, "active-status", _STATUS_RE)
    return [
        sys.executable,
        str(script),
        "--root",
        str(resolved_root),
        "resolve",
        "--ticket-dir",
        str(resolved_root / "project" / ticket_id),
        "--active-status",
        status,
    ]


def build_settle_argv(
    *,
    root: Path,
    ticket: Optional[str] = None,
    apply: bool = False,
) -> List[str]:
    """Build exact argv delegating to terminal_lease_release.py --settle-verified."""
    resolved_root = _safe_no_symlinks(root)
    script = resolve_lifecycle_script(resolved_root, "terminal_lease_release.py")
    argv: List[str] = [
        sys.executable,
        str(script),
        "--root",
        str(resolved_root),
        "--settle-verified",
    ]
    if ticket:
        argv.extend(["--ticket", _validate_token(ticket, "ticket", _TICKET_RE)])
    if apply:
        argv.append("--apply")
    return argv


def build_prune_argv(
    *,
    root: Path,
    target_branch: str = "main",
    apply: bool = False,
    as_json: bool = False,
) -> List[str]:
    """Build exact argv delegating to prune_merged_worktrees.py (dry-run by default)."""
    resolved_root = _safe_no_symlinks(root)
    script = resolve_lifecycle_script(resolved_root, "prune_merged_worktrees.py")
    argv: List[str] = [
        sys.executable,
        str(script),
        "--repo",
        str(resolved_root),
        "--target-branch",
        _validate_token(target_branch, "target-branch"),
    ]
    if not apply:
        argv.append("--dry-run")
    if as_json:
        argv.append("--json")
    return argv


def build_observe_argv(
    *,
    root: Path,
    output_format: str = "json",
    write_board: bool = False,
) -> List[str]:
    """Build exact argv delegating to idle_takeover.py observe (--no-write by default)."""
    if output_format not in ("json", "md"):
        raise WorktreeBridgeError(f"invalid observe format: {output_format!r}")
    resolved_root = _safe_no_symlinks(root)
    script = resolve_lifecycle_script(resolved_root, "idle_takeover.py")
    argv: List[str] = [
        sys.executable,
        str(script),
        "--root",
        str(resolved_root),
        "observe",
        "--format",
        output_format,
    ]
    if not write_board:
        argv.append("--no-write")
    return argv


def build_takeover_argv(
    *,
    root: Path,
    ticket: str,
    actor: str,
    session: str,
    yes: bool = False,
    dry_run: bool = False,
) -> List[str]:
    """Build exact argv delegating to idle_takeover.py takeover (requires --yes)."""
    if not yes and not dry_run:
        raise WorktreeBridgeError(
            "worktree takeover mutates lease ownership and requires explicit --yes (or --dry-run)"
        )
    resolved_root = _safe_no_symlinks(root)
    script = resolve_lifecycle_script(resolved_root, "idle_takeover.py")
    return [
        sys.executable,
        str(script),
        "--root",
        str(resolved_root),
        "takeover",
        "--ticket",
        _validate_token(ticket, "ticket", _TICKET_RE),
        "--actor",
        _validate_token(actor, "actor"),
        "--session",
        _validate_token(session, "session"),
    ]


def _run_handler(action: str, builder: Callable[[Path], List[str]], args: argparse.Namespace) -> int:
    try:
        root = _safe_no_symlinks(Path(args.root))
        argv = builder(root)
    except WorktreeBridgeError as error:
        return _error_response(action, str(error), 2, args.json)
    except FileNotFoundError as error:
        return _error_response(action, str(error), 127, args.json)
    return _execute(action=action, root=root, argv=argv, dry_run=args.dry_run, as_json=args.json)


def _cmd_allocate(args: argparse.Namespace) -> int:
    return _run_handler(
        "allocate",
        lambda root: build_allocate_argv(
            root=root,
            workstream=args.workstream,
            title=args.title,
            agent=args.agent,
            paths=args.path or (),
            kind=args.kind,
            priority=args.priority,
            origin=args.origin,
            writer_actor=args.writer_actor,
            writer_session=args.writer_session,
            refresh_remote=args.refresh_remote,
        ),
        args,
    )


def _cmd_activity(args: argparse.Namespace) -> int:
    return _run_handler(
        "activity",
        lambda root: build_activity_argv(
            root=root,
            ticket=args.ticket,
            active_status=args.active_status,
        ),
        args,
    )


def _cmd_settle(args: argparse.Namespace) -> int:
    return _run_handler(
        "settle",
        lambda root: build_settle_argv(root=root, ticket=args.ticket, apply=args.apply),
        args,
    )


def _cmd_prune(args: argparse.Namespace) -> int:
    return _run_handler(
        "prune",
        lambda root: build_prune_argv(
            root=root,
            target_branch=args.target_branch,
            apply=args.apply,
            as_json=args.json,
        ),
        args,
    )


def _cmd_observe(args: argparse.Namespace) -> int:
    return _run_handler(
        "observe",
        lambda root: build_observe_argv(
            root=root,
            output_format=args.format,
            write_board=args.write_board,
        ),
        args,
    )


def _cmd_takeover(args: argparse.Namespace) -> int:
    return _run_handler(
        "takeover",
        lambda root: build_takeover_argv(
            root=root,
            ticket=args.ticket,
            actor=args.actor,
            session=args.session,
            yes=args.yes,
            dry_run=args.dry_run,
        ),
        args,
    )


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", "-r", default=".", help="Target repository root path")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved argv without executing")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")


def add_parser(subparsers: Any) -> None:
    """Register `wellman worktree` lifecycle subcommands."""
    parser = subparsers.add_parser(
        "worktree",
        help="Delegate worktree lifecycle operations to pinned new-project scripts",
    )
    commands = parser.add_subparsers(dest="worktree_command", required=True)

    p_alloc = commands.add_parser("allocate", help="Allocate a governed ticket via project/new-ticket.sh")
    _add_common_args(p_alloc)
    p_alloc.add_argument("--workstream", "-w", required=True, help="Declared governance workstream")
    p_alloc.add_argument("--title", "-t", required=True, help="Ticket title")
    p_alloc.add_argument("--agent", "-a", required=True, help="Agent id")
    p_alloc.add_argument("--path", action="append", default=[], help="Owned repository-relative path (repeatable)")
    p_alloc.add_argument("--kind", "-k", help="Work classification kind")
    p_alloc.add_argument("--priority", "-p", help="Work classification priority")
    p_alloc.add_argument("--origin", "-o", help="Work classification origin")
    p_alloc.add_argument("--writer-actor", help="Explicit writer actor identity")
    p_alloc.add_argument("--writer-session", help="Explicit writer session identity")
    p_alloc.add_argument("--refresh-remote", action="store_true", help="Refresh origin before allocating")
    p_alloc.set_defaults(func=_cmd_allocate)

    p_activity = commands.add_parser("activity", help="Resolve ticket activity via ticket_activity.py")
    _add_common_args(p_activity)
    p_activity.add_argument("--ticket", required=True, help="Ticket id (e.g. ticket-210)")
    p_activity.add_argument("--active-status", default="IN_PROGRESS", help="Active projection status")
    p_activity.set_defaults(func=_cmd_activity)

    p_settle = commands.add_parser(
        "settle", help="Verify or settle merged ticket leases via terminal_lease_release.py"
    )
    _add_common_args(p_settle)
    p_settle.add_argument("--ticket", help="Optional single ticket id")
    p_settle.add_argument("--apply", action="store_true", help="Apply verified settlement (default: preview)")
    p_settle.set_defaults(func=_cmd_settle)

    p_prune = commands.add_parser(
        "prune", help="Preview or prune clean merged worktrees via prune_merged_worktrees.py"
    )
    _add_common_args(p_prune)
    p_prune.add_argument("--target-branch", default="main", help="Target branch for ancestry checks")
    p_prune.add_argument("--apply", action="store_true", help="Actually prune (default: --dry-run)")
    p_prune.set_defaults(func=_cmd_prune)

    p_observe = commands.add_parser("observe", help="Classify ticket leases via idle_takeover.py observe")
    _add_common_args(p_observe)
    p_observe.add_argument("--format", choices=["json", "md"], default="json", help="Board output format")
    p_observe.add_argument("--write-board", action="store_true", help="Rewrite autonomy board (default: --no-write)")
    p_observe.set_defaults(func=_cmd_observe)

    p_takeover = commands.add_parser("takeover", help="Take over an eligible idle ticket (requires --yes)")
    _add_common_args(p_takeover)
    p_takeover.add_argument("--ticket", required=True, help="Ticket id")
    p_takeover.add_argument("--actor", required=True, help="Taking-over actor identity")
    p_takeover.add_argument("--session", required=True, help="Taking-over session identity")
    p_takeover.add_argument("--yes", action="store_true", help="Explicitly confirm lease ownership takeover")
    p_takeover.set_defaults(func=_cmd_takeover)
