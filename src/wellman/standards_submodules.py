"""Offline validator for pinned ``.wellmanifest`` standard submodules (wm-submodule-01).

Verifies exact SHA/digest parity with ``.governance`` adoption records, enforces
minimal (dependency-only) vs optional full profiles, forbids auto-fetch from PR
checks, and rejects self-submodules, dependency cycles, and nested recursion.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wellman.validator import Finding

SCHEMA = "wellman.standards-submodules-report/v1"
VALID_PROFILES = frozenset({"minimal", "full"})
SHA40 = re.compile(r"\A[0-9a-f]{40}\Z")
SHA256_DIGEST = re.compile(r"\Asha256:[0-9a-f]{64}\Z")
SUBMODULE_PATH = re.compile(r"\A\.wellmanifest/[a-z0-9][a-z0-9._-]*\Z")
GITMODULES_PATH_LINE = re.compile(r"^\s*path\s*=\s*(.+?)\s*$")


@dataclass(frozen=True)
class SubmodulePin:
    """One pinned standard submodule entry under ``.wellmanifest/``."""

    standard: str
    path: str
    repository: str
    revision: str
    digest: str | None = None
    dependencies: tuple[str, ...] = ()


@dataclass(frozen=True)
class SubmoduleFinding:
    """Structured validation finding emitted without mutating the repository."""

    code: str
    severity: str
    message: str
    target: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "target": self.target,
        }


def _normalize_repo(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned.startswith("https://github.com/"):
        cleaned = cleaned[len("https://github.com/") :]
    elif cleaned.startswith("git@github.com:"):
        cleaned = cleaned[len("git@github.com:") :]
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    return cleaned.strip("/")


def parse_gitmodules_paths(text: str) -> list[str]:
    """Return declared submodule paths from ``.gitmodules`` content."""
    paths: list[str] = []
    for line in text.splitlines():
        match = GITMODULES_PATH_LINE.match(line)
        if match:
            paths.append(match.group(1).strip())
    return paths


def _git(root: Path, *args: str) -> str | None:
    """Output of a local Git query, or None when Git has no answer."""
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, encoding="utf-8", check=False, timeout=10
    )
    return result.stdout if result.returncode == 0 else None


def read_local_gitlinks(root: Path) -> dict[str, str]:
    """Read committed mode-160000 gitlinks under ``.wellmanifest`` strictly offline."""
    listing = _git(root, "ls-files", "--stage", "-z", "--", ".wellmanifest")
    if listing is None:
        raise ValueError(f"git ls-files failed for {root}")
    gitlinks: dict[str, str] = {}
    for raw in listing.split("\0"):
        if not raw:
            continue
        meta, sep, rel_path = raw.partition("\t")
        if not sep:
            continue
        parts = meta.split()
        if len(parts) == 3 and parts[0] == "160000" and SHA40.fullmatch(parts[1]):
            gitlinks[rel_path] = parts[1]
    return gitlinks


def _dependency_closure(
    seeds: Collection[str],
    by_name: Mapping[str, SubmodulePin],
) -> set[str]:
    visited: set[str] = set()
    stack = list(seeds)
    while stack:
        current = stack.pop()
        if current in visited:
            continue
        visited.add(current)
        entry = by_name.get(current)
        if entry is not None:
            stack.extend(entry.dependencies)
    return visited


def _find_cycles(by_name: Mapping[str, SubmodulePin]) -> list[tuple[str, ...]]:
    state: dict[str, int] = {}
    stack: list[str] = []
    cycles: list[tuple[str, ...]] = []

    def visit(node: str) -> None:
        state[node] = 1
        stack.append(node)
        entry = by_name.get(node)
        if entry is not None:
            for dep in sorted(entry.dependencies):
                if dep not in by_name:
                    continue
                dep_state = state.get(dep, 0)
                if dep_state == 1:
                    start = stack.index(dep)
                    cycles.append(tuple(stack[start:] + [dep]))
                elif dep_state == 0:
                    visit(dep)
        stack.pop()
        state[node] = 2

    for name in sorted(by_name):
        if state.get(name, 0) == 0:
            visit(name)
    return cycles


def validate_standards_submodules(
    root: Path,
    *,
    repository_id: str,
    entries: Sequence[SubmodulePin],
    required_standards: Collection[str] = (),
    profile: str = "minimal",
    governance_lock_pins: Mapping[str, tuple[str, str | None]] | None = None,
    auto_fetch_enabled: bool = False,
    gitlinks: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Validate pinned ``.wellmanifest`` submodule topology offline and read-only."""
    findings: list[SubmoduleFinding] = []
    owner_repo = _normalize_repo(repository_id)

    if auto_fetch_enabled:
        findings.append(
            SubmoduleFinding(
                "WM-SUB-001",
                "error",
                "Automatic submodule fetch during PR/offline validation is forbidden.",
                repository_id,
            )
        )

    if profile not in VALID_PROFILES:
        findings.append(
            SubmoduleFinding(
                "WM-SUB-002",
                "error",
                f"Unknown standards profile {profile!r}; expected 'minimal' or 'full'.",
                profile,
            )
        )

    by_name: dict[str, SubmodulePin] = {}
    seen_paths: set[str] = set()
    for entry in entries:
        if entry.standard in by_name:
            findings.append(
                SubmoduleFinding(
                    "WM-SUB-003",
                    "error",
                    f"Duplicate standard entry: {entry.standard}",
                    entry.standard,
                )
            )
        else:
            by_name[entry.standard] = entry

        if entry.path in seen_paths:
            findings.append(
                SubmoduleFinding(
                    "WM-SUB-003",
                    "error",
                    f"Duplicate submodule path: {entry.path}",
                    entry.path,
                )
            )
        seen_paths.add(entry.path)

        if not SUBMODULE_PATH.fullmatch(entry.path):
            findings.append(
                SubmoduleFinding(
                    "WM-SUB-003",
                    "error",
                    "Submodule path must be a single canonical directory under '.wellmanifest/'.",
                    entry.path,
                )
            )
        if not SHA40.fullmatch(entry.revision):
            findings.append(
                SubmoduleFinding(
                    "WM-SUB-003",
                    "error",
                    f"Standard {entry.standard!r} must pin an immutable 40-char lowercase commit SHA.",
                    entry.standard,
                )
            )
        if entry.digest is not None and not SHA256_DIGEST.fullmatch(entry.digest):
            findings.append(
                SubmoduleFinding(
                    "WM-SUB-003",
                    "error",
                    f"Standard {entry.standard!r} has an invalid sha256 digest.",
                    entry.standard,
                )
            )

        if _normalize_repo(entry.repository) == owner_repo:
            findings.append(
                SubmoduleFinding(
                    "WM-SUB-004",
                    "error",
                    f"Self-submodule is forbidden: {entry.repository} matches {repository_id}.",
                    entry.standard,
                )
            )

        if SUBMODULE_PATH.fullmatch(entry.path):
            sub_dir = root / entry.path
            if (sub_dir / ".gitmodules").exists() or (sub_dir / ".wellmanifest").exists():
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-005",
                        "error",
                        f"Nested recursive submodule metadata found inside {entry.path}.",
                        entry.path,
                    )
                )

    for entry in entries:
        for dep in entry.dependencies:
            if dep not in by_name:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-006",
                        "error",
                        f"Standard {entry.standard!r} declares missing dependency {dep!r}.",
                        entry.standard,
                    )
                )

    for cycle in _find_cycles(by_name):
        findings.append(
            SubmoduleFinding(
                "WM-SUB-006",
                "error",
                f"Dependency cycle detected: {' -> '.join(cycle)}.",
                cycle[0],
            )
        )

    if profile == "minimal":
        allowed = _dependency_closure(required_standards, by_name)
        for name in sorted(by_name):
            if name not in allowed:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-002",
                        "error",
                        f"Minimal profile may include only required dependencies; unexpected {name!r}.",
                        name,
                    )
                )

    if governance_lock_pins is not None:
        for name, (lock_rev, lock_digest) in sorted(governance_lock_pins.items()):
            entry = by_name.get(name)
            if entry is None:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-007",
                        "error",
                        f"Standard {name!r} pinned in .governance lock is missing from .wellmanifest.",
                        name,
                    )
                )
                continue
            if entry.revision != lock_rev:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-007",
                        "error",
                        f"SHA mismatch for {name!r}: .wellmanifest={entry.revision} .governance={lock_rev}.",
                        name,
                    )
                )
            if lock_digest is not None and entry.digest is None:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-007",
                        "error",
                        f"Standard {name!r} has a digest in .governance but none in .wellmanifest.",
                        name,
                    )
                )
            elif lock_digest is not None and entry.digest != lock_digest:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-007",
                        "error",
                        f"Digest mismatch for {name!r}: .wellmanifest={entry.digest} .governance={lock_digest}.",
                        name,
                    )
                )

    if gitlinks is not None:
        for entry in entries:
            actual = gitlinks.get(entry.path)
            if actual is None:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-007",
                        "error",
                        f"Missing committed gitlink for {entry.path}.",
                        entry.path,
                    )
                )
            elif actual != entry.revision:
                findings.append(
                    SubmoduleFinding(
                        "WM-SUB-007",
                        "error",
                        f"Gitlink SHA mismatch for {entry.path}: declared={entry.revision} actual={actual}.",
                        entry.path,
                    )
                )

    return {
        "schema": SCHEMA,
        "ok": not findings,
        "profile": profile,
        "repository": owner_repo,
        "entryCount": len(entries),
        "findings": [item.as_dict() for item in findings],
    }


