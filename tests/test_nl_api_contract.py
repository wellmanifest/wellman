import copy
import json

import pytest
from jsonschema import ValidationError

from wellman.nl_api_contract import _load, check_cases, main

OPS = {"change": {"readOnly": False, "parameters": [
    {"name": "count", "type": "integer", "required": True}]}}
PLAN = {"status": "proposed", "operation": "change", "effect": "write",
        "arguments": {"count": 1}, "execution_allowed": False}


def sample(plan):
    return {"surfaces": ["cli", "python"], "cases": [
        {"expected": plan, "observed": {"cli": copy.deepcopy(plan), "python": copy.deepcopy(plan)}}]}


def test_plans():
    assert check_cases(sample(PLAN), OPS) == 1
    assert check_cases(sample({"status": "clarify", "execution_allowed": False}), OPS) == 1


@pytest.mark.parametrize("change", [{"arguments": {"count": True}}, {"operation": "tick"},
                                    {"effect": "read"}, {"execution_allowed": True}])
def test_one_surface_drift(change):
    doc = sample(PLAN)
    doc["cases"][0]["observed"]["python"].update(change)
    with pytest.raises(ValueError):
        check_cases(doc, OPS)


@pytest.mark.parametrize("change", [{"arguments": {}}, {"effect": "read"}, {"execution_allowed": True},
                                    {"status": "blocked"}, {"arguments": {"count": True}}])
def test_identical_wrong_plans(change):
    with pytest.raises((ValueError, ValidationError)):
        check_cases(sample(dict(PLAN, **change)), OPS)


def test_missing_surface():
    doc = sample(PLAN)
    del doc["cases"][0]["observed"]["cli"]
    with pytest.raises(ValueError):
        check_cases(doc, OPS)


def test_pins_and_duplicate_keys(tmp_path, capsys):
    file = tmp_path / "input.json"
    file.write_text('{"a":1,"a":2}')
    with pytest.raises(ValueError):
        _load(file)
    file.write_text('{"secret":"not-for-logs"}')
    with pytest.raises(ValueError):
        _load(file, "0" * 64)
    assert main(["--registry", str(file), "--standard-root", str(tmp_path)]) == 1
    result = capsys.readouterr().out
    assert not json.loads(result)["valid"] and "not-for-logs" not in result
