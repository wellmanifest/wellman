"""Tests for wellmanifest/registry catalog registration (PLF-29709, #193)."""

from __future__ import annotations

from wellman.applicability import CAPABILITIES, RULES
from wellman.registry import STANDARDS_CATALOG, expand_standard_dependencies, get_standard


def test_registry_registered_with_alias_schemas_and_dependencies() -> None:
    assert "wellmanifest/registry" in STANDARDS_CATALOG
    pack = get_standard("registry")
    assert pack is not None
    assert pack.id == "wellmanifest/registry"
    assert pack.owner == "wellmanifest/registry"
    assert pack.minimum_level == "S1"
    assert pack.execution_model == "local-conformance"
    assert pack.schemas == [
        "schemas/registry-spec.schema.json",
        "schemas/registry-projection.schema.json",
        "schemas/registry-sidecar.schema.json",
    ]
    assert pack.docs_url == "https://github.com/wellmanifest/registry"
    assert CAPABILITIES["registry"] == "contract:registry-dsl"
    assert "wellmanifest/registry" in RULES

    expanded = expand_standard_dependencies(["wellmanifest/registry"])
    assert "wellmanifest/registry" in expanded
    assert "wellmanifest/dsl" in expanded
    assert "wellmanifest/policy-dsl" in expanded
    assert "wellmanifest/new-project" in expanded
