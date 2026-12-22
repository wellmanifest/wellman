"""Unit tests for wellmanifest/registry S1 contract checker (PLF-29709, #193)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from wellman.registry_pack_checker import (
    REGISTRY_AUTHORITY,
    REGISTRY_PROJECTION_SCHEMA,
    REGISTRY_SIDECAR_SCHEMA,
)
from wellman.runner import ConformanceRunner


def _sha(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def _write_projection(root: Path, overrides: dict | None = None, *, with_sidecar: bool = True) -> Path:
    doc = {
        "schema": REGISTRY_PROJECTION_SCHEMA,
        "projection_id": "DEMO",
        "target_schema": "demo/v1",
        "authority": REGISTRY_AUTHORITY,
        "grants_execution_authority": False,
        "source_dsl": "demo.registry.policy",
        "spec_sha256": f"sha256:{'a' * 64}",
        "generated_by": "wellmanifest-registry/0.3.0",
        "ttl": "PT1H",
        "entry_count": 1,
        "entries": [{
            "id": "svc-1",
            "source_id": "src-1",
            "source_kind": "soa-service",
            "source_path": "services.json",
            "content_sha256": f"sha256:{'b' * 64}",
            "effects": ["read"],
        }],
    }
    if overrides:
        doc.update(overrides)
    proj = root / "generated" / "demo.json"
    proj.parent.mkdir(parents=True, exist_ok=True)
    proj.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    if with_sidecar:
        sidecar = {
            "schema": REGISTRY_SIDECAR_SCHEMA,
            "projectionId": "DEMO",
            "source": "demo.registry.policy",
            "target": "generated/demo.json",
            "targetFormat": "repo-json@1",
            "targetSchema": "demo/v1",
            "generator": {"name": "wellmanifest-registry", "version": "0.3.0"},
            "specSha256": doc["spec_sha256"],
            "semanticSha256": f"sha256:{'c' * 64}",
            "artifactSha256": _sha(proj),
            "entryCount": doc["entry_count"],
        }
        Path(f"{proj}.meta.json").write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return proj


def test_empty_repo_returns_no_findings_and_is_implemented(tmp_path: Path) -> None:
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/registry")
    assert findings == []


def test_valid_projection_and_sidecar_pass(tmp_path: Path) -> None:
    _write_projection(tmp_path)
    assert ConformanceRunner(tmp_path).run_standard("wellmanifest/registry") == []


def test_authority_violation_reports_reg_auth_001(tmp_path: Path) -> None:
    _write_projection(tmp_path, {"grants_execution_authority": True})
    codes = {f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/registry")}
    assert "REG-AUTH-001" in codes


def test_inline_secret_reports_reg_sec_001(tmp_path: Path) -> None:
    forbidden_field = "_".join(("api", "key"))
    _write_projection(tmp_path, {
        "entries": [{
            "id": "svc-1",
            "source_id": "src-1",
            "source_kind": "soa-service",
            "source_path": "services.json",
            "content_sha256": f"sha256:{'b' * 64}",
            "effects": ["read"],
            forbidden_field: "PLACEHOLDER",
        }],
    })
    codes = {f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/registry")}
    assert "REG-SEC-001" in codes


def test_sidecar_digest_drift_reports_reg_drift_001(tmp_path: Path) -> None:
    proj = _write_projection(tmp_path)
    proj.write_text(proj.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    codes = {f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/registry")}
    assert "REG-DRIFT-001" in codes


def test_invalid_ttl_reports_reg_dyn_001(tmp_path: Path) -> None:
    _write_projection(tmp_path, {"ttl": "not-a-duration"})
    codes = {f.code for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/registry")}
    assert "REG-DYN-001" in codes


def _write_fleet_projection(
    root: Path,
    *,
    entry_overrides: dict | None = None,
    sidecar_overrides: dict | None = None,
    with_sidecar: bool = True,
) -> Path:
    entry = {
        "id": "owner/app",
        "repository": "owner/app",
        "policy_source": "dynamic-hosted-ci",
        "allowed_base_branches": ["main"],
        "required_checks": ["governance / enforce"],
        "has_ci": True,
        "has_onedev": False,
        "has_workflows": False,
        "ci_digest": f"sha256:{'b' * 64}",
        "source_id": "WORKSPACE_REPOS",
        "source_kind": "fleet-policy",
        "source_path": "fixtures/owner/app",
        "content_sha256": f"sha256:{'b' * 64}",
        "effects": ["read"],
    }
    if entry_overrides:
        entry.update(entry_overrides)
    doc = {
        "schema": REGISTRY_PROJECTION_SCHEMA,
        "projection_id": "FLEET_POLICY_V1",
        "target_schema": "wellmanifest.registry/fleet-policy/v1",
        "authority": REGISTRY_AUTHORITY,
        "grants_execution_authority": False,
        "source_dsl": "dynamic-fleet.registry.policy",
        "spec_sha256": f"sha256:{'a' * 64}",
        "generated_by": "wellmanifest-registry/0.3.0",
        "ttl": "PT1H",
        "entry_count": 1,
        "entries": [entry],
    }
    proj = root / "examples" / "generated" / "dynamic-fleet.json"
    proj.parent.mkdir(parents=True, exist_ok=True)
    proj.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    if with_sidecar:
        sidecar = {
            "schema": REGISTRY_SIDECAR_SCHEMA,
            "projectionId": "FLEET_POLICY_V1",
            "source": "dynamic-fleet.registry.policy",
            "target": "generated/dynamic-fleet.json",
            "targetFormat": "repo-json@1",
            "targetSchema": "wellmanifest.registry/fleet-policy/v1",
            "generator": {"name": "wellmanifest-registry", "version": "0.3.0"},
            "specSha256": doc["spec_sha256"],
            "semanticSha256": f"sha256:{'c' * 64}",
            "artifactSha256": _sha(proj),
            "entryCount": 1,
        }
        if sidecar_overrides:
            sidecar.update(sidecar_overrides)
        Path(f"{proj}.meta.json").write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return proj


def test_fleet_policy_scope_coverage_and_digest_parity(tmp_path: Path) -> None:
    from datetime import datetime, timezone
    from wellman.registry_pack_checker import check_registry_pack

    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    _write_fleet_projection(
        tmp_path,
        entry_overrides={
            "required_checks": [],
            "has_ci": False,
            "has_onedev": False,
            "has_workflows": False,
            "ci_digest": f"sha256:{'d' * 64}",
        },
        sidecar_overrides={"generatedAt": "2026-12-22T11:30:00Z"},
    )
    findings = check_registry_pack(tmp_path, now=now)
    by_code = {f.code: f for f in findings}
    assert by_code["REG-SCOPE-001"].severity == "ERROR"
    assert by_code["REG-COV-001"].severity == "WARNING"
    assert by_code["REG-DRIFT-001"].severity == "ERROR"
    assert "REG-DYN-001" not in by_code


def test_fleet_policy_untracked_and_expired_ttl_warn(tmp_path: Path) -> None:
    from datetime import datetime, timezone
    from wellman.registry_pack_checker import check_registry_pack

    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    _write_fleet_projection(tmp_path)
    untracked = check_registry_pack(tmp_path, now=now)
    assert [f.code for f in untracked] == ["REG-DYN-001"]
    assert untracked[0].severity == "WARNING"
    assert untracked[0].path == "examples/generated/dynamic-fleet.json"
    assert "without sidecar generatedAt/expiresAt" in untracked[0].message

    _write_fleet_projection(tmp_path, sidecar_overrides={"generatedAt": "2026-12-22T10:00:00Z"})
    expired = check_registry_pack(tmp_path, now=now)
    assert [f.code for f in expired] == ["REG-DYN-001"]
    assert expired[0].severity == "WARNING"
    assert "elapsed" in expired[0].message

    proj = _write_fleet_projection(tmp_path, with_sidecar=False)
    Path(f"{proj}.meta.json").unlink()
    missing_sidecar = check_registry_pack(tmp_path, now=now)
    assert [f.code for f in missing_sidecar] == ["REG-DYN-001"]
    assert "without a .meta.json sidecar" in missing_sidecar[0].message


def test_sidecar_source_digests_detects_local_source_drift(tmp_path: Path) -> None:
    from datetime import datetime, timezone
    from wellman.registry_pack_checker import check_registry_pack

    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    src_file = tmp_path / "examples" / "fixtures" / "onedev" / "repositories.toml"
    src_file.parent.mkdir(parents=True, exist_ok=True)
    src_file.write_text('name = "demo"\n', encoding="utf-8")
    orig_sha = _sha(src_file)
    _write_fleet_projection(
        tmp_path,
        sidecar_overrides={
            "generatedAt": "2026-12-22T11:45:00Z",
            "sourceDigests": [
                {"path": "fixtures/onedev/repositories.toml", "sha256": orig_sha},
                {"path": "repo:owner/app", "sha256": f"sha256:{'b' * 64}"},
            ],
        },
    )
    assert check_registry_pack(tmp_path, now=now) == []

    src_file.write_text('name = "drifted"\n', encoding="utf-8")
    drifted = check_registry_pack(tmp_path, now=now)
    assert [f.code for f in drifted] == ["REG-DRIFT-001"]
    assert "repositories.toml" in drifted[0].message
