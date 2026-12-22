"""Deterministic read-only checks for GOV-WORKTREE-TOOLING-005.

Enforces the worktree tooling and hook hygiene clauses proposed in
wellmanifest/wellman#182 (derived from wellmanifest/worktrees#38):

1. Installed hooks (and ``<primary>/scripts/*`` invoked by them) must not embed
   a worktree path (``.worktrees/ticket-NNN--slug/``).
2. Installed hooks outside the verified ``.governance/manifest.lock.json``
   managed set must carry a versioned installer marker
   (``# <tool>-installer: vN``).
3. Dirty registered linked worktrees must have a matching recovery artifact
   under ``<primary>/.subactor/recovery/`` (WARNING when <= 30 days old,
   ERROR when older than 30 days).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import List, Optional, Tuple

from wellman.validator import Finding

FINDING_CODE = "GOV-WORKTREE-TOOLING-005"

_EMBEDDED_WORKTREE_RE = re.compile(r"\.worktrees/ticket-[0-9]+--[^/\s\"']+/")
_INSTALLER_MARKER_RE = re.compile(
    r"^#\s*[a-zA-Z0-9][a-zA-Z0-9._-]*-installer:\s*v[0-9]+\b",
    re.MULTILINE,
)
_SCRIPT_REF_RE = re.compile(r"(?<![a-zA-Z0-9_.-])scripts/([a-zA-Z0-9._-]+)")
_WORKTREE_SLUG_RE = re.compile(r"^ticket-([0-9]+)--(.+)$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_IGNORED_HOOK_SUFFIXES = (
    ".sample",
    ".previous",
    ".bak",
    ".disabled",
    ".orig",
    ".old",
)
_MAX_HOOK_BYTES = 1024 * 1024
_MAX_RECOVERY_DEPTH = 3
_MAX_RECOVERY_ENTRIES = 10_000
_STALE_WORKTREE_SECONDS = 30 * 86400


def _git_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def _run_git(root: Path, *args: str, timeout: int = 5) -> Optional[subprocess.CompletedProcess[str]]:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            env=_git_env(),
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def _single_line(result: Optional[subprocess.CompletedProcess[str]]) -> Optional[str]:
    if result is None or result.returncode != 0:
        return None
    raw = result.stdout.strip()
    if not raw or "\n" in raw or "\r" in raw:
        return None
    return raw


def _resolve_git_layout(root: Path) -> Optional[Tuple[Path, Path]]:
    """Return ``(primary_root, hooks_dir)`` or ``None`` if not observable."""
    common_raw = _single_line(
        _run_git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    )
    if common_raw is None:
        return None
    common_dir = Path(common_raw)
    if not common_dir.is_dir():
        return None
    primary = common_dir.parent if common_dir.name == ".git" else root.resolve()

    hooks_raw = _single_line(_run_git(root, "config", "--get", "core.hooksPath"))
    if hooks_raw is None:
        hooks_dir = common_dir / "hooks"
    else:
        hooks_path = Path(hooks_raw)
        if hooks_path.is_absolute():
            hooks_dir = hooks_path
        elif hooks_raw.startswith(".git/"):
            hooks_dir = common_dir / hooks_raw[len(".git/") :]
        else:
            hooks_dir = primary / hooks_path
    return primary, hooks_dir


def _locked_managed_paths(primary: Path) -> dict[str, str]:
    lock_path = primary / ".governance" / "manifest.lock.json"
    if not lock_path.is_file() or lock_path.is_symlink():
        return {}
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return {}
    managed = data.get("managedFiles") if isinstance(data, dict) else None
    if not isinstance(managed, dict):
        return {}
    return {
        key: value
        for key, value in managed.items()
        if isinstance(key, str) and isinstance(value, str) and _HEX64_RE.fullmatch(value)
    }


def _is_verified_managed_file(path: Path, primary: Path, managed: dict[str, str]) -> bool:
    if not managed or path.is_symlink() or not path.is_file():
        return False
    try:
        rel = path.resolve().relative_to(primary.resolve()).as_posix()
    except (OSError, ValueError):
        return False
    expected = managed.get(rel)
    if expected is None:
        return False
    try:
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return False
    return actual == expected


def _iter_active_hooks(hooks_dir: Path) -> List[Path]:
    if not hooks_dir.is_dir() or hooks_dir.is_symlink():
        return []
    hooks: List[Path] = []
    try:
        entries = sorted(hooks_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    for entry in entries:
        if entry.is_symlink() or not entry.is_file():
            continue
        if entry.name.startswith(".") or entry.name.endswith(_IGNORED_HOOK_SUFFIXES):
            continue
        try:
            if entry.stat().st_size > _MAX_HOOK_BYTES:
                continue
        except OSError:
            continue
        hooks.append(entry)
    return hooks


def _read_text_safe(path: Path) -> Optional[str]:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        if path.stat().st_size > _MAX_HOOK_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _find_embedded_worktree_path(text: str) -> Optional[str]:
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        match = _EMBEDDED_WORKTREE_RE.search(line)
        if match:
            return match.group(0)
    return None


def _referenced_scripts(primary: Path, hook_text: str) -> List[Path]:
    scripts_dir = primary / "scripts"
    if not scripts_dir.is_dir() or scripts_dir.is_symlink():
        return []
    found: List[Path] = []
    for name in sorted(set(_SCRIPT_REF_RE.findall(hook_text))):
        if name in {".", ".."} or "/" in name or "\\" in name:
            continue
        candidate = scripts_dir / name
        if candidate.is_file() and not candidate.is_symlink():
            found.append(candidate)
    return found


def _display_path(path: Path, primary: Path) -> str:
    try:
        return path.resolve().relative_to(primary.resolve()).as_posix()
    except (OSError, ValueError):
        return str(path)


def _linked_worktree_paths(primary: Path) -> List[Path]:
    result = _run_git(primary, "worktree", "list", "--porcelain")
    if result is None or result.returncode != 0:
        return []
    try:
        primary_resolved = primary.resolve()
    except OSError:
        primary_resolved = primary
    paths: List[Path] = []
    for line in result.stdout.splitlines():
        if not line.startswith("worktree "):
            continue
        wt = Path(line[len("worktree ") :].strip())
        try:
            if wt.resolve() == primary_resolved:
                continue
        except OSError:
            pass
        if wt.is_dir() and not wt.is_symlink():
            paths.append(wt)
    return paths


def _collect_recovery_names(primary: Path) -> List[str]:
    recovery_dir = primary / ".subactor" / "recovery"
    if not recovery_dir.is_dir() or recovery_dir.is_symlink():
        return []
    names: List[str] = []
    base_depth = len(recovery_dir.parts)
    try:
        for dirpath, dirnames, filenames in os.walk(recovery_dir, followlinks=False):
            current = Path(dirpath)
            depth = len(current.parts) - base_depth
            if depth >= _MAX_RECOVERY_DEPTH:
                dirnames[:] = []
            else:
                dirnames.sort()
            for entry in dirnames:
                names.append(entry)
                if len(names) >= _MAX_RECOVERY_ENTRIES:
                    return names
            for entry in sorted(filenames):
                names.append(entry)
                if len(names) >= _MAX_RECOVERY_ENTRIES:
                    return names
    except OSError:
        return names
    return names


def _has_recovery_artifact(wt_name: str, recovery_names: List[str]) -> bool:
    if not recovery_names:
        return False
    slug_match = _WORKTREE_SLUG_RE.fullmatch(wt_name)
    prefix_re: Optional[re.Pattern[str]] = None
    slug_re: Optional[re.Pattern[str]] = None
    if slug_match:
        prefix = f"ticket-{slug_match.group(1)}"
        prefix_re = re.compile(rf"(?<![0-9A-Za-z]){re.escape(prefix)}(?![0-9])")
        slug = slug_match.group(2)
        if len(slug) >= 4:
            slug_re = re.compile(rf"(?<![0-9A-Za-z]){re.escape(slug)}(?![0-9A-Za-z])")
    for name in recovery_names:
        if wt_name in name:
            return True
        if prefix_re is not None and prefix_re.search(name):
            return True
        if slug_re is not None and slug_re.search(name):
            return True
    return False


def _worktree_age_seconds(wt_path: Path, now: float) -> Optional[float]:
    raw_ts = _single_line(_run_git(wt_path, "log", "-1", "--format=%ct"))
    if raw_ts is not None and raw_ts.isdigit():
        return max(0.0, now - float(int(raw_ts)))
    try:
        return max(0.0, now - wt_path.stat().st_mtime)
    except OSError:
        return None


def check_worktree_tooling(root: Path, *, now: Optional[float] = None) -> List[Finding]:
    """Run deterministic GOV-WORKTREE-TOOLING-005 checks on a Git repository."""
    layout = _resolve_git_layout(root)
    if layout is None:
        return []
    primary, hooks_dir = layout
    findings: List[Finding] = []
    managed = _locked_managed_paths(primary)
    inspected_scripts: set[Path] = set()

    for hook in _iter_active_hooks(hooks_dir):
        text = _read_text_safe(hook)
        if text is None:
            continue
        hook_display = _display_path(hook, primary)
        embedded = _find_embedded_worktree_path(text)
        if embedded is not None:
            findings.append(
                Finding(
                    code=FINDING_CODE,
                    message=f"hook embeds a worktree path; resolve at invocation time ({embedded}).",
                    severity="ERROR",
                    path=hook_display,
                    remediation=(
                        "Resolve targets at invocation time via "
                        "`git rev-parse --path-format=absolute --git-common-dir` or `--show-toplevel`."
                    ),
                )
            )
        if not _is_verified_managed_file(hook, primary, managed) and not _INSTALLER_MARKER_RE.search(text):
            findings.append(
                Finding(
                    code=FINDING_CODE,
                    message=(
                        f"Installed hook '{hook.name}' lacks a versioned installer marker "
                        "(# <tool>-installer: vN)."
                    ),
                    severity="ERROR",
                    path=hook_display,
                    remediation=(
                        "Add a versioned installer marker (for example '# quality-gate-installer: v2') "
                        "and preserve existing foreign hooks as '<hook>.previous'."
                    ),
                )
            )
        for script in _referenced_scripts(primary, text):
            if script in inspected_scripts:
                continue
            inspected_scripts.add(script)
            script_text = _read_text_safe(script)
            if script_text is None:
                continue
            script_embedded = _find_embedded_worktree_path(script_text)
            if script_embedded is not None:
                findings.append(
                    Finding(
                        code=FINDING_CODE,
                        message=(
                            f"hook embeds a worktree path; resolve at invocation time "
                            f"({script_embedded})."
                        ),
                        severity="ERROR",
                        path=_display_path(script, primary),
                        remediation=(
                            "Resolve targets at invocation time via "
                            "`git rev-parse --path-format=absolute --git-common-dir` or `--show-toplevel`."
                        ),
                    )
                )

    linked_worktrees = _linked_worktree_paths(primary)
    if linked_worktrees:
        current_time = time.time() if now is None else now
        recovery_names: Optional[List[str]] = None
        for wt_path in linked_worktrees:
            status = _run_git(wt_path, "status", "--porcelain")
            if status is None or status.returncode != 0 or not status.stdout.strip():
                continue
            if recovery_names is None:
                recovery_names = _collect_recovery_names(primary)
            if _has_recovery_artifact(wt_path.name, recovery_names):
                continue
            age = _worktree_age_seconds(wt_path, current_time)
            is_stale = age is not None and age > _STALE_WORKTREE_SECONDS
            severity = "ERROR" if is_stale else "WARNING"
            age_note = f" (age: {int(age // 86400)}d)" if age is not None else ""
            findings.append(
                Finding(
                    code=FINDING_CODE,
                    message=(
                        f"Registered worktree '{wt_path.name}' has dirty state and no recovery "
                        f"artifact under .subactor/recovery/{age_note}."
                    ),
                    severity=severity,
                    path=_display_path(wt_path, primary),
                    remediation=(
                        "Persist `git diff HEAD` and an untracked file inventory under "
                        "`.subactor/recovery/` before removing or abandoning a dirty worktree."
                    ),
                )
            )

    return findings
