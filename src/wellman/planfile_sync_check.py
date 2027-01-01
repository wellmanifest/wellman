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

import os
import re
import stat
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


def _regular_bytes(path: Path, limit: int) -> bytes:
    """Bound reads of Git metadata and integration data to ordinary local files."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.resolve(strict=True) != path.absolute():
        raise ValueError("expected a regular file without links")
    if info.st_size > limit:
        raise ValueError(f"larger than the {limit} byte limit")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("file changed while opening")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"larger than the {limit} byte limit")
    return data


def _registered_primary(checkout: Path) -> Optional[Path]:
    """Accept an exact registered ticket checkout with a reciprocal Git backlink."""
    checkout = checkout.absolute()
    if checkout.parent.name != ".worktrees" or not re.fullmatch(
        r"ticket-[0-9]{3,}--[a-z0-9]+(?:-[a-z0-9]+)*", checkout.name
    ):
        return None
    primary = checkout.parent.parent
    common = primary / ".git"
    try:
        # Never follow a gitfile to a different project or search parent directories.
        pointer = _regular_bytes(checkout / ".git", 4096).decode().rstrip("\r\n")
        prefix = "gitdir: "
        if not pointer.startswith(prefix):
            return None
        location = pointer[len(prefix):]
        name = Path(location).name
        if not re.fullmatch(re.escape(checkout.name) + r"[0-9]*", name):
            return None
        admin = common / "worktrees" / name
        if location not in (str(admin), f"../../.git/worktrees/{name}"):
            return None
        base = _regular_bytes(admin / "commondir", 4096).decode().rstrip("\r\n")
        link = _regular_bytes(admin / "gitdir", 4096).decode().rstrip("\r\n")
        if base not in ("../..", str(common)) or link not in (
            str(checkout / ".git"), f"../../../.worktrees/{checkout.name}/.git"
        ):
            return None
        result = subprocess.run(
            ["git", "-C", str(checkout), "rev-parse", "--path-format=absolute",
             "--show-toplevel", "--git-dir", "--git-common-dir"],
            capture_output=True, text=True, timeout=10, check=False, env=_git_environment(),
        )
        if result.returncode or result.stdout.splitlines() != [str(checkout), str(admin), str(common)]:
            return None
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return None
    return primary


def _load_yaml(path: Path) -> Tuple[Optional[Any], Optional[str]]:
    """Read one bounded YAML document; a problem description is never an exception."""
    try:
        raw = _regular_bytes(path, MAX_DOCUMENT_BYTES)
    except (OSError, ValueError, RuntimeError) as error:
        return None, f"unreadable ({error})"
    try:
        import yaml  # type: ignore
    except ImportError:
        return None, "PyYAML is unavailable"
    class IntegrationLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            mapping = super().construct_mapping(node, deep=deep)
            if len(mapping) != len(node.value):
                raise yaml.YAMLError("duplicate integration key")
            return mapping

    try:
        return yaml.load(raw.decode("utf-8"), Loader=IntegrationLoader), None
    except (UnicodeError, ValueError, RecursionError, yaml.YAMLError):
        return None, "invalid or ambiguous YAML"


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
    paths = sorted(directory.glob(INTEGRATION_DOCUMENT_GLOB))
    names = ("github.planfile.yaml", "integrations.oql.planfile.yaml")
    # Planfile consults root-level overrides before the shared .planfile files.
    # An unverified override must never be masked by a valid primary binding.
    if not paths and not any(os.path.lexists(root / name) for name in names):
        primary = _registered_primary(root)
        if primary is not None and not any(os.path.lexists(primary / name) for name in names):
            directory = primary / PLANFILE_DIRECTORY
            if directory.is_symlink():
                return [(PLANFILE_DIRECTORY.as_posix(), None, "linked primary store directory")]
            paths = [directory / name for name in names if os.path.lexists(directory / name)]
            if len(paths) > 1:
                return [(PLANFILE_DIRECTORY.as_posix(), None, "ambiguous primary GitHub integration")]
    for path in paths:
        relative = (PLANFILE_DIRECTORY / path.name).as_posix()
        document, problem = _load_yaml(path)
        if problem is not None:
            documents.append((relative, None, problem))
            continue
        documents.append((relative, _github_binding(document), None))
    return documents


def check_planfile_github_sync(root: Path) -> List[Finding]:
    """Bind a Planfile store to the GitHub remote it publishes to."""
    findings: List[Finding] = []
    config = root / PLANFILE_CONFIG
    if config.is_symlink() or config.parent.is_symlink():
        return [Finding(
            code=BINDING_CODE, severity="ERROR", path=PLANFILE_CONFIG.as_posix(),
            message="The Planfile store or its configuration is a symbolic link.",
            remediation="Use a local Planfile directory and regular configuration file.",
        )]
    if not config.is_file():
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
    if len(matching) != len(bindings):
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
