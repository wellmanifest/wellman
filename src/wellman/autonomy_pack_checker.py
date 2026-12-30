"""Run the pinned ``wellmanifest/autonomy`` checker. Autonomy owns every rule."""

from __future__ import annotations

import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from wellman.report_pack_checker import _git, standard_checkout, unpack_standard
from wellman.validator import Finding

# wellmanifest/autonomy#57, #60, #62 and #64: closed intake fields, missingInputs, consent,
# placeholder criteria and draftPlanAllowed. semcod/planfile must pin the same revision.
AUTONOMY_STANDARD_REVISION = "6655b4b352ed33dd2aeb5c9bdbb6379b38fbb067"
SOURCE_ENVIRONMENT = "WELLMAN_AUTONOMY_ROOT"
AUTONOMY_MANIFEST_CANDIDATES = (
    ".governance/autonomy.json",
    ".governance/autonomy-manifest.json",
    "autonomy.json",
    "autonomy.manifest.json",
)
AUTONOMY_INTAKE_SCHEMAS = frozenset({
    "wellmanifest.autonomy/autonomous-ticket-intake/v1",
    "wellmanifest.autonomy/ticket-intake/v1",
})
_TIMEOUT = 60


def _read_json_schema(path: Path) -> Optional[str]:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    schema = value.get("schema") if isinstance(value, dict) else None
    return schema if isinstance(schema, str) else None


def find_autonomy_manifests(root: Path) -> List[Path]:
    """Return declared autonomy manifest files under root, skipping symlinks."""
    found: List[Path] = []
    for rel in AUTONOMY_MANIFEST_CANDIDATES:
        candidate = root / rel
        if not candidate.is_symlink() and candidate.is_file():
            found.append(candidate)
    return found


def find_autonomy_intake_files(root: Path) -> List[Path]:
    """Return JSON files declaring an autonomy ticket intake schema."""
    candidates: List[Path] = []
    try:
        raw_out = _git(root, "ls-files", "-z", "--", "*.json")
        raw = raw_out.decode("utf-8") if isinstance(raw_out, bytes) else str(raw_out)
        candidates = [root / name for name in raw.split("\0") if name]
    except (OSError, subprocess.SubprocessError, UnicodeError):
        for pattern in (".governance/*.json", "project/**/*.json"):
            candidates.extend(sorted(root.glob(pattern)))
    found: List[Path] = []
    for candidate in candidates:
        if _read_json_schema(candidate) in AUTONOMY_INTAKE_SCHEMAS:
            found.append(candidate)
    return found


def _not_run(reason: str, path: str = ".governance") -> List[Finding]:
    return [Finding(
        code="GOV-AUTONOMY-NOT-RUN",
        message=f"NOT_RUN: the autonomy contract check did not run: {reason}",
        severity="WARNING",
        path=path,
        remediation=(
            f"Provide wellmanifest/autonomy with commit {AUTONOMY_STANDARD_REVISION} next to this "
            f"workspace or in {SOURCE_ENVIRONMENT}."
        ),
    )]


def _parse_json_lines(stdout: str) -> List[dict[str, Any]]:
    decisions: List[dict[str, Any]] = []
    for line in stdout.splitlines():
        text = line.strip()
        if not text:
            continue
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("autonomy intake output line is not a JSON object")
        decisions.append(parsed)
    return decisions


def validate_autonomous_ticket_intake(
    paths: Sequence[Path],
    *,
    root: Optional[Path] = None,
    at: Optional[str] = None,
) -> Tuple[int, dict[str, Any]]:
    """Validate autonomous coding ticket files via the pinned autonomy checker."""
    resolve_root = (root or Path.cwd()).resolve()
    source = standard_checkout(resolve_root, "autonomy", AUTONOMY_STANDARD_REVISION, SOURCE_ENVIRONMENT)
    if source is None:
        return 2, {
            "schema": "wellman.autonomy-intake/v1",
            "standard": "wellmanifest/autonomy",
            "standardRevision": AUTONOMY_STANDARD_REVISION,
            "grantsAuthority": False,
            "admitted": False,
            "status": "NOT_RUN",
            "error": (
                f"Pinned wellmanifest/autonomy commit {AUTONOMY_STANDARD_REVISION} is unavailable; "
                f"provide it beside this workspace or in {SOURCE_ENVIRONMENT}."
            ),
            "decisions": [],
        }

    resolved_paths = [
        (p if p.is_absolute() else (resolve_root / p)) for p in paths
    ]
    cmd = [
        sys.executable,
        "-B",
        str("PLACEHOLDER"),
        "intake",
        *[str(p) for p in resolved_paths],
        "--format",
        "json",
    ]
    if at is not None:
        cmd.extend(["--at", at])
    with tempfile.TemporaryDirectory(prefix="wellman-autonomy-") as folder:
        try:
            unpack_standard(source, AUTONOMY_STANDARD_REVISION, folder, "src", "schemas", "profiles")
            checker = Path(folder) / "src" / "autonomy_check.py"
            cmd[2] = str(checker)
            done = subprocess.run(
                cmd,
                capture_output=True, text=True, timeout=_TIMEOUT, check=False,
            )
            if done.returncode not in (0, 1):
                detail = done.stderr.strip() or f"Pinned autonomy intake checker failed with exit code {done.returncode}"
                return 2, {
                    "schema": "wellman.autonomy-intake/v1",
                    "standard": "wellmanifest/autonomy",
                    "standardRevision": AUTONOMY_STANDARD_REVISION,
                    "grantsAuthority": False,
                    "admitted": False,
                    "status": "NOT_RUN",
                    "error": detail,
                    "decisions": [],
                }
            decisions = _parse_json_lines(done.stdout)
        except (OSError, subprocess.SubprocessError, tarfile.TarError, ValueError) as exc:
            return 2, {
                "schema": "wellman.autonomy-intake/v1",
                "standard": "wellmanifest/autonomy",
                "standardRevision": AUTONOMY_STANDARD_REVISION,
                "grantsAuthority": False,
                "admitted": False,
                "status": "NOT_RUN",
                "error": f"Pinned autonomy intake checker failed to run: {exc}",
                "decisions": [],
            }

    admitted = bool(decisions) and all(d.get("admitted") is True for d in decisions) and done.returncode == 0
    payload: dict[str, Any] = {
        "schema": "wellman.autonomy-intake/v1",
        "standard": "wellmanifest/autonomy",
        "standardRevision": AUTONOMY_STANDARD_REVISION,
        "grantsAuthority": False,
        "admitted": admitted,
        "decisions": decisions,
    }
    if at is not None:
        payload["evaluatedAt"] = at
    return (0 if admitted else 1), payload


