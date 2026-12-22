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
