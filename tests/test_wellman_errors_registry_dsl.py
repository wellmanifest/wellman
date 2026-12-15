from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "src" / "registry" / "wellman-errors-catalog.registry.policy"
PROJECTION_PATH = ROOT / "src" / "registry" / "generated" / "wellman-errors-catalog.projection.json"
META_PATH = ROOT / "src" / "registry" / "generated" / "wellman-errors-catalog.projection.json.meta.json"
TOON_PATH = ROOT / "src" / "registry" / "generated" / "wellman-errors-catalog.toon"
CATALOG_PATH = ROOT / "errors" / "catalog.v1.json"


def _sha256_prefixed(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def test_wellman_errors_catalog_registry_dsl_artifacts_and_digests() -> None:
    for artifact in (SPEC_PATH, PROJECTION_PATH, META_PATH, TOON_PATH, CATALOG_PATH):
        assert artifact.is_file(), f"Missing artifact: {artifact}"
        assert artifact.stat().st_size > 0, f"Empty artifact: {artifact}"

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    expected_codes = sorted(catalog["diagnosticCodes"])
    assert len(expected_codes) == 10

    projection = json.loads(PROJECTION_PATH.read_text(encoding="utf-8"))
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))

    entries = projection["entries"]
    assert projection["entry_count"] == 10
    assert [entry["id"] for entry in entries] == expected_codes
    assert projection["grants_execution_authority"] is False

    source_digest = _sha256_prefixed(CATALOG_PATH)
    for entry in entries:
        assert entry["source_kind"] == "artifact"
        assert entry["source_path"] == "errors/catalog.v1.json"
        assert entry["content_sha256"] == source_digest

    assert meta["projectionId"] == "WELLMAN_ERRORS_V1"
    assert meta["entryCount"] == 10
    assert meta["specSha256"] == _sha256_prefixed(SPEC_PATH)
    assert meta["artifactSha256"] == _sha256_prefixed(PROJECTION_PATH)

    toon_meta = [item for item in meta["extraArtifacts"] if item["format"] == "toon@1"]
    assert len(toon_meta) == 1
    assert toon_meta[0]["path"] == "src/registry/generated/wellman-errors-catalog.toon"
    assert toon_meta[0]["artifactSha256"] == _sha256_prefixed(TOON_PATH)

    toon_text = TOON_PATH.read_text(encoding="utf-8")
    for code in expected_codes:
        assert code in toon_text
