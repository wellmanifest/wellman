"""Tests for the Planfile GitHub sync binding rule."""

from pathlib import Path

import pytest

from wellman.planfile_sync_check import (
    BINDING_CODE,
    ENQUEUE_CODE,
    check_planfile_github_sync,
    github_slug,
    origin_slug,
)


@pytest.mark.parametrize("remote,expected", [
    ("git@github.com:wellmanifest/wellman.git", "wellmanifest/wellman"),
    ("https://github.com/wellmanifest/wellman.git", "wellmanifest/wellman"),
    ("https://github.com/wellmanifest/wellman", "wellmanifest/wellman"),
    ("ssh://git@github.com/wellmanifest/wellman.git", "wellmanifest/wellman"),
    ("git@gitlab.com:wellmanifest/wellman.git", None),
    ("https://example.com/wellmanifest/wellman.git", None),
    ("/srv/git/wellman.git", None),
    ("", None),
])
def test_only_github_remotes_resolve_to_a_repository_slug(remote, expected):
    assert github_slug(remote) == expected


def test_the_origin_remote_resolves_through_git(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", "git@github.com:owner/repo.git"],
        check=True,
    )
    assert origin_slug(tmp_path) == "owner/repo"


def _planfile_store(root: Path, document: str = "") -> None:
    directory = root / ".planfile"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "config.yaml").write_text("project: example\n", encoding="utf-8")
    if document:
        (directory / "github.planfile.yaml").write_text(document, encoding="utf-8")


def test_a_repository_without_a_planfile_store_is_not_checked(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    assert check_planfile_github_sync(tmp_path) == []


def test_a_local_only_planfile_store_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(tmp_path)
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [BINDING_CODE]
    assert findings[0].severity == "ERROR"
    assert "owner/repo" in findings[0].message


def test_the_binding_must_name_the_repository_the_remote_publishes_to(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: other/project\n    sync:\n      enqueue_on_done: true\n",
    )
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [BINDING_CODE]
    assert "other/project" in findings[0].message


def test_completed_tickets_must_be_enqueued_for_synchronization(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: owner/repo\n",
    )
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [ENQUEUE_CODE]
    assert findings[0].severity == "ERROR"


def test_a_bound_and_enqueued_store_reports_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: owner/repo\n    sync:\n      enqueue_on_done: true\n",
    )
    assert check_planfile_github_sync(tmp_path) == []


def test_a_repository_without_a_github_remote_is_not_checked(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: None)
    _planfile_store(tmp_path)
    assert check_planfile_github_sync(tmp_path) == []


def test_an_unreadable_integration_document_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(tmp_path, "integrations: [unclosed\n")
    findings = check_planfile_github_sync(tmp_path)
    assert [finding.code for finding in findings] == [BINDING_CODE]
    assert "github.planfile.yaml" in findings[0].path


def test_pyproject_declares_ungated_pyyaml_runtime_dependency():
    """Regression guard for #166: wheels must declare PyYAML unconditionally."""
    import re
    import sys

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    if sys.version_info >= (3, 11):
        import tomllib

        deps = tomllib.loads(text)["project"]["dependencies"]
    else:
        match = re.search(r"(?ms)^\[project\].*?^dependencies\s*=\s*\[(.*?)\]", text)
        assert match is not None, "pyproject.toml missing [project].dependencies"
        deps = re.findall(r'["\']([^"\']+)["\']', match.group(1))

    pyyaml_deps = [dep for dep in deps if re.match(r"^\s*pyyaml(?:\s|[<>=!~;\[]|$)", dep, re.IGNORECASE)]
    assert pyyaml_deps, f"PyYAML must be declared in [project].dependencies; got {deps!r}"
    assert all(";" not in dep for dep in pyyaml_deps), (
        f"PyYAML runtime dependency must not be gated by markers: {pyyaml_deps!r}"
    )