OWNER = "wellmanifest"
PULL_REQUEST = re.compile(r"\bpull_request(?:_target)?\b")
WORKFLOW_FETCH = re.compile(
    r"^\s*submodules:\s*['\"]?(?:true|recursive)\b|\bgit\b[^\n#]*\bsubmodule\s+update\b", re.MULTILINE
)
REMEDIATION = "Pin each standard once as .wellmanifest/<name> at the commit that .governance/*.lock.json names."


def _staged_submodules(root: Path) -> dict[str, str]:
    """Path to URL of the staged ``.gitmodules`` entries under ``.wellmanifest``."""
    if _git(root, "cat-file", "-e", ":.gitmodules") is None:
        return {}
    text = _git(root, "config", "--blob", ":.gitmodules", "-z", "--list")
    if text is None:
        raise ValueError("Git cannot read the staged .gitmodules")
    modules: dict[str, dict[str, str]] = {}
    for item in filter(None, text.split("\0")):
        key, _, value = item.partition("\n")
        name, _, field = key.rpartition(".")
        modules.setdefault(name, {})[field] = value
    return {
        module["path"]: module.get("url", "")
        for module in modules.values()
        if module.get("path", "").startswith(".wellmanifest")
    }


def _governance_pins(root: Path) -> dict[str, tuple[str, str | None]]:
    """Commits of the standards that ``.governance/*.lock.json`` pins.

    The locks hold digests of single files, not of a whole standard. The commit
    already fixes the content of a gitlink, so no digest is compared here.
    """
    pins: dict[str, tuple[str, str | None]] = {}
    for path in sorted((root / ".governance").glob("*.lock.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        for field in ("standard", "dependency"):
            pin = document.get(field) if isinstance(document, dict) else None
            if isinstance(pin, dict) and pin.get("sourceRepository") and pin.get("sourceRevision"):
                pins[_normalize_repo(str(pin["sourceRepository"]))] = (str(pin["sourceRevision"]), None)
    return pins


def _pull_request_fetches(root: Path) -> list[str]:
    folder = root / ".github" / "workflows"
    texts = ((path, path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.y*ml")))
    return [
        str(path.relative_to(root))
        for path, text in texts
        if PULL_REQUEST.search(text) and WORKFLOW_FETCH.search(text)
    ]


def check_standards_submodules(root: Path) -> list[Finding]:
    """Check the standards a repository pins under ``.wellmanifest``; no pins, no findings."""
    try:
        if _git(root, "rev-parse", "--git-dir") is None:
            return []
        gitlinks = read_local_gitlinks(root)
        declared = _staged_submodules(root)
        if not gitlinks and not declared:
            return []
        origin = _normalize_repo(_git(root, "config", "--get", "remote.origin.url") or "")
        pins = _governance_pins(root)
        fetches = _pull_request_fetches(root)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return [Finding("WM-SUB-000", f"Pinned standards cannot be read: {error}", path=".wellmanifest")]

    findings = [
        Finding("WM-SUB-001", "A pull request workflow fetches submodules.", path=path, remediation=REMEDIATION)
        for path in fetches
    ]
    entries = []
    for path in sorted(set(gitlinks) | set(declared)):
        standard = f"{OWNER}/{path.rpartition('/')[2]}"
        url = declared.get(path)
        repository = _normalize_repo(url or "")
        if repository.startswith("../"):
            repository = f"{origin.rpartition('/')[0]}/{repository[3:]}"
        if repository != standard:
            reason = "has no entry in .gitmodules" if url is None else f"must come from {standard}, not {url!r}"
            findings.append(Finding("WM-SUB-003", f"{path} {reason}.", path=path, remediation=REMEDIATION))
        if path in gitlinks:
            entries.append(SubmodulePin(standard, path, repository, gitlinks[path]))
        else:
            findings.append(
                Finding("WM-SUB-007", f"{path} has no committed gitlink.", path=path, remediation=REMEDIATION)
            )
    present = {entry.standard for entry in entries}
    report = validate_standards_submodules(
        root,
        repository_id=origin,
        entries=entries,
        profile="full",
        governance_lock_pins={name: pin for name, pin in pins.items() if name in present},
    )
    findings.extend(
        Finding(item["code"], item["message"], path=item["target"], remediation=REMEDIATION)
        for item in report["findings"]
    )
    return findings
