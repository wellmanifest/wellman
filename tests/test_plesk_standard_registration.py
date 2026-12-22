"""Tests for wellmanifest/plesk catalog registration (PLF-29708)."""

from __future__ import annotations

from wellman.applicability import CAPABILITIES, RULES
from wellman.registry import STANDARDS_CATALOG, expand_standard_dependencies, get_standard


def test_plesk_registered_with_alias_capability_and_schemas() -> None:
    assert "wellmanifest/plesk" in STANDARDS_CATALOG
    pack = get_standard("plesk")
    assert pack is not None
    assert pack.id == "wellmanifest/plesk"
    assert pack.owner == "wellmanifest/plesk"
    assert pack.minimum_level == "S1"
    assert pack.execution_model == "local-conformance"
    assert pack.schemas == [
        "schemas/plesk-operation.v1.json",
        "schemas/plesk-project.v1.json",
    ]
    assert pack.docs_url == "https://github.com/wellmanifest/plesk"
    assert CAPABILITIES["plesk"] == "infra:plesk-operations"
    assert "wellmanifest/plesk" in RULES

    expanded = expand_standard_dependencies(["wellmanifest/plesk"])
    assert "wellmanifest/plesk" in expanded
    assert "wellmanifest/secrets" in expanded
    assert "wellmanifest/logs" in expanded