def test_sync_check_parses_yaml_without_unavailable_error(tmp_path, monkeypatch):
    """Regression guard for #166: YAML inspection must succeed with declared metadata."""
    import importlib.metadata
    import re
    import sys

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    if sys.version_info >= (3, 11):
        import tomllib

        expected_version = tomllib.loads(text)["project"]["version"]
    else:
        match = re.search(r'(?ms)^\[project\].*?^version\s*=\s*["\']([^"\']+)["\']', text)
        expected_version = match.group(1) if match else None

    try:
        dist = importlib.metadata.distribution("wellman")
    except importlib.metadata.PackageNotFoundError:
        dist = None
    if dist is not None and expected_version is not None and dist.version == expected_version:
        runtime_requires = [req for req in (dist.requires or []) if "extra ==" not in req]
        assert any(re.match(r"^\s*pyyaml(?:\s|[<>=!~;\[]|$)", req, re.IGNORECASE) for req in runtime_requires), (
            f"installed wellman {dist.version} metadata omits PyYAML: {runtime_requires!r}"
        )

    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(
        tmp_path,
        "integrations:\n  github:\n    repo: owner/repo\n    sync:\n      enqueue_on_done: true\n",
    )
    findings = check_planfile_github_sync(tmp_path)
    assert findings == []
    assert all("PyYAML is unavailable" not in f.message for f in findings)


_SHARED_BINDING = (
    "integrations:\n  github:\n    repo: owner/repo\n"
    "    sync:\n      enqueue_on_done: true\n"
)
_INTEGRATION = ".planfile/integrations.oql.planfile.yaml"


