"""Unit tests for the S1 static conformance checkers of the remaining 14 catalog standards."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from wellman.runner import ConformanceRunner


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("standard_id", "missing_code"),
    [
        ("wellmanifest/authority-lifecycle", "GOV-AUTHORITY-LIFECYCLE-MISSING"),
        ("wellmanifest/repair-lifecycle", "GOV-REPAIR-LIFECYCLE-MISSING"),
        ("wellmanifest/account-runtime", "GOV-ACCOUNT-RUNTIME-MISSING"),
        ("wellmanifest/skills", "GOV-SKILLS-MISSING"),
        ("wellmanifest/status", "GOV-STATUS-MISSING"),
        ("wellmanifest/performance", "GOV-PERFORMANCE-MISSING"),
        ("wellmanifest/llm", "GOV-LLM-MISSING"),
        ("wellmanifest/dsl", "GOV-DSL-MISSING"),
        ("wellmanifest/env-dsl", "GOV-ENV-DSL-MISSING"),
        ("wellmanifest/code-dsl", "GOV-CODE-DSL-MISSING"),
        ("wellmanifest/nl-dsl-llm", "GOV-NL-DSL-LLM-MISSING"),
        ("wellmanifest/nl-api-llm", "GOV-NL-API-LLM-MISSING"),
        ("wellmanifest/poa", "GOV-POA-MISSING"),
        ("wellmanifest/anonym", "GOV-ANONYM-MISSING"),
    ],
)
def test_selected_standard_fails_closed_when_artifact_missing(tmp_path: Path, standard_id: str, missing_code: str) -> None:
    findings = ConformanceRunner(tmp_path).run_standard(standard_id)
    assert [f.code for f in findings] == [missing_code]


def test_authority_lifecycle_requires_a_document_besides_worktree_leases(tmp_path: Path) -> None:
    leases = tmp_path / ".subactor" / "leases"
    for name in ("ticket-001--demo.json", "ticket-002--demo.json"):
        _write_json(leases / name, {"schema": "wellmanifest.worktrees/v5"})

    runner = ConformanceRunner(tmp_path)
    findings = runner.run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == ["GOV-AUTHORITY-LIFECYCLE-MISSING"]

    _write_json(
        tmp_path / ".governance" / "authority-lifecycle.json",
        {
            "schema": "wellmanifest.authority-lifecycle/profile/v1",
            "principal": {"uri": "authority://principal/demo"},
        },
    )
    assert runner.run_standard("wellmanifest/authority-lifecycle") == []


@pytest.mark.parametrize(
    ("path", "contents"),
    [
        (".subactor/leases/malformed.json", '{"schema": "wellmanifest.worktrees/v5",}'),
        (".subactor/leases/unknown.json", '{"schema": "wellmanifest.worktrees/v6"}'),
        ("profiles/demo-authority.json", '{"schema": "wellmanifest.worktrees/v5"}'),
    ],
)
def test_authority_lifecycle_reports_invalid_candidates_alongside_worktree_leases(
    tmp_path: Path, path: str, contents: str,
) -> None:
    _write_json(tmp_path / ".subactor/leases/ticket-001--demo.json", {"schema": "wellmanifest.worktrees/v5"})
    candidate = tmp_path / path
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_text(contents, encoding="utf-8")

    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [(f.code, f.path) for f in findings] == [("GOV-AUTHORITY-LIFECYCLE-INVALID", path)]


def test_authority_and_repair_lifecycle_valid_and_invalid(tmp_path: Path) -> None:
    lease_path = tmp_path / ".subactor" / "leases" / "ticket-001--demo.json"
    _write_json(lease_path.with_name("ticket-002--demo.json"), {"schema": "wellmanifest.worktrees/v5"})
    _write_json(
        lease_path,
        {
            "schema": "wellmanifest.change-lease/v1",
            "leaseId": "allocation-ticket-001-demo",
            "ticketId": "ticket-001",
            "ownerActor": "agent:antigravity",
            "ownerSession": "session-1",
            "phase": "claimed",
            "leaseRevision": 1,
            "fencingToken": 1,
            "issuedAt": "2026-11-10T20:00:00Z",
            "expiresAt": "2026-11-10T22:00:00Z",
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle") == []

    _write_json(
        lease_path,
        {
            "schema": "wellmanifest.change-lease/v1",
            "leaseId": "allocation-ticket-001-demo",
            "ticketId": "ticket-001",
            "ownerActor": "agent:antigravity",
            "ownerSession": "session-1",
            "phase": "claimed",
            "leaseRevision": 0,
            "fencingToken": 1,
            "issuedAt": "2026-11-10T20:00:00",
            "expiresAt": "2026-11-10T22:00:00Z",
        },
    )
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [(f.code, f.path) for f in findings] == [
        ("GOV-AUTHORITY-LIFECYCLE-FENCING", lease_path.relative_to(tmp_path).as_posix()),
        ("GOV-AUTHORITY-LIFECYCLE-EXPIRY", lease_path.relative_to(tmp_path).as_posix()),
    ]

    repair_path = tmp_path / ".governance" / "repair-lifecycle.json"
    _write_json(
        repair_path,
        {
            "schema": "wellmanifest.repair-lifecycle/case/v1",
            "problem": {
                "diagnosticId": "repair://diagnostic/disk-full",
                "observationOnly": True,
            },
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/repair-lifecycle") == []

    _write_json(
        repair_path,
        {
            "schema": "wellmanifest.repair-lifecycle/case/v1",
            "problem": {
                "diagnosticId": "repair://diagnostic/disk-full",
                "observationOnly": False,
            },
        },
    )
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/repair-lifecycle")] == [
        "GOV-REPAIR-LIFECYCLE-OBSERVATION"
    ]


@pytest.mark.parametrize("host", ["wellmanifest.com", "wellmanifest.dev"])
@pytest.mark.parametrize("kind", ["account-runtime", "service-access"])
def test_account_runtime_accepts_schema_host_aliases(tmp_path: Path, host: str, kind: str) -> None:
    _write_json(
        tmp_path / ".governance" / f"{kind}.json",
        {
            "$schema": f"https://{host}/schemas/{kind}/v1",
            "accounts": [{"id": "acct-1", "credentialRef": "vault://prod/github"}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/account-runtime") == []


def test_account_runtime_skills_status_and_performance(tmp_path: Path) -> None:
    acct_path = tmp_path / ".governance" / "account-runtime.json"
    _write_json(
        acct_path,
        {
            "schema": "wellmanifest.account-runtime/v1",
            "accounts": [{"id": "acct-1", "credentialRef": "vault://prod/github"}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/account-runtime") == []

    _write_json(
        acct_path,
        {
            "schema": "wellmanifest.account-runtime/v1",
            "accounts": [{"id": "acct-1", "token": "test fixture: -----BEGIN TEST PRIVATE KEY-----"}],
        },
    )
    assert "GOV-ACCOUNT-RUNTIME-SECRET" in {
        f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/account-runtime")
    }

    skill_md = tmp_path / "skills" / "demo" / "SKILL.md"
    skill_md.parent.mkdir(parents=True, exist_ok=True)
    skill_md.write_text("---\nname: demo-skill\ndescription: Safe skill contract\n---\n# Demo\n", encoding="utf-8")
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/skills") == []

    skill_md.write_text("# Missing frontmatter\n", encoding="utf-8")
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/skills")] == ["GOV-SKILLS-FRONTMATTER"]

    status_path = tmp_path / "contracts" / "status.contract.json"
    _write_json(
        status_path,
        {
            "schema": "wellmanifest.status/contract-bundle/v1",
            "modelAuthority": "propose-only",
            "profiles": {
                "cycle/v1": {
                    "initial": "queued",
                    "states": ["queued", "done"],
                    "terminal": ["done"],
                    "transitions": {"queued": ["done"], "done": []},
                }
            },
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/status") == []

    _write_json(
        status_path,
        {
            "schema": "wellmanifest.status/contract-bundle/v1",
            "modelAuthority": "commit-direct",
            "profiles": {
                "cycle/v1": {
                    "initial": "queued",
                    "states": ["queued", "done"],
                    "terminal": ["done"],
                    "transitions": {"queued": ["done"], "done": ["queued"]},
                }
            },
        },
    )
    status_codes = {f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/status")}
    assert {"GOV-STATUS-AUTHORITY", "GOV-STATUS-GRAPH"}.issubset(status_codes)

    perf_path = tmp_path / ".governance" / "performance-budget.json"
    _write_json(
        perf_path,
        {
            "schema": "wellmanifest.performance-budget/v1",
            "budgets": [{"name": "p95-dispatch", "maxLatencyMs": 150}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/performance") == []

    _write_json(
        perf_path,
        {
            "schema": "wellmanifest.performance-budget/v1",
            "budgets": [{"name": "p95-dispatch", "maxLatencyMs": 0}],
        },
    )
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/performance")] == [
        "GOV-PERFORMANCE-BUDGET"
    ]


def _write_nested_dsl(root: Path, artifact: dict) -> None:
    _write_json(
        root / "config" / "processes" / "dsl-manifest.json",
        {
            "schema": "wellmanifest.dsl/manifest/v1",
            "id": "wellmanifest.demo-dsl",
            "name": "Demo DSL",
            "version": "0.1.0",
            "domain": "governance",
            "artifacts": [artifact],
        },
    )


def test_dsl_checker_finds_nested_manifests_and_checks_actual_bytes(tmp_path: Path) -> None:
    source = tmp_path / "src" / "transport.py"
    source.parent.mkdir()
    source.write_bytes(b"# route\r\n")
    _write_nested_dsl(tmp_path, {
        "path": "src/transport.py",
        "role": "parser-contract",
        "digest": f"sha256:{hashlib.sha256(source.read_bytes()).hexdigest()}",
    })
    _write_json(tmp_path / ".governance" / "standard-requirements.json", {
        "schema": "wellman.standard-requirements/v1",
        "requirements": [{"id": "wellmanifest/dsl"}],
    })
    runner = ConformanceRunner(tmp_path)
    assert runner.run_standard("wellmanifest/dsl") == []

    source.write_bytes(b"# route\n")
    findings = runner.run_standard("wellmanifest/dsl")
    assert [finding.code for finding in findings] == ["GOV-DSL-ARTIFACT-DIGEST"]
    assert findings[0].path == "config/processes/dsl-manifest.json"
    assert "src/transport.py" in findings[0].message
    assert any(finding.code == "GOV-DSL-ARTIFACT-DIGEST" for finding in runner.run_all())

    source.unlink()
    assert [finding.code for finding in runner.run_standard("wellmanifest/dsl")] == ["GOV-DSL-ARTIFACT-PATH"]


@pytest.mark.parametrize("relative", ["../outside", "/absolute", "C:drive", "folder//file", "link"])
def test_dsl_checker_refuses_unsafe_artifact_paths(tmp_path: Path, relative: str) -> None:
    source = tmp_path / "source"
    source.write_text("example", encoding="utf-8")
    if relative == "link":
        (tmp_path / relative).symlink_to(source)
    _write_nested_dsl(tmp_path, {
        "path": relative,
        "role": "example",
        "digest": f"sha256:{hashlib.sha256(source.read_bytes()).hexdigest()}",
    })
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/dsl")
    assert [finding.code for finding in findings] == ["GOV-DSL-ARTIFACT-PATH"]


def test_llm_dsl_poa_anonym_and_symlink_refusal(tmp_path: Path) -> None:
    _write_json(
        tmp_path / ".wellmanifest" / "llm.json",
        {
            "schema": "wellmanifest.llm-profile/v1",
            "profileId": "subactor-first",
            "version": "1.0.0",
            "transport": {"preferred": "mcp"},
            "workflow": [{"id": "discover", "operation": "profile.resolve"}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/llm") == []

    _write_json(
        tmp_path / "dsl-manifest.json",
        {
            "schema": "wellmanifest.dsl/manifest/v1",
            "id": "wellmanifest.demo-dsl",
            "name": "Demo DSL",
            "version": "0.1.0",
            "domain": "governance",
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/dsl") == []

    _write_json(
        tmp_path / "env-dsl.json",
        {
            "schema": "wellmanifest.env-dsl/v1",
            "variables": {
                "SERVICE_PORT": {"secret": False, "default": "8080"},
                "API_TOKEN": {"secret": True},
            },
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/env-dsl") == []

    _write_json(
        tmp_path / "code-dsl.json",
        {
            "schema": "wellmanifest.code/json/v1",
            "documents": [{"kind": "query", "uri": "repo://wellmanifest/wellman/src/wellman/runner.py"}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/code-dsl") == []

    _write_json(
        tmp_path / "code-dsl.json",
        {
            "schema": "wellmanifest.code/json/v1",
            "documents": [{"kind": "query", "uri": "file:///etc/passwd"}],
        },
    )
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/code-dsl")] == ["GOV-CODE-DSL-FILE-URI"]

    _write_json(
        tmp_path / ".governance" / "nl-dsl-llm.json",
        {
            "schema": "wellmanifest.nl-dsl-llm/v1",
            "nl": {"grammar": "pl-en"},
            "dsl": {"id": "wellmanifest.demo-dsl"},
            "llm": {"profileId": "subactor-first"},
            "transports": ["mcp", "cli"],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/nl-dsl-llm") == []

    _write_json(
        tmp_path / "api-registry.json",
        {
            "schema": "wellmanifest.api-registry/v1",
            "version": "1.0.0",
            "services": [{"id": "core", "name": "Core Service", "protocol": "mcp"}],
            "endpoints": [{"id": "health", "serviceId": "core"}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/nl-api-llm") == []

    poa_path = tmp_path / "poa-process.json"
    _write_json(
        poa_path,
        {
            "schema": "wellmanifest.poa/v1",
            "process_id": "deploy-verify",
            "steps": [
                {"id": "step-1", "action": "inspect", "depends_on": []},
                {"id": "step-2", "action": "verify", "depends_on": ["step-1"]},
            ],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/poa") == []

    _write_json(
        poa_path,
        {
            "schema": "wellmanifest.poa/v1",
            "process_id": "deploy-verify",
            "steps": [
                {"id": "step-1", "action": "inspect", "depends_on": ["step-2"]},
                {"id": "step-2", "action": "verify", "depends_on": ["step-1"]},
            ],
        },
    )
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/poa")] == ["GOV-POA-DAG"]

    payload = "Hello PERSON-1 at EMAIL-1"
    anonym_path = tmp_path / ".governance" / "anonym.json"
    _write_json(
        anonym_path,
        {
            "schema": "wellmanifest.anonym/v1",
            "policy": "context-preserving-v1",
            "mappingId": "map-001",
            "payload": payload,
            "payloadSha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
            "aliasCounts": {"PERSON": 1, "EMAIL": 1},
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/anonym") == []

    # Symlink refusal check
    outside = tmp_path.parent / "outside_anonym.json"
    outside.write_text(anonym_path.read_text(encoding="utf-8"), encoding="utf-8")
    anonym_path.unlink()
    anonym_path.symlink_to(outside)
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/anonym")] == ["GOV-ANONYM-INVALID"]


@pytest.mark.parametrize(
    "record",
    [
        {"schema": "wellmanifest.worktrees/lease/v1", "owner": "codex-demo", "status": "released",
         "layout": {"schema": "wellmanifest.worktrees/v5"}},
        {"owner": "codex-demo", "status": "released", "layout": {"schema": "wellmanifest.worktrees/v5"}},
    ],
)
def test_authority_lifecycle_skips_legacy_worktree_lease_records(tmp_path: Path, record: dict) -> None:
    _write_json(tmp_path / ".subactor/leases/ticket-001--demo.json", record)
    _write_json(
        tmp_path / ".governance" / "authority-lifecycle.json",
        {"schema": "wellmanifest.authority-lifecycle/profile/v1", "principal": {"uri": "authority://principal/demo"}},
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle") == []


@pytest.mark.parametrize(
    "record",
    [
        {"schema": "subactor.worktree-lease/v1", "ticket": "ticket-007", "worktree": ".worktrees/ticket-007--x"},
        {"schema": "maskauth.native-ticket-worktree-lease/v1", "ticketId": "ticket-007",
         "worktree": ".worktrees/ticket-007--y", "status": "released"},
    ],
)
def test_authority_lifecycle_skips_foreign_worktree_lease_records(tmp_path: Path, record: dict) -> None:
    _write_json(tmp_path / ".subactor/leases/ticket-007--demo.json", record)
    _write_json(
        tmp_path / ".governance" / "authority-lifecycle.json",
        {"schema": "wellmanifest.authority-lifecycle/profile/v1", "principal": {"uri": "authority://principal/demo"}},
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle") == []


@pytest.mark.parametrize(
    "record",
    [
        {"schema": "wellmanifest.worktree-lease/v1", "worktree": ".worktrees/x"},
        {"schema": "subactor.worktree-lease/v1"},
        {"schema": "subactor.change-grant/v1", "worktree": ".worktrees/x"},
    ],
)
def test_authority_lifecycle_keeps_unrecognized_lease_schemas_invalid(tmp_path: Path, record: dict) -> None:
    _write_json(tmp_path / ".subactor/leases/ticket-007--demo.json", record)
    _write_json(
        tmp_path / ".governance" / "authority-lifecycle.json",
        {"schema": "wellmanifest.authority-lifecycle/profile/v1", "principal": {"uri": "authority://principal/demo"}},
    )
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


_RELEASE_RECORD = {
    "ticketId": "ticket-014",
    "phase": "released",
    "owner": "agent:writer.2",
    "ownerSession": "session_14-01",
    "worktree": ".worktrees/ticket-014--update-docs",
    "createdAt": "2024-02-29T21:05:44Z",
}


def _release_findings(root: Path, record: dict, stem: str = "ticket-014--update-docs") -> list[str]:
    _write_json(root / ".subactor/leases" / f"{stem}.json", record)
    _write_json(
        root / ".governance/authority-lifecycle.json",
        {"schema": "wellmanifest.authority-lifecycle/profile/v1", "principal": {"uri": "authority://principal/demo"}},
    )
    return [f.code for f in ConformanceRunner(root).run_standard("wellmanifest/authority-lifecycle")]


def test_released_worktree_metadata_never_supplies_authority(tmp_path: Path) -> None:
    assert _release_findings(tmp_path, _RELEASE_RECORD) == []
    (tmp_path / ".governance/authority-lifecycle.json").unlink()
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == ["GOV-AUTHORITY-LIFECYCLE-MISSING"]


@pytest.mark.parametrize("field", _RELEASE_RECORD)
def test_released_worktree_requires_all_fields(tmp_path: Path, field: str) -> None:
    record = {key: value for key, value in _RELEASE_RECORD.items() if key != field}
    assert _release_findings(tmp_path, record) == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


@pytest.mark.parametrize(
    "change",
    [
        {"phase": "claimed"}, {"phase": "merged"}, {"phase": []},
        {"ticketId": "ticket-015"}, {"ticketId": 14},
        {"worktree": ".worktrees/ticket-014--another"},
        {"worktree": "/srv/repo/.worktrees/ticket-014--update-docs"},
        {"worktree": "x/../.worktrees/ticket-014--update-docs"},
        {"owner": "user:writer"}, {"owner": "agent:../writer"}, {"owner": None},
        {"owner": "agent:" + "a" * 65}, {"ownerSession": " ./owner"}, {"ownerSession": {}},
        {"ownerSession": "s" * 129}, {"createdAt": False},
        {"createdAt": "2023-02-29T00:00:00Z"}, {"createdAt": "2024-02-29T00:00:00+00:00"},
        {"createdAt": "2024-02-29T00:00:00"}, {"createdAt": "2024-02-29T24:00:00Z"},
        {"extra": True}, {"fencingToken": 1}, {"leaseRevision": 1}, {"schema": []},
        {"branch": "ticket/014-update-docs", "status": "released"},
        {"schema": "subactor.worktree-lease/v1"}, {"schema": "wellmanifest.worktrees/lease/v1"},
        {"layout": {"schema": "wellmanifest.worktrees/v5"}},
    ],
)
def test_released_worktree_rejects_mixed_and_malformed_records(tmp_path: Path, change: dict) -> None:
    assert _release_findings(tmp_path, {**_RELEASE_RECORD, **change}) == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


@pytest.mark.parametrize("stem", ["ticket-014--update--docs", "ticket-014--update-", "ticket-014--Update"])
def test_released_worktree_requires_canonical_filename(tmp_path: Path, stem: str) -> None:
    record = {**_RELEASE_RECORD, "worktree": f".worktrees/{stem}"}
    assert _release_findings(tmp_path, record, stem) == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


def test_released_worktree_cannot_replace_the_authority_profile(tmp_path: Path) -> None:
    _write_json(tmp_path / ".governance/authority-lifecycle.json", _RELEASE_RECORD)
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


_LEGACY_LEASE = {
    "ticket": "PLF-004", "branch": "ticket/004-demo", "status": "released",
    "worktree": "/srv/repo/.worktrees/ticket-004--demo",
}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, []),
        ({"status": "pruned", "schema": "subactor.worktree-lease/v1"}, []),
        ({"worktree": None, "worktreePath": ".worktrees/ticket-004--demo"}, []),
        ({"status": "active"}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"status": None}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"phase": "editing"}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"phase": []}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"status": {}}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"branch": "ticket/005-other"}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"worktree": ".worktrees/ticket-005--other"}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"worktree": None}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"schema": "wellmanifest.worktree-lease/v1"}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
        ({"schema": "subactor.change-grant/v1"}, ["GOV-AUTHORITY-LIFECYCLE-INVALID"]),
    ],
)
def test_authority_lifecycle_skips_only_completed_and_bound_legacy_leases(
    tmp_path: Path, change: dict, expected: list,
) -> None:
    record = {key: value for key, value in {**_LEGACY_LEASE, **change}.items() if value is not None}
    _write_json(tmp_path / ".subactor/leases/ticket-004--demo.json", record)
    _write_json(
        tmp_path / ".governance" / "authority-lifecycle.json",
        {"schema": "wellmanifest.authority-lifecycle/profile/v1", "principal": {"uri": "authority://principal/demo"}},
    )
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == expected


def test_authority_lifecycle_needs_more_than_completed_legacy_leases(tmp_path: Path) -> None:
    _write_json(tmp_path / ".subactor/leases/ticket-004--demo.json", _LEGACY_LEASE)
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == ["GOV-AUTHORITY-LIFECYCLE-MISSING"]


def test_authority_lifecycle_keeps_schemaless_non_worktree_records_invalid(tmp_path: Path) -> None:
    _write_json(tmp_path / ".subactor/leases/ticket-001--demo.json", {"owner": "x", "layout": {"schema": "other/v1"}})
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle")
    assert [f.code for f in findings] == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


@pytest.mark.parametrize("phase", ["editing", "validating", "dispatching", "approved", "merged"])
def test_authority_lifecycle_accepts_new_project_change_lease_phases(tmp_path: Path, phase: str) -> None:
    _write_json(
        tmp_path / ".subactor/leases/ticket-001--demo.json",
        {
            "schema": "wellmanifest.change-lease/v1",
            "leaseId": "allocation-ticket-001-demo",
            "ticketId": "ticket-001",
            "ownerActor": "agent:claude",
            "ownerSession": "session-1",
            "phase": phase,
            "leaseRevision": 2,
            "fencingToken": 2,
            "issuedAt": "2026-11-19T20:00:00Z",
            "expiresAt": "2026-11-19T22:00:00Z",
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/authority-lifecycle") == []


@pytest.fixture
def canonical_poa():
    return {
        "schema": "poa.process/v1",
        "process_ref": "poa://example.test/process/check/v1",
        "title": "Inspect current configuration",
        "owner": "service:test",
        "input_schema_ref": "schema://example.test/config/v1",
        "output_schema_ref": "schema://example.test/result/v1",
        "policy_refs": ["policy://example.test/read/v1"],
        "steps": [{
            "id": "check",
            "capability_ref": "capability://example.test/config/check/v1",
            "kind": "query",
            "effects": ["read_data"],
            "depends_on": [],
            "requires_approval": False,
            "timeout_seconds": 5,
            "max_attempts": 1,
            "idempotency": "read_only",
            "verification": [{
                "capability_ref": "capability://example.test/result/read/v1",
                "expectation_schema_ref": "schema://example.test/result/v1",
            }],
        }],
    }


def test_canonical_poa_query_and_approved_command(tmp_path, canonical_poa):
    from wellman.validator import get_schemas_dir
    # wellmanifest/poa standard/poa-process.schema.v1.json (byte-for-byte).
    schema = get_schemas_dir() / "poa-process.schema.v1.json"
    assert hashlib.sha256(schema.read_bytes()).hexdigest() == "9222fbe9aded60df6d3c0b39b7a4a89b8ad627f122349e909fdfba44047669ab"
    path = tmp_path / ".governance/poa.json"
    _write_json(path, canonical_poa)
    runner = ConformanceRunner(tmp_path)
    assert runner.run_standard("wellmanifest/poa") == []
    step = dict(canonical_poa["steps"][0], id="publish", kind="command", depends_on=["check"],
                effects=["external_write"], idempotency="required", requires_approval=True)
    canonical_poa["steps"].append(step)
    _write_json(path, canonical_poa)
    assert runner.run_standard("wellmanifest/poa") == []


@pytest.mark.parametrize(("change", "code"), [
    ({"effects": ["local_write"]}, "GOV-POA-INVALID"),
    ({"idempotency": "required"}, "GOV-POA-INVALID"),
    ({"effects": ["remote_session"]}, "GOV-POA-INVALID"),
    ({"kind": "command", "effects": ["external_write"], "idempotency": "required"}, "GOV-POA-INVALID"),
    ({"capability_ref": "capability://example.test/result/../v1"}, "GOV-POA-INVALID"),
    ({"requires_approval": 1}, "GOV-POA-INVALID"),
    ({"timeout_seconds": True}, "GOV-POA-INVALID"),
    ({"verification": []}, "GOV-POA-INVALID"),
    ({"operation": "inspect"}, "GOV-POA-INVALID"),
    ({"depends_on": ["missing"]}, "GOV-POA-DAG"),
    ({"depends_on": ["check"]}, "GOV-POA-DAG"),
])
def test_canonical_poa_rejects_invalid_step(tmp_path, canonical_poa, change, code):
    canonical_poa["steps"][0].update(change)
    _write_json(tmp_path / "poa-process.json", canonical_poa)
    assert code in [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/poa")]


def test_canonical_poa_does_not_fall_back_to_legacy_aliases(tmp_path, canonical_poa):
    path = tmp_path / "poa-process.json"
    canonical_poa["process_id"] = "old-id"
    _write_json(path, canonical_poa)
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/poa")
    assert [f.code for f in findings] == ["GOV-POA-INVALID"]
    assert "canonical poa.process/v1" in findings[0].message
    assert "runtime evidence not verified" in findings[0].message
    _write_json(path, {"schema": "poa.process/v1", "id": "old", "steps": [{"id": "a", "action": "read"}]})
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/poa")] == ["GOV-POA-INVALID"]


def test_poa_catalog_and_classification_match_process_oriented_architecture(tmp_path, canonical_poa):
    from wellman.catalog_pack_checkers import classify_poa_contract
    from wellman.registry import STANDARDS_CATALOG

    pack = STANDARDS_CATALOG["wellmanifest/poa"]
    assert pack.name == "Process-Oriented Architecture"
    assert pack.owns == ["process-oriented architecture contract"]
    assert "poa-process.schema.v1.json" in pack.schemas
    assert "plan of action" not in pack.description.lower()

    assert classify_poa_contract(canonical_poa) == {
        "variant": "canonical",
        "schema": "poa.process/v1",
        "scope": "canonical-contract-static",
        "runtime_evidence": "not-verified",
    }
    assert classify_poa_contract({"schema": "wellmanifest.poa/v1", "process_id": "legacy"}) == {
        "variant": "legacy",
        "schema": "wellmanifest.poa/v1",
        "scope": "legacy-static-only",
        "runtime_evidence": "not-verified",
    }
    assert classify_poa_contract({"schema": "unknown/v1"})["variant"] == "invalid"

    missing = ConformanceRunner(tmp_path).run_standard("wellmanifest/poa")
    assert [f.code for f in missing] == ["GOV-POA-MISSING"]
    assert "Process-Oriented Architecture" in missing[0].message

    _write_json(tmp_path / "poa.json", {"schema": "wellmanifest.poa/v1", "steps": [{"id": "a", "action": "read"}]})
    legacy_invalid = ConformanceRunner(tmp_path).run_standard("wellmanifest/poa")
    assert [f.code for f in legacy_invalid] == ["GOV-POA-INVALID"]
    assert "legacy static wellmanifest.poa/v1" in legacy_invalid[0].message
    assert "runtime evidence not verified" in legacy_invalid[0].message

    schema_packs = json.loads(
        (Path(__file__).resolve().parents[1] / "src/wellman/schemas/standard-packs.json").read_text(encoding="utf-8")
    )
    poa_entry = next(entry for entry in schema_packs["packs"] if entry["id"] == "wellmanifest/poa")
    assert poa_entry["owns"] == ["process-oriented architecture contract"]


@pytest.mark.parametrize("case", [
    "relative", "absolute", "wrong_branch", "wrong_ticket", "wrong_id",
    "wrong_head", "foreign_backlink", "wrong_common", "sibling", "symlink",
    "invalid_fencing", "profile_instead", "malformed", "layout_only",
])
def test_linked_checkout_uses_only_bound_primary_lease(tmp_path: Path, case: str) -> None:
    name = "ticket-123--sample"
    checkout = tmp_path / ".worktrees" / name
    checkout.mkdir(parents=True)
    admin = tmp_path / ".git" / "worktrees" / (name + "1")
    admin.mkdir(parents=True)
    ref = "refs/heads/ticket/123-sample"
    pointer = str(admin) if case == "absolute" else "../../.git/worktrees/" + admin.name
    (checkout / ".git").write_text("gitdir: " + pointer + "\n")
    (admin / "HEAD").write_text("ref: " + ("refs/heads/main" if case == "wrong_head" else ref))
    (admin / "commondir").write_text(".." if case == "wrong_common" else "../..")
    back = str(checkout / ".git") if case == "absolute" else "../../../.worktrees/" + name + "/.git"
    (admin / "gitdir").write_text("../.." if case == "foreign_backlink" else back)
    lease = tmp_path / ".subactor" / "leases" / (name + ".json")
    payload = {
        "schema": "wellmanifest.change-lease/v1", "leaseId": "allocation-" + name,
        "worktreeId": name, "branchRef": ref, "ticketId": "ticket-123",
        "ownerActor": "agent:demo", "ownerSession": "session", "phase": "claimed",
        "leaseRevision": 1, "fencingToken": 1, "issuedAt": "2026-03-01T10:00:00Z",
        "expiresAt": "2026-03-01T12:00:00Z",
    }
    _write_json(lease.with_name("ticket-456--other.json"), payload)
    overrides = {
        "wrong_branch": {"branchRef": "refs/heads/main"},
        "wrong_ticket": {"ticketId": "ticket-456"},
        "wrong_id": {"worktreeId": "ticket-456--other"},
        "invalid_fencing": {"fencingToken": 0},
        "profile_instead": {"schema": "wellmanifest.authority-lifecycle/profile/v1"},
        "layout_only": {"schema": "wellmanifest.worktrees/v5"},
    }
    if case == "symlink":
        lease.symlink_to(lease.with_name("ticket-456--other.json"))
    elif case == "malformed":
        lease.write_text("{")
    elif case != "sibling":
        _write_json(lease, {**payload, **overrides.get(case, {})})
    findings = ConformanceRunner(checkout).run_standard("wellmanifest/authority-lifecycle")
    codes = [item.code for item in findings]
    if case in {"relative", "absolute"}:
        assert codes == []
    elif case in {"wrong_head", "foreign_backlink", "wrong_common", "sibling", "layout_only"}:
        assert codes == ["GOV-AUTHORITY-LIFECYCLE-MISSING"]
    elif case == "invalid_fencing":
        assert codes == ["GOV-AUTHORITY-LIFECYCLE-FENCING"]
    else:
        assert codes == ["GOV-AUTHORITY-LIFECYCLE-INVALID"]


@pytest.mark.parametrize("protocol", ["uri", "kvm", "a2a"])
def test_nl_api_llm_accepts_schema_protocols(tmp_path: Path, protocol: str) -> None:
    _write_json(
        tmp_path / "api-registry.json",
        {
            "schema": "wellmanifest.api-registry/v1",
            "version": "1.0.0",
            "services": [{"id": "svc", "name": "Svc", "protocol": protocol}],
            "endpoints": [{"id": "ep", "service": "svc", "protocol": protocol, "title": "Ep", "readOnly": True}],
        },
    )
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/nl-api-llm") == []


def test_nl_api_llm_rejects_unsupported_protocol(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "api-registry.json",
        {
            "schema": "wellmanifest.api-registry/v1",
            "version": "1.0.0",
            "services": [{"id": "svc", "name": "Svc", "protocol": "ftp"}],
            "endpoints": [{"id": "ep", "service": "svc", "protocol": "ftp", "title": "Ep", "readOnly": True}],
        },
    )
    assert [f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/nl-api-llm")] == ["GOV-NL-API-LLM-SERVICE", "GOV-NL-API-LLM-ENDPOINT"]
