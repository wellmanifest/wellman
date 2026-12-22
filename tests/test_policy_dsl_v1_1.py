"""Tests for Policy DSL v1.1 support in bundled policy_dsl_check.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from wellman.runner import ConformanceRunner
from wellman.uri import UriInvocationError, uri

V1_1_DOC = """\
DOCUMENT REGISTRY_DEMO
VERSION 1
LANGUAGE PL
MODE STRICT
PURPOSE "Policy DSL v1.1 conformance test fixture"
POLICY "wellmanifest.registry/policy/v1"

ALLOWED_READ_EFFECTS = ["pure", "read"]
MAX_ITEMS = 16

SOURCE DOCKURI_FUNCTIONS
  KIND = "uri-function"
  ADAPTER = "dockuri-manifest@v2"
  ROOTS = ["dockuri/**/dockuri.yaml"]
END

PROJECTION POA_MENU_V1
  SCHEMA = "wellmanifest.poa/registry/v1"
  OUTPUT = "generated/poa-registry.json"
  MAX_ENTRIES : INTEGER = MAX_ITEMS
END

PROFILE STRICT_HOST
  MODE = "enforced"
END

DEFAULTS REGISTRY_DEFAULTS
  PIN_MODE = "content-sha256"
END

RULE REG-URI-001 TYPE REQUIRED
WHEN SOURCE.KIND = "uri-function" AND ENTRY.URI STARTS_WITH "proc://" AND ENTRY.PATH GLOB "*.yaml" AND ENTRY.INPUT_SCHEMA != NULL
DO INCLUDE TARGET = POA_MENU_V1 TAG = "runtime:dockuri"

RULE REG-POA-001 TYPE REQUIRED
WHEN ENTRY.EFFECTS SUBSET ALLOWED_READ_EFFECTS
DO REQUIRE HAS_FIELDS(ENTRY, ["scope_uri"])
DO INCLUDE TARGET = "poa_v1"

ASSERT UNIQUE(POA_MENU_V1, "uri")
ASSERT COUNT(POA_MENU_V1) <= MAX_ITEMS
ASSERT ALL_HAVE(POA_MENU_V1, ["source_id", "effects"])
"""


@pytest.fixture(autouse=True)
def _reset_policy_dsl_module() -> None:
    sys.modules.pop("_wellman_uri_policy_dsl", None)


def test_policy_dsl_v1_1_validate_and_audit(tmp_path: Path) -> None:
    env = uri("proc://policy-dsl/validate", {"source": V1_1_DOC})
    assert env["ok"] is True
    assert env["result"]["valid"] is True

    policy_file = tmp_path / "registry-v1_1.policy"
    policy_file.write_text(V1_1_DOC, encoding="utf-8")
    audit = uri("proc://policy-dsl/audit", {"path": str(policy_file)})
    assert audit["ok"] is True
    assert audit["result"]["findings"] == []


def test_runner_policy_dsl_v1_1_examples_and_invalid(tmp_path: Path) -> None:
    valid_path = tmp_path / "examples" / "valid" / "registry-v1_1.policy"
    valid_path.parent.mkdir(parents=True)
    valid_path.write_text(V1_1_DOC, encoding="utf-8")

    runner = ConformanceRunner(tmp_path)
    assert runner.run_standard("wellmanifest/policy-dsl") == []

    invalid_path = tmp_path / "bad.policy"
    invalid_path.write_text("DOCUMENT BAD\nUNKNOWN_DIRECTIVE 1\n", encoding="utf-8")
    findings = runner.run_standard("wellmanifest/policy-dsl")
    assert any(f.code == "GOV-POLICY-DSL-INVALID" for f in findings)

    with pytest.raises(UriInvocationError):
        uri("proc://policy-dsl/validate", {"source": "DOCUMENT BAD\nUNKNOWN_DIRECTIVE 1\n"})
