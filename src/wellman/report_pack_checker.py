"""Run the pinned ``wellmanifest/report`` checker. Report owns every rule."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional

from wellman.validator import Finding

# wellmanifest/report#12: manifest v1 unchanged, manifest v2 added.
REPORT_STANDARD_REVISION = "59b03080f61b3f5fa05ea6f919ada33107f5578a"
REPORT_SCHEMAS = [
    "models/report-manifest.schema.json",
    "models/report-manifest.v2.schema.json",
    "models/acceptance.schema.json",
]
SOURCE_ENVIRONMENT = "WELLMAN_REPORT_ROOT"
MANIFEST_PREFIX = "wellmanifest.report/manifest/"
_TIMEOUT = 60


def _git(root: Path, *arguments: str) -> bytes:
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-C", str(root), *arguments],
        capture_output=True, check=True, timeout=_TIMEOUT, env=environment,
    ).stdout


def tracked_manifests(root: Path) -> Dict[str, str]:
    """Tracked report manifests and their schema. Other JSON files are ignored."""
    names = _git(root, "ls-files", "-z", "--", "*.report.json").decode("utf-8").split("\0")
    found = {}
    for name in filter(None, names):
        path = root / name
        if path.is_symlink():
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found[name] = "unreadable"
            continue
        schema = value.get("schema") if isinstance(value, dict) else None
        if isinstance(schema, str) and schema.startswith(MANIFEST_PREFIX):
            found[name] = schema
    return found


def standard_checkout(root: Path, name: str, revision: str, variable: str) -> Optional[Path]:
    """A local repository of the standard that contains the pinned commit."""
    configured = os.environ.get(variable, "").strip()
    places = [Path(configured)] if configured else [
        parent / "wellmanifest" / name for parent in root.resolve().parents
    ]
    for place in places:
        try:
            _git(place, "cat-file", "-e", revision + "^{commit}")
            return place
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def unpack_standard(source: Path, revision: str, folder: str, *paths: str) -> None:
    """Write the pinned files. Local changes in the source repository do not matter."""
    with tarfile.open(fileobj=io.BytesIO(_git(source, "archive", revision, *paths))) as bundle:
        bundle.extractall(folder, filter="data")


def _not_run(count: int, reason: str) -> List[Finding]:
    return [Finding(
        code="GOV-REPORT-NOT-RUN",
        message=f"NOT_RUN: {count} report manifest(s) were not checked: {reason}",
        severity="WARNING",
        path="docs",
        remediation=(
            f"Provide wellmanifest/report with commit {REPORT_STANDARD_REVISION} next to this "
            f"workspace or in {SOURCE_ENVIRONMENT}, and install jsonschema."
        ),
    )]


def check_report_pack(root: Path) -> List[Finding]:
    """Check each tracked manifest. A check that could not run is never a pass."""
    try:
        manifests = tracked_manifests(root)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return _not_run(0, "Git could not list the tracked reports.")
    if not manifests:
        return []
    source = standard_checkout(root, "report", REPORT_STANDARD_REVISION, SOURCE_ENVIRONMENT)
    if source is None:
        return _not_run(len(manifests), "the pinned Report standard is not available.")

    findings: List[Finding] = []
    with tempfile.TemporaryDirectory(prefix="wellman-report-") as folder:
        try:
            unpack_standard(source, REPORT_STANDARD_REVISION, folder, "operations", "models")
        except (OSError, subprocess.SubprocessError, tarfile.TarError):
            return _not_run(len(manifests), "the pinned Report standard could not be read.")

        def run(name: str) -> List[Finding]:
            command = [sys.executable, "-B", str(Path(folder) / "operations" / "conformance.py")]
            try:
                done = subprocess.run(
                    [*command, str(root / name), "--root", str(root)],
                    capture_output=True, text=True, timeout=_TIMEOUT, check=False,
                )
                items = json.loads(done.stdout)["findings"]
                problems = [(item["code"], item["message"]) for item in items]
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                return _not_run(1, f"the Report checker gave no result for {name}.")
            # Published v1 reports are history. They are shown, not blocked.
            severity = "WARNING" if manifests[name] == MANIFEST_PREFIX + "v1" else "ERROR"
            return [Finding(
                code="GOV-REPORT-CONFORMANCE",
                message=f"{code}: {message}",
                severity=severity,
                path=name,
                remediation="Correct the report with the wellmanifest/report checker; keep published history.",
            ) for code, message in problems]

        with ThreadPoolExecutor(max_workers=4) as pool:
            for result in pool.map(run, sorted(manifests)):
                findings.extend(result)
    return findings