def _relative_label(root: Path, target: Path) -> str:
    try:
        return target.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return target.name


def check_autonomy_pack(root: Path, *, required: bool = False) -> List[Finding]:
    """Validate declared autonomy manifests and intake documents. Never passes silently."""
    manifests = find_autonomy_manifests(root)
    intake_files = find_autonomy_intake_files(root)
    if not required and not manifests and not intake_files:
        return []

    source = standard_checkout(root, "autonomy", AUTONOMY_STANDARD_REVISION, SOURCE_ENVIRONMENT)
    if source is None:
        return _not_run("the pinned Autonomy standard is not available.")

    findings: List[Finding] = []
    with tempfile.TemporaryDirectory(prefix="wellman-autonomy-") as folder:
        try:
            unpack_standard(source, AUTONOMY_STANDARD_REVISION, folder, "src", "schemas", "profiles")
        except (OSError, subprocess.SubprocessError, tarfile.TarError):
            return _not_run("the pinned Autonomy standard could not be unpacked.")
        checker = Path(folder) / "src" / "autonomy_check.py"

        for manifest in manifests:
            rel = _relative_label(root, manifest)
            try:
                done = subprocess.run(
                    [sys.executable, "-B", str(checker), "validate", str(manifest), "--format", "json"],
                    capture_output=True, text=True, timeout=_TIMEOUT, check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                findings.extend(_not_run(f"manifest validation failed to execute ({exc})", path=rel))
                continue
            if done.returncode != 0:
                message = (done.stdout or done.stderr).strip() or "autonomy manifest validation failed"
                try:
                    parsed = json.loads(done.stdout)
                    if isinstance(parsed, list) and parsed:
                        for item in parsed:
                            code = item.get("code", "AUTONOMY")
                            msg = item.get("message", message)
                            findings.append(Finding(
                                code="GOV-AUTONOMY-CONFORMANCE",
                                message=f"{code}: {msg}",
                                severity="ERROR",
                                path=rel,
                                remediation="Correct the autonomy manifest to match schemas/autonomy-manifest.schema.json.",
                            ))
                        continue
                except ValueError:
                    pass
                findings.append(Finding(
                    code="GOV-AUTONOMY-CONFORMANCE",
                    message=message[:400],
                    severity="ERROR",
                    path=rel,
                    remediation="Correct the autonomy manifest to match schemas/autonomy-manifest.schema.json.",
                ))

        for intake_file in intake_files:
            rel = _relative_label(root, intake_file)
            try:
                done = subprocess.run(
                    [sys.executable, "-B", str(checker), "intake", str(intake_file), "--format", "json"],
                    capture_output=True, text=True, timeout=_TIMEOUT, check=False,
                )
                decisions = _parse_json_lines(done.stdout)
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                findings.extend(_not_run(f"intake validation failed to execute ({exc})", path=rel))
                continue
            if not decisions:
                findings.extend(_not_run("intake checker emitted no decision payload", path=rel))
                continue
            for decision in decisions:
                if decision.get("admitted") is True:
                    continue
                verdict = decision.get("decision", "rejected")
                reasons = ", ".join(str(r) for r in decision.get("reasons", []))
                missing = ", ".join(str(m) for m in decision.get("missingFields", []))
                detail = f"{verdict}"
                if reasons:
                    detail += f" [{reasons}]"
                if missing:
                    detail += f" missing: {missing}"
                findings.append(Finding(
                    code="GOV-AUTONOMY-INTAKE",
                    message=f"Autonomous coding ticket failed admission: {detail}",
                    severity="ERROR",
                    path=rel,
                    remediation="Complete or fix the reported fields while keeping the same ticketId.",
                ))

        if required and not manifests and not intake_files:
            try:
                done = subprocess.run(
                    [sys.executable, "-B", str(checker), "self-test"],
                    capture_output=True, text=True, timeout=_TIMEOUT, check=False,
                )
                if done.returncode != 0:
                    findings.extend(_not_run("pinned autonomy checker self-test exited non-zero."))
            except (OSError, subprocess.SubprocessError) as exc:
                findings.extend(_not_run(f"pinned autonomy checker self-test failed ({exc})."))

    return findings
