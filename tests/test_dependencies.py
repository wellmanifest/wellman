"""Tests for wellmanifest/dependency-updates conformance and fleet dependency CLI."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from wellman import __version__
from wellman.cli import main
from wellman.dependencies import (
    ADAPTER_REGISTRY_SCHEMA,
    DEFAULT_ADAPTER_ID,
    INCUBATOR_PLAN_SCHEMA,
    INTERNAL_CATALOG_SCHEMA,
    POLICY_SCHEMA,
    _marker_min_python_tuple,
    _min_python_tuple,
    apply_worktree_dependency_updates,
    audit_fleet_dependencies,
    audit_repository_dependencies,
    build_dependency_update_plan,
    check_dependency_updates,
    discover_workspace_sources,
    fetch_pypi_latest_compatible_version,
    validate_update_plan,
)
from wellman.registry import STANDARDS_CATALOG, get_standard


def _git_init(repo: Path, remote: str) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "checkout", "-q", "-B", "main"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", remote], cwd=repo, check=True)


def _git_commit(repo: Path, msg: str = "init") -> str:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        [
            "git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", msg,
        ],
        cwd=repo,
        check=True,
    )
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()


def _sample_registry() -> dict:
    return {
        "schema": ADAPTER_REGISTRY_SCHEMA,
        "adapters": [
            {
                "id": DEFAULT_ADAPTER_ID,
                "revision": {"kind": "sha256", "digest": "a" * 64},
                "ecosystems": ["python"],
                "operations": ["discover", "resolve", "prepare", "verify"],
            }
        ],
    }


def _sample_plan() -> dict:
    return {
        "schema": INCUBATOR_PLAN_SCHEMA,
        "subject": {
            "repository": "https://github.com/acme/app",
            "baseRevision": {"kind": "git-sha1", "digest": "1" * 40},
        },
        "dependency": {
            "ecosystem": "python",
            "name": "wellman",
            "source": "https://github.com/wellmanifest/wellman",
        },
        "adapter": {
            "id": DEFAULT_ADAPTER_ID,
            "revision": {"kind": "sha256", "digest": "a" * 64},
        },
        "current": {"version": "0.20.35", "pin": {"kind": "sha256", "digest": "b" * 64}},
        "candidate": {"version": "0.23.4", "pin": {"kind": "sha256", "digest": "c" * 64}},
        "observation": {
            "observedAt": "2026-12-03T10:00:00Z",
            "expiresAt": "2026-12-03T11:00:00Z",
            "evidence": "urn:wellman:audit:acme/app:wellman",
        },
        "assessment": {"direction": "upgrade", "compatibility": "compatible", "prerelease": False},
        "policy": {
            "selection": "latest-compatible",
            "mode": "propose-only",
            "allowPrerelease": False,
            "allowedCompatibility": ["compatible"],
            "maxObservationAgeSeconds": 3600,
            "requiredChecks": ["governance-check", "pytest"],
            "requiredPlatforms": ["linux"],
        },
    }


def test_dependency_updates_registered_and_cli_check_passes_with_catalog(tmp_path: Path, capsys):
    pack = get_standard("dependency-updates")
    assert pack is not None
    assert pack.id == "wellmanifest/dependency-updates"
    assert "wellmanifest/dependency-updates" in STANDARDS_CATALOG
    assert "wellmanifest/new-project" in pack.requires

    # Missing config -> fail closed with GOV-DEPENDENCY-UPDATES-MISSING
    assert main(["check", "--standard", "wellmanifest/dependency-updates", "--root", str(tmp_path), "--json"]) == 1
    rep_missing = json.loads(capsys.readouterr().out)
    assert any(f["code"] == "GOV-DEPENDENCY-UPDATES-MISSING" for f in rep_missing["findings"])

    # Valid internal-dependencies catalog passes S1 conformance
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "internal-dependencies.json").write_text(
        json.dumps({
            "schema": INTERNAL_CATALOG_SCHEMA,
            "packages": [
                {"name": "wellman", "repository": "wellmanifest/wellman", "registry": "pypi", "versioning": "semver"},
            ],
        }),
        encoding="utf-8",
    )
    assert main(["check", "--standard", "wellmanifest/dependency-updates", "--root", str(tmp_path), "--json"]) == 0
    rep_ok = json.loads(capsys.readouterr().out)
    assert rep_ok["valid"] is True


def test_check_dependency_updates_flags_dependabot_and_hardcoded_pins(tmp_path: Path):
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "dependency-updates.json").write_text(
        json.dumps({"schema": POLICY_SCHEMA, "mode": "propose-only"}),
        encoding="utf-8",
    )
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "dependabot.yml").write_text(
        "version: 2\nupdates:\n- package-ecosystem: uv\n  directory: /\n",
        encoding="utf-8",
    )
    (tmp_path / ".github" / "workflows" / "new-project-governance.yml").write_text(
        'run: python3 -m pip install "wellman==0.20.45"\n',
        encoding="utf-8",
    )
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "check-wellman.py").write_text(
        'if __version__ != "0.20.37":\n    raise SystemExit(1)\n',
        encoding="utf-8",
    )

    findings = check_dependency_updates(tmp_path)
    codes = {f.code for f in findings}
    assert "GOV-DEP-DEPENDABOT-CONFLICT" in codes
    assert "GOV-DEP-HARDCODED-VERSION" in codes
    hardcoded = [f for f in findings if f.code == "GOV-DEP-HARDCODED-VERSION"]
    assert len(hardcoded) == 2


def test_templated_workflow_install_is_not_a_hardcoded_pin(tmp_path: Path):
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "dependency-updates.json").write_text(
        json.dumps({"schema": POLICY_SCHEMA, "mode": "propose-only"}),
        encoding="utf-8",
    )
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "governance.yml").write_text(
        'run: python3 -m pip install "wellman==${standard_version}"\n'
        'run: python3 -m pip install "wellman==0.20.168"\n',
        encoding="utf-8",
    )

    findings = check_dependency_updates(tmp_path)
    hardcoded = [f for f in findings if f.code == "GOV-DEP-HARDCODED-VERSION"]

    assert len(hardcoded) == 1
    assert "0.20.168" in hardcoded[0].message


def test_validate_update_plan_enforces_safety_and_blocks_authority():
    reg = _sample_registry()
    plan = _sample_plan()
    ok = validate_update_plan(plan, reg, now="2026-12-03T10:15:00Z")
    assert ok["conformant"] is True
    assert ok["executionAuthorized"] is False

    # Embedded authority key fails closed
    bad_auth = dict(plan)
    bad_auth["executionAuthorized"] = True
    res_auth = validate_update_plan(bad_auth, reg, now="2026-12-03T10:15:00Z")
    assert res_auth["conformant"] is False
    assert any(f["code"] == "DEP-AUTHORITY-FORBIDDEN" for f in res_auth["findings"])

    # Downgrade, stale clock, and unsafe verified-auto-merge all reject
    bad_down = _sample_plan()
    bad_down["assessment"]["direction"] = "downgrade"
    assert not validate_update_plan(bad_down, reg, now="2026-12-03T10:15:00Z")["conformant"]

    assert not validate_update_plan(plan, reg, now="2026-12-03T12:00:00Z")["conformant"]

    bad_auto = _sample_plan()
    bad_auto["policy"]["mode"] = "verified-auto-merge"
    bad_auto["policy"]["allowPrerelease"] = True
    assert not validate_update_plan(bad_auto, reg, now="2026-12-03T10:15:00Z")["conformant"]


def test_audit_plan_and_worktree_only_sync_flow(tmp_path: Path, capsys):
    ws = tmp_path / "ws"
    wm = ws / "wellmanifest" / "wellman"
    _git_init(wm, "git@github.com:wellmanifest/wellman.git")
    (wm / "pyproject.toml").write_text('[project]\nname = "wellman"\nversion = "0.24.0"\n', encoding="utf-8")
    wm_sha = _git_commit(wm, "release 0.24.0")

    np = ws / "wellmanifest" / "new-project"
    _git_init(np, "git@github.com:wellmanifest/new-project.git")
    (np / "VERSION").write_text("0.20.170\n", encoding="utf-8")
    _git_commit(np, "release 0.20.170")

    old_sha = "0" * 40
    app = ws / "acme" / "service"
    _git_init(app, "git@github.com:acme/service.git")
    (app / "project").mkdir()
    (app / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (app / ".governance").mkdir()
    (app / ".governance" / "manifest.json").write_text(
        json.dumps({"schema": "new-project.governance/v2", "standard": {"id": "wellmanifest/new-project", "version": "0.20.35"}}),
        encoding="utf-8",
    )
    (app / ".github").mkdir()
    (app / ".github" / "internal-dependencies.json").write_text(
        json.dumps({
            "schema": INTERNAL_CATALOG_SCHEMA,
            "packages": [{"name": "costs", "repository": "semcod/costs", "registry": "pypi", "versioning": "semver"}],
        }),
        encoding="utf-8",
    )
    (app / "pyproject.toml").write_text(
        '[project]\nname = "service"\nversion = "0.1.0"\ndependencies = [\n'
        '  "wellman>=0.20.35",\n'
        f'  "other @ git+https://github.com/wellmanifest/wellman.git@{old_sha}",\n'
        ']\n',
        encoding="utf-8",
    )
    (app / "uv.lock").write_text(
        'version = 1\n\n[[package]]\nname = "wellman"\nversion = "0.21.0"\n'
        'source = { registry = "https://pypi.org/simple" }\n',
        encoding="utf-8",
    )
    _git_commit(app, "initial service")

    ws_sources = discover_workspace_sources(ws)
    assert ws_sources["packages"]["wellman"]["version"] == "0.24.0"
    assert ws_sources["standards"]["wellmanifest/new-project"]["version"] == "0.20.170"

    audit = audit_repository_dependencies(app, workspace_sources=ws_sources)
    assert audit["needs_attention"] is True
    assert audit["standard_drift"]["target_version"] == "0.20.170"
    assert "wellman" in audit["missing_from_internal_catalog"]
    assert any(s["normalized"] == "wellman" and "DEP-PIN-BEHIND-WORKSPACE" in s["reasons"] for s in audit["stale_dependencies"])

    plan_doc = build_dependency_update_plan(audit, now="2026-12-03T10:00:00Z")
    assert plan_doc["executionAuthorized"] is False
    assert plan_doc["planCount"] >= 1
    assert validate_update_plan(plan_doc["plans"][0], now="2026-12-03T10:10:00Z")["conformant"] is True

    # Primary checkout apply MUST block cleanly
    blocked = apply_worktree_dependency_updates(app, workspace_sources=ws_sources, sync_catalog=True, apply=True)
    assert blocked["applied"] is False
    assert blocked["blockers"]

    # Linked ticket worktree apply MUST succeed
    wt = tmp_path / "wt-ticket-001"
    subprocess.run(["git", "-C", str(app), "worktree", "add", "-q", "-b", "ticket/001-deps", str(wt), "main"], check=True)
    synced = apply_worktree_dependency_updates(wt, workspace_sources=ws_sources, sync_catalog=True, apply=True)
    assert synced["applied"] is True
    assert not synced["blockers"]
    updated_pp = (wt / "pyproject.toml").read_text(encoding="utf-8")
    assert '"wellman>=0.24.0"' in updated_pp
    assert wm_sha in updated_pp
    updated_cat = json.loads((wt / ".github" / "internal-dependencies.json").read_text(encoding="utf-8"))
    assert any(p["name"] == "wellman" for p in updated_cat["packages"])

    # CLI fleet deps + emit-planfile check
    planfile_out = tmp_path / "tickets.json"
    rc = main([
        "fleet", "deps", "--root", str(ws), "--workspace-root", str(ws),
        "--emit-planfile", str(planfile_out), "--fail-on-outdated", "--json",
    ])
    assert rc == 2
    fleet_out = json.loads(capsys.readouterr().out)
    assert fleet_out["outdated_repositories"] >= 1
    tickets = json.loads(planfile_out.read_text(encoding="utf-8"))
    assert tickets["schema"] == "planfile.tickets/v1"
    assert tickets["count"] >= 1
    assert tickets["tickets"][0]["source"]["context"]["native_admission_required"] is True

    # CLI deps validate-plan check
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(_sample_plan()), encoding="utf-8")
    assert main(["deps", "validate-plan", str(plan_file), "--now", "2026-12-03T10:10:00Z", "--json"]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["conformant"] is True

    # CLI deps check & plan subcommands
    assert main([
        "deps", "check", "--root", str(app), "--workspace-root", str(ws), "--fail-on-outdated", "--json"
    ]) == 2
    dep_check_out = json.loads(capsys.readouterr().out)
    assert dep_check_out["needs_attention"] is True

    plan_out_path = tmp_path / "generated-plan.json"
    assert main([
        "deps", "plan", "--root", str(app), "--workspace-root", str(ws), "--output", str(plan_out_path), "--json"
    ]) == 0
    gen_out = json.loads(capsys.readouterr().out)
    assert gen_out["planCount"] >= 1
    assert plan_out_path.is_file()


def test_check_dependency_updates_rejects_symlinked_plan(tmp_path: Path):
    gov = tmp_path / ".governance"
    gov.mkdir()
    secret = tmp_path / "target.json"
    secret.write_text("{}", encoding="utf-8")
    (gov / "dependency-update-plan.json").symlink_to(secret)
    findings = check_dependency_updates(tmp_path)
    assert any(f.code == "GOV-DEP-PLAN-INVALID" and "symlink" in f.message for f in findings)


def test_discover_workspace_sources_handles_mixed_direct_and_org_dirs(tmp_path: Path):
    ws = tmp_path / "github"
    _git_init(ws / "stray-repo", "git@github.com:misc/stray-repo.git")
    (ws / "stray-repo" / "pyproject.toml").write_text('[project]\nname = "stray"\nversion = "0.1.0"\n', encoding="utf-8")
    _git_commit(ws / "stray-repo")

    nested = ws / "wellmanifest" / "wellman"
    _git_init(nested, "git@github.com:wellmanifest/wellman.git")
    (nested / "pyproject.toml").write_text('[project]\nname = "wellman"\nversion = "0.24.0"\n', encoding="utf-8")
    _git_commit(nested)

    ws_sources = discover_workspace_sources(ws)
    assert "wellman" in ws_sources["packages"]
    assert "stray" in ws_sources["packages"]


def test_worktree_sync_allows_uncommitted_ticket_carriers_but_blocks_unrelated_dirty(tmp_path: Path):
    ws = tmp_path / "ws"
    wm = ws / "wellmanifest" / "wellman"
    _git_init(wm, "git@github.com:wellmanifest/wellman.git")
    (wm / "pyproject.toml").write_text('[project]\nname = "wellman"\nversion = "0.24.0"\n', encoding="utf-8")
    _git_commit(wm, "release 0.24.0")

    app = ws / "acme" / "svc"
    _git_init(app, "git@github.com:acme/svc.git")
    (app / "project").mkdir()
    (app / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (app / "project" / "TICKETS.md").write_text("# Tickets\n", encoding="utf-8")
    (app / "pyproject.toml").write_text(
        '[project]\nname = "svc"\nversion = "0.1.0"\ndependencies = ["wellman>=0.20.35"]\n',
        encoding="utf-8",
    )
    _git_commit(app, "init")

    wt = tmp_path / "wt-ticket-002"
    subprocess.run(["git", "-C", str(app), "worktree", "add", "-q", "-b", "ticket/002-deps", str(wt), "main"], check=True)
    (wt / "project" / "TICKETS.md").write_text("# Tickets\n- ticket-002\n", encoding="utf-8")
    (wt / "project" / "ticket-002").mkdir()
    (wt / "project" / "ticket-002" / "intent.json").write_text("{}\n", encoding="utf-8")

    ws_sources = discover_workspace_sources(ws)
    ok = apply_worktree_dependency_updates(wt, workspace_sources=ws_sources, apply=True)
    assert ok["applied"] is True
    assert not ok["blockers"]
    assert '"wellman>=0.24.0"' in (wt / "pyproject.toml").read_text(encoding="utf-8")

    (wt / "src_dirty.py").write_text("x = 1\n", encoding="utf-8")
    blocked = apply_worktree_dependency_updates(wt, workspace_sources=ws_sources, apply=True)
    assert blocked["applied"] is False
    assert any("unrelated dirty" in b for b in blocked["blockers"])


def test_worktree_sync_rewrites_dependencies_with_quoted_environment_markers(tmp_path: Path):
    ws = tmp_path / "ws"
    c2l = ws / "semcod" / "code2llm"
    _git_init(c2l, "git@github.com:semcod/code2llm.git")
    (c2l / "pyproject.toml").write_text('[project]\nname = "code2llm"\nversion = "0.5.186"\n', encoding="utf-8")
    _git_commit(c2l, "release 0.5.186")

    goal_repo = ws / "semcod" / "goal"
    _git_init(goal_repo, "git@github.com:semcod/goal.git")
    (goal_repo / "pyproject.toml").write_text('[project]\nname = "goal"\nversion = "2.2.11"\n', encoding="utf-8")
    _git_commit(goal_repo, "release 2.2.11")

    app = ws / "wellmanifest" / "app"
    _git_init(app, "git@github.com:wellmanifest/app.git")
    (app / "project").mkdir()
    (app / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (app / "pyproject.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\n'
        '[project.optional-dependencies]\n'
        'analysis = ["code2llm>=0.5.180; python_version >= \'3.10\'"]\n'
        'dev = [\'goal>=2.1.0; python_version >= "3.12"\']\n',
        encoding="utf-8",
    )
    _git_commit(app, "init")

    wt = tmp_path / "wt-ticket-003"
    subprocess.run(["git", "-C", str(app), "worktree", "add", "-q", "-b", "ticket/003-markers", str(wt), "main"], check=True)

    ws_sources = discover_workspace_sources(ws)
    res = apply_worktree_dependency_updates(wt, workspace_sources=ws_sources, apply=True)
    assert res["applied"] is True
    assert not res["blockers"]
    updated = (wt / "pyproject.toml").read_text(encoding="utf-8")
    assert '"code2llm>=0.5.186; python_version >= \'3.10\'"' in updated
    assert '\'goal>=2.2.11; python_version >= "3.12"\'' in updated


def test_python_floor_parsers():
    assert _min_python_tuple(">=3.11,<3.14") == (3, 11)
    assert _min_python_tuple("==3.12.*") == (3, 12)
    assert _min_python_tuple(">3.9") == (3, 10)
    assert _marker_min_python_tuple('goal>=2.1.0; python_version >= "3.12"') == (3, 12)
    assert _marker_min_python_tuple("costs>=0.1.53; sys_platform == 'linux'") is None


def test_requires_python_blocks_incompatible_workspace_sync_but_allows_gated_marker(tmp_path: Path):
    ws = tmp_path / "ws"
    goal_repo = ws / "semcod" / "goal"
    _git_init(goal_repo, "git@github.com:semcod/goal.git")
    (goal_repo / "pyproject.toml").write_text(
        '[project]\nname = "goal"\nversion = "2.2.11"\nrequires-python = ">=3.12"\n',
        encoding="utf-8",
    )
    _git_commit(goal_repo, "release 2.2.11")

    py311_app = ws / "semcod" / "legacyapp"
    _git_init(py311_app, "git@github.com:semcod/legacyapp.git")
    (py311_app / "project").mkdir()
    (py311_app / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (py311_app / "pyproject.toml").write_text(
        '[project]\nname = "legacyapp"\nversion = "0.1.0"\nrequires-python = ">=3.11"\ndependencies = ["goal>=2.1.0"]\n',
        encoding="utf-8",
    )
    _git_commit(py311_app, "init")

    wt1 = tmp_path / "wt-py311"
    subprocess.run(["git", "-C", str(py311_app), "worktree", "add", "-q", "-b", "ticket/001-deps", str(wt1), "main"], check=True)

    ws_sources = discover_workspace_sources(ws)
    blocked_res = apply_worktree_dependency_updates(wt1, workspace_sources=ws_sources, apply=True)
    assert blocked_res["applied"] is False
    assert '"goal>=2.1.0"' in (wt1 / "pyproject.toml").read_text(encoding="utf-8")
    audit = audit_repository_dependencies(wt1, workspace_sources=ws_sources)
    assert audit["stale_dependencies"][0]["workspace_python_compatible"] is False
    assert "DEP-PYTHON-INCOMPATIBLE" in audit["stale_dependencies"][0]["reasons"]
    assert build_dependency_update_plan(audit)["planCount"] == 0

    gated_app = ws / "semcod" / "gatedapp"
    _git_init(gated_app, "git@github.com:semcod/gatedapp.git")
    (gated_app / "project").mkdir()
    (gated_app / "project" / "new-ticket.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (gated_app / "pyproject.toml").write_text(
        '[project]\nname = "gatedapp"\nversion = "0.1.0"\nrequires-python = ">=3.9"\n'
        'dependencies = ["goal>=2.1.0; python_version >= \'3.12\'"]\n',
        encoding="utf-8",
    )
    _git_commit(gated_app, "init")

    wt2 = tmp_path / "wt-gated"
    subprocess.run(["git", "-C", str(gated_app), "worktree", "add", "-q", "-b", "ticket/002-deps", str(wt2), "main"], check=True)
    ok_res = apply_worktree_dependency_updates(wt2, workspace_sources=ws_sources, apply=True)
    assert ok_res["applied"] is True
    assert '"goal>=2.2.11; python_version >= \'3.12\'"' in (wt2 / "pyproject.toml").read_text(encoding="utf-8")


def test_fetch_pypi_latest_compatible_version_filters_by_requires_python(monkeypatch):
    import urllib.request

    payload = {
        "info": {"version": "2.2.11", "requires_python": ">=3.12"},
        "releases": {
            "2.1.284": [{"yanked": False, "requires_python": ">=3.10"}],
            "2.2.11": [{"yanked": False, "requires_python": ">=3.12"}],
        },
    }

    class _FakeResp:
        def __init__(self, url: str):
            self._url = url
        def geturl(self) -> str:
            return self._url
        def read(self, _n: int = -1) -> bytes:
            return json.dumps(payload).encode("utf-8")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=10.0: _FakeResp(url))
    assert fetch_pypi_latest_compatible_version("goal", min_python=(3, 11)) == ("2.1.284", "2.2.11")
    assert fetch_pypi_latest_compatible_version("goal", min_python=(3, 12)) == ("2.2.11", None)



