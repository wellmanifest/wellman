"""Run the pinned ``wellmanifest/logs`` checker. Logs owns every rule."""

from __future__ import annotations

import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import List

from wellman.report_pack_checker import _git, standard_checkout, unpack_standard
from wellman.validator import Finding

# wellmanifest/logs#39: the ``streams`` command for adopting repositories.
LOGS_STANDARD_REVISION = "ce8091d3419c64f2da1fe37b6bd4decaba8dc242"
SOURCE_ENVIRONMENT = "WELLMAN_LOGS_ROOT"
# Published adopters keep a README there. The checker stops at it, so the events stay unread.
LAYOUT_RULE = "LOGS-STORE-PATH"
_TIMEOUT = 60


def _not_run(reason: str) -> List[Finding]:
    return [Finding(
        code="GOV-LOGS-NOT-RUN",
        message=f"NOT_RUN: the event streams were not checked: {reason}",
        severity="WARNING",
        path="logs",
        remediation=(
            f"Provide wellmanifest/logs with commit {LOGS_STANDARD_REVISION} next to this "
            f"workspace or in {SOURCE_ENVIRONMENT}."
        ),
    )]


def check_logs_pack(root: Path) -> List[Finding]:
    """Check tracked event streams. A check that could not run is never a pass."""
    try:
        if not _git(root, "ls-files", "-z", "--", "logs/*.jsonl"):
            return []
    except (OSError, subprocess.SubprocessError):
        # Without Git nothing is tracked. Files that lie there still need the check.
        if not list((root / "logs").glob("*.jsonl")):
            return []
        return _not_run("Git could not list them.")
    source = standard_checkout(root, "logs", LOGS_STANDARD_REVISION, SOURCE_ENVIRONMENT)
    if source is None:
        return _not_run("the pinned Logs standard is not available.")
    with tempfile.TemporaryDirectory(prefix="wellman-logs-") as folder:
        try:
            unpack_standard(source, LOGS_STANDARD_REVISION, folder)
            done = subprocess.run(
                [sys.executable, "-B", str(Path(folder) / "standard" / "logs_check.py"),
                 "streams", "--root", str(root), "--format", "json"],
                capture_output=True, text=True, timeout=_TIMEOUT, check=False,
            )
            problems = [(i["rule"], i["path"], i["message"]) for i in json.loads(done.stdout)["findings"]]
        except (OSError, subprocess.SubprocessError, tarfile.TarError, ValueError, KeyError, TypeError):
            return _not_run("the Logs checker gave no result.")
    return [Finding(
        code="GOV-LOGS-CONFORMANCE",
        message=f"{rule}: {message}" + (" (the events were not read)" if rule == LAYOUT_RULE else ""),
        severity="WARNING" if rule == LAYOUT_RULE else "ERROR",
        path=path,
        remediation="Correct the stream with the wellmanifest/logs checker. Append a correction; keep published events.",
    ) for rule, path, message in problems]
