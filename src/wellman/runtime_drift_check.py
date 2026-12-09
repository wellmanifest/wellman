"""Runtime and deployment drift status for a governed repository.

A deployment descriptor names the release a repository publishes and the
runtime target that serves it.  When the descriptor stops describing the
repository, the runtime drift is invisible: the check reports that runtime
enforcement was never checked and the fleet keeps serving a stale release.
This rule observes the declared runtime against the repository and reports
the drift instead of skipping runtime enforcement.

The rule reads repository-local state and the local Git object store only.
It never contacts a fleet, never resolves a deployment target and grants no
publication authority.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from wellman.validator import Finding

REVISION_CODE = "GOV-RUNTIME-DRIFT-001"
VERSION_CODE = "GOV-RUNTIME-DRIFT-002"
DIGEST_CODE = "GOV-RUNTIME-DRIFT-003"

DEPLOYMENT_DESCRIPTOR = Path("deployment.json")
VERSION_CARRIER = Path("VERSION")
MAX_DOCUMENT_BYTES = 1_048_576

_PLACEHOLDER_DIGEST = "sha256:" + ("0" * 64)
_REVISION = re.compile(r"^[0-9a-f]{40}$")


def _git_environment() -> Dict[str, str]:
    """Run Git without inherited Git environment overrides."""
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def _read_descriptor(root: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Read the deployment descriptor; a problem description is never an exception."""
    path = root / DEPLOYMENT_DESCRIPTOR
    try:
        raw = path.read_bytes()
    except OSError:
        return None, None
    if len(raw) > MAX_DOCUMENT_BYTES:
        return None, "deployment.json exceeds the bounded document limit"
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        return None, f"deployment.json is not valid JSON ({error})"
    if not isinstance(document, dict):
        return None, "deployment.json is not a JSON object"
    return document, None


def _repository_version(root: Path) -> Optional[str]:
    """Read the repository's own release version carrier."""
    try:
        value = (root / VERSION_CARRIER).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None
    return value or None


def _revision_known(root: Path, revision: str) -> Optional[bool]:
    """Report whether the declared revision is a commit of this repository."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", f"{revision}^{{commit}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env=_git_environment(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.returncode == 0


def _drift_status(posture: Dict[str, Any]) -> str:
    """Classify the observed runtime posture without trusting any declaration."""
    revision = posture["source_revision"]
    version = posture["version"]
    if (revision["declared"] and revision["known_to_repository"] is False) or version["matches"] is False:
        return "drift_detected"
    if posture["artifact_digest"]["placeholder"] is True or posture["binding_digest"]["placeholder"] is True:
        return "unverifiable"
    return "verified"


def inspect_runtime_drift(root: Path) -> Dict[str, Any]:
    """Return the structured runtime and deployment drift posture."""
    descriptor, problem = _read_descriptor(root)
    posture: Dict[str, Any] = {
        "standard": "wellmanifest/deployment",
        "declared": descriptor is not None,
        "status": "not_declared",
        "source_revision": {"declared": None, "known_to_repository": None},
        "version": {"declared": None, "repository": None, "matches": None},
        "artifact_digest": {"declared": None, "placeholder": None},
        "binding_digest": {"declared": None, "placeholder": None},
        "findings": [],
    }
    if descriptor is None:
        if problem is not None:
            posture["status"] = "unreadable"
        return posture
    source = descriptor.get("source") if isinstance(descriptor.get("source"), dict) else {}
    target = descriptor.get("target") if isinstance(descriptor.get("target"), dict) else {}
    revision = source.get("revision")
    if isinstance(revision, str) and _REVISION.match(revision):
        posture["source_revision"] = {
            "declared": revision,
            "known_to_repository": _revision_known(root, revision),
        }
    declared_version = descriptor.get("version")
    repository_version = _repository_version(root)
    posture["version"] = {
        "declared": declared_version if isinstance(declared_version, str) else None,
        "repository": repository_version,
        "matches": (
            None
            if not isinstance(declared_version, str) or repository_version is None
            else declared_version == repository_version
        ),
    }
    for name, value in (("artifact_digest", source.get("artifactDigest")),
                        ("binding_digest", target.get("bindingDigest"))):
        posture[name] = {
            "declared": value if isinstance(value, str) else None,
            "placeholder": value == _PLACEHOLDER_DIGEST if isinstance(value, str) else None,
        }
    posture["status"] = _drift_status(posture)
    return posture


def check_runtime_drift(root: Path) -> List[Finding]:
    """Report the runtime and deployment drift a repository currently carries."""
    findings: List[Finding] = []
    descriptor, problem = _read_descriptor(root)
    if descriptor is None:
        if problem is not None:
            findings.append(Finding(
                code=REVISION_CODE,
                message=f"The deployment descriptor cannot be inspected: {problem}.",
                severity="ERROR",
                path=DEPLOYMENT_DESCRIPTOR.as_posix(),
                remediation="Repair deployment.json so the declared runtime can be compared with the repository.",
            ))
        return findings
    posture = inspect_runtime_drift(root)
    revision = posture["source_revision"]
    if revision["declared"] and revision["known_to_repository"] is False:
        findings.append(Finding(
            code=REVISION_CODE,
            message=(
                f"The deployment descriptor names source revision {revision['declared']}, "
                "which is not a commit of this repository; the declared runtime has drifted."
            ),
            severity="WARNING",
            path=DEPLOYMENT_DESCRIPTOR.as_posix(),
            remediation=(
                "Publish a deployment descriptor that names a revision of this repository, "
                "or withdraw the stale descriptor."
            ),
        ))
    version = posture["version"]
    if version["declared"] and version["repository"] and version["matches"] is False:
        findings.append(Finding(
            code=VERSION_CODE,
            message=(
                f"The deployment descriptor declares version {version['declared']} while the "
                f"repository version carrier declares {version['repository']}; the declared "
                "runtime no longer describes this build."
            ),
            severity="WARNING",
            path=DEPLOYMENT_DESCRIPTOR.as_posix(),
            remediation=(
                "Update the deployment descriptor together with the repository version carrier, "
                "or remove the stale descriptor."
            ),
        ))
    placeholders = [
        name for name in ("artifact_digest", "binding_digest")
        if posture[name]["placeholder"] is True
    ]
    if placeholders:
        findings.append(Finding(
            code=DIGEST_CODE,
            message=(
                "The deployment descriptor declares placeholder "
                f"{', '.join(placeholders)}; the runtime content and target binding cannot be "
                "verified from the repository."
            ),
            severity="WARNING",
            path=DEPLOYMENT_DESCRIPTOR.as_posix(),
            remediation=(
                "Publish the descriptor with the real artifact and binding digests, or record "
                "that the runtime is not content-verified."
            ),
        ))
    return findings
