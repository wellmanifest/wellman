"""Planfile GitHub sync binding for GitHub-backed repositories.

A Planfile store without a GitHub integration is a silent local-only backlog:
tickets are completed in a local store and never reach the GitHub issue
tracker where the fleet reviews them.  This rule binds the declared Planfile
GitHub integration to the GitHub remote the repository actually publishes to
and requires completed tickets to be enqueued for synchronization.

The rule reads repository-local state and the local Git remote only.  It
never contacts GitHub, never writes a ticket and grants no authority.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from wellman.validator import Finding

BINDING_CODE = "GOV-PLANFILE-SYNC-001"
ENQUEUE_CODE = "GOV-PLANFILE-SYNC-002"

PLANFILE_DIRECTORY = Path(".planfile")
PLANFILE_CONFIG = Path(".planfile") / "config.yaml"
INTEGRATION_DOCUMENT_GLOB = "*.planfile.yaml"
MAX_DOCUMENT_BYTES = 1_048_576

_GITHUB_SLUG = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_URL = re.compile(
    r"^(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://(?:[^@/]*@)?(?P<host>[^/:]+)(?::[0-9]+)?/(?P<path>.+)$"
)
_SCP_LIKE = re.compile(r"^(?:[A-Za-z0-9._-]+@)?(?P<host>[A-Za-z0-9.-]+):(?P<path>[^/].*)$")


def _git_environment() -> Dict[str, str]:
    """Run Git without inherited Git environment overrides."""
    import os

    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def github_slug(remote_url: str) -> Optional[str]:
    """Return the OWNER/REPO slug of a GitHub remote, or None when it is not GitHub."""
    candidate = (remote_url or "").strip()
    if not candidate:
        return None
    url = _URL.match(candidate)
    if url is not None:
        host = url.group("host").lower()
        path = url.group("path")
    else:
        scp = _SCP_LIKE.match(candidate)
        if scp is None:
            return None
        host = scp.group("host").lower()
        path = scp.group("path")
    if host != "github.com":
        return None
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    parts = path.split("/")
    if len(parts) != 2:
        return None
    slug = f"{parts[0]}/{parts[1]}"
    return slug if _GITHUB_SLUG.match(slug) else None


def origin_slug(root: Path) -> Optional[str]:
    """Resolve the GitHub slug of the repository's own origin remote."""
    for arguments in (["remote", "get-url", "origin"], ["config", "--get", "remote.origin.url"]):
        try:
            result = subprocess.run(
                ["git", "-C", str(root), *arguments],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                env=_git_environment(),
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode == 0:
            slug = github_slug(result.stdout.strip())
            if slug:
                return slug
    return None


def _load_yaml(path: Path) -> Tuple[Optional[Any], Optional[str]]:
    """Read one bounded YAML document; a problem description is never an exception."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        return None, f"unreadable ({error})"
    if len(raw) > MAX_DOCUMENT_BYTES:
        return None, f"larger than the {MAX_DOCUMENT_BYTES} byte limit"
    try:
        import yaml  # type: ignore
    except ImportError:
        return None, "PyYAML is unavailable"
    try:
        return yaml.safe_load(raw.decode("utf-8")), None
    except (UnicodeError, yaml.YAMLError) as error:
        return None, f"invalid YAML ({error})"


def _github_binding(document: Any) -> Optional[Dict[str, Any]]:
    """Return the declared GitHub integration section of a Planfile document."""
    if not isinstance(document, dict):
        return None
    integrations = document.get("integrations")
    if not isinstance(integrations, dict):
        return None
    github = integrations.get("github")
    return github if isinstance(github, dict) else None


def integration_documents(root: Path) -> List[Tuple[str, Optional[Dict[str, Any]], Optional[str]]]:
    """Return the Planfile integration documents with their GitHub declarations."""
    documents: List[Tuple[str, Optional[Dict[str, Any]], Optional[str]]] = []
    directory = root / PLANFILE_DIRECTORY
    if not directory.is_dir():
        return documents
    for path in sorted(directory.glob(INTEGRATION_DOCUMENT_GLOB)):
        relative = path.relative_to(root).as_posix()
        document, problem = _load_yaml(path)
        if problem is not None:
            documents.append((relative, None, problem))
            continue
        documents.append((relative, _github_binding(document), None))
    return documents


def check_planfile_github_sync(root: Path) -> List[Finding]:
    """Bind a Planfile store to the GitHub remote it publishes to."""
    findings: List[Finding] = []
    if not (root / PLANFILE_CONFIG).is_file():
        return findings
    documents = integration_documents(root)
    bindings: List[Tuple[str, str, Dict[str, Any]]] = []
    unreadable = False
    for relative, github, problem in documents:
        if problem is not None:
            unreadable = True
            findings.append(Finding(
                code=BINDING_CODE,
                message=f"The Planfile integration document {relative} cannot be inspected: {problem}.",
                severity="ERROR",
                path=relative,
                remediation=(
                    "Repair the document or install PyYAML so the declared GitHub binding "
                    "can be verified against the repository's origin remote."
                ),
            ))
            continue
        if github is None:
            continue
        repo = github.get("repo")
        if isinstance(repo, str) and repo.strip():
            bindings.append((relative, repo.strip(), github))
    if unreadable:
        # The declared binding is unknown; the missing binding is not a second finding.
        return findings
    slug = origin_slug(root)
    if slug is None:
        # Without a GitHub origin there is no remote to bind against.
        return findings
    if not bindings:
        findings.append(Finding(
            code=BINDING_CODE,
            message=(
                f"The Planfile store has no GitHub integration bound to {slug}; "
                "completed tickets stay in a local-only store."
            ),
            severity="ERROR",
            path=PLANFILE_DIRECTORY.as_posix(),
            remediation=(
                f"Declare integrations.github.repo: {slug} in a .planfile/*.planfile.yaml "
                "document so completed tickets reach the reviewed issue tracker."
            ),
        ))
        return findings
    matching = [binding for binding in bindings if binding[1] == slug]
    if not matching:
        declared = ", ".join(sorted({binding[1] for binding in bindings}))
        findings.append(Finding(
            code=BINDING_CODE,
            message=(
                f"The Planfile GitHub integration binds {declared} but the origin remote "
                f"publishes to {slug}."
            ),
            severity="ERROR",
            path=bindings[0][0],
            remediation=f"Bind the Planfile GitHub integration to {slug} or publish to the bound repository.",
        ))
        return findings
    for relative, _repo, github in matching:
        sync = github.get("sync")
        enqueue = sync.get("enqueue_on_done") if isinstance(sync, dict) else None
        if enqueue is not True:
            findings.append(Finding(
                code=ENQUEUE_CODE,
                message=(
                    f"The Planfile GitHub integration {relative} does not enqueue completed "
                    "tickets; fleet sync omissions stay silent."
                ),
                severity="ERROR",
                path=relative,
                remediation=(
                    "Declare integrations.github.sync.enqueue_on_done: true so every completed "
                    "ticket is enqueued for GitHub synchronization."
                ),
            ))
    return findings