@pytest.fixture
def registered_pair(tmp_path):
    """Make an isolated repository, with no network or developer Git configuration."""
    import os
    import subprocess

    primary = tmp_path / "pilot"
    linked = primary / ".worktrees/ticket-023--check-binding"
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TMP", "TEMP", "TMPDIR") if k in os.environ}
    env.update(HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def git(*args):
        subprocess.run(["git", "-C", str(primary), *args], env=env, check=True, capture_output=True)

    _planfile_store(primary)
    git("init", "-q")
    git("add", ".planfile/config.yaml")
    git("-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "seed")
    git("remote", "add", "origin", "https://github.com/owner/repo.git")
    git("worktree", "add", "-q", "-b", "ticket/023-check-binding", str(linked))
    (primary / _INTEGRATION).write_text(_SHARED_BINDING, encoding="utf-8")
    return primary, linked


@pytest.mark.parametrize("relative", [True, False])
def test_registered_link_reads_the_primary_binding_without_writes(registered_pair, relative, monkeypatch):
    primary, linked = registered_pair
    admin = primary / ".git/worktrees" / linked.name
    if relative:
        (linked / ".git").write_text(f"gitdir: ../../.git/worktrees/{linked.name}\n")
        (admin / "gitdir").write_text(f"../../../.worktrees/{linked.name}/.git\n")
    else:
        (linked / ".git").write_text(f"gitdir: {admin}\n")
        (admin / "gitdir").write_text(f"{linked}/.git\n")
    monkeypatch.setenv("GIT_DIR", str(primary / "wrong"))
    paths = (linked / ".git", admin / "gitdir", admin / "commondir", primary / _INTEGRATION)
    before = [path.read_bytes() for path in paths]
    assert check_planfile_github_sync(linked) == []
    assert [path.read_bytes() for path in paths] == before
    assert not (linked / _INTEGRATION).exists()


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (_SHARED_BINDING, []),
        (_SHARED_BINDING.replace("owner/repo", "owner/other"), [BINDING_CODE]),
        (_SHARED_BINDING.replace("true", "false"), [ENQUEUE_CODE]),
        ("integrations: [", [BINDING_CODE]),
        ("integrations: {}", [BINDING_CODE]),
    ],
)
def test_local_documents_take_precedence_over_the_primary(registered_pair, content, expected):
    primary, linked = registered_pair
    (linked / _INTEGRATION).write_text(content, encoding="utf-8")
    if not expected:
        (primary / _INTEGRATION).write_text("integrations: [", encoding="utf-8")
    assert [f.code for f in check_planfile_github_sync(linked)] == expected


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("other-repository", BINDING_CODE), ("enqueue-disabled", ENQUEUE_CODE),
        ("malformed", BINDING_CODE), ("conflict", BINDING_CODE),
        ("oversize", BINDING_CODE), ("symlink", BINDING_CODE),
        ("foreign-backlink", BINDING_CODE), ("foreign-common", BINDING_CODE),
        ("symlink-admin", BINDING_CODE), ("local-symlink", BINDING_CODE),
        ("duplicate-key", BINDING_CODE), ("primary-override", BINDING_CODE),
        ("local-override", BINDING_CODE), ("linked-config", BINDING_CODE),
        ("primary-hardlink", BINDING_CODE), ("mixed-local", BINDING_CODE),
    ],
)
def test_shared_binding_rejects_unsafe_or_conflicting_evidence(registered_pair, change, code, monkeypatch):
    primary, linked = registered_pair
    path = primary / _INTEGRATION
    admin = primary / ".git/worktrees" / linked.name
    # Keep a known GitHub destination even for intentionally broken Git metadata.
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    if change == "other-repository":
        path.write_text(_SHARED_BINDING.replace("owner/repo", "owner/other"))
    elif change == "enqueue-disabled":
        path.write_text(_SHARED_BINDING.replace("true", "false"))
    elif change == "malformed":
        path.write_text("integrations: [")
    elif change == "conflict":
        (primary / ".planfile/github.planfile.yaml").write_text(_SHARED_BINDING.replace("owner/repo", "owner/other"))
    elif change == "oversize":
        path.write_text(_SHARED_BINDING + "#" * 1_048_576)
    elif change == "symlink":
        external = primary.parent / "other.yaml"
        path.rename(external)
        path.symlink_to(external)
    elif change == "local-symlink":
        (linked / _INTEGRATION).symlink_to(path)
    elif change == "duplicate-key":
        path.write_text(_SHARED_BINDING.replace("repo:", "repo: owner/other\n    repo:"))
    elif change in ("primary-override", "local-override"):
        target = primary if change == "primary-override" else linked
        (target / "github.planfile.yaml").write_text(_SHARED_BINDING.replace("owner/repo", "owner/other"))
    elif change == "linked-config":
        config = linked / ".planfile/config.yaml"
        config.unlink()
        config.symlink_to(primary / ".planfile/config.yaml")
    elif change == "primary-hardlink":
        import os

        os.link(path, primary.parent / "another.yaml")
    elif change == "mixed-local":
        (linked / _INTEGRATION).write_text(_SHARED_BINDING)
        (linked / ".planfile/github.planfile.yaml").write_text(_SHARED_BINDING.replace("owner/repo", "owner/other"))
    elif change == "foreign-backlink":
        (admin / "gitdir").write_text(f"{primary}/.git\n")
    elif change == "foreign-common":
        (admin / "commondir").write_text("../../../another/.git\n")
    elif change == "symlink-admin":
        external = primary.parent / "admin"
        admin.rename(external)
        admin.symlink_to(external, target_is_directory=True)
    assert [finding.code for finding in check_planfile_github_sync(linked)] == [code]


def test_similar_directory_without_git_registration_cannot_inherit_a_binding(tmp_path, monkeypatch):
    monkeypatch.setattr("wellman.planfile_sync_check.origin_slug", lambda root: "owner/repo")
    _planfile_store(tmp_path, _SHARED_BINDING)
    unregistered = tmp_path / ".worktrees/ticket-023--check-binding"
    _planfile_store(unregistered)
    assert [f.code for f in check_planfile_github_sync(unregistered)] == [BINDING_CODE]
