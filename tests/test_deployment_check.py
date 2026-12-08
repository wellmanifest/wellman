import hashlib
import json
from importlib import resources

import pytest

from wellman.deployment_check import _inspect_descriptor, inspect_deployment, inspect_service_update_policy, main


def examples():
    raw = resources.files("wellman.schemas").joinpath("deployment.schema.json").read_bytes()
    # wellmanifest/deployment 4b514d7, schemas/deployment.schema.json
    assert hashlib.sha256(raw).hexdigest() == "1b0c55e4288c21bb6fb21ae686204d274d01fe25dccc68a2b643c42f51f5d80e"
    return json.loads(raw)["examples"]


def service_update_examples():
    raw = resources.files("wellman.schemas").joinpath("service-update-policy.schema.json").read_bytes()
    # wellmanifest/deployment 7eb2f58, schemas/service-update-policy.schema.json
    assert hashlib.sha256(raw).hexdigest() == "5cd81d4d5d88c7fa3867333a6f6646b82abea7a9870bf4b0f817c7d8a6292932"
    return json.loads(raw)["examples"]


def test_missing_consumer_contract_even_with_dockerfile(tmp_path, capsys):
    (tmp_path / "Dockerfile").touch()
    assert main(["--root", str(tmp_path)]) == 1
    assert json.loads(capsys.readouterr().out)["findings"][0]["code"] == "GOV-DEPLOYMENT-CONTRACT-MISSING"
    (tmp_path / "deployment.json").write_text('{"target":{},"target":{}}')
    assert inspect_deployment(tmp_path)["findings"][0]["code"] == "GOV-DEPLOYMENT-CONTRACT-INVALID"


@pytest.mark.parametrize("index", [0, 1])
def test_canonical_examples_and_independently_resolved_binding(tmp_path, index):
    pytest.importorskip("jsonschema")
    definition = examples()[index]
    content = b"opaque independently resolved record"
    f = tmp_path / "resolved"
    f.write_bytes(content)
    ref = definition["target"]["bindingRef"]
    definition["target"]["bindingDigest"] = "sha256:" + hashlib.sha256(content).hexdigest()
    (tmp_path / "deployment.json").write_text(json.dumps(definition))
    assert inspect_deployment(tmp_path)["binding_status"] == "declared"
    good = inspect_deployment(tmp_path, ref, f)
    assert good["valid"] and good["binding_status"] == "digest_matches"
    assert good["deployment_authorized"] is False
    assert inspect_deployment(tmp_path, "other", f)["binding_status"] == "reference_mismatch"
    f.write_bytes(b"changed")
    assert inspect_deployment(tmp_path, ref, f)["binding_status"] == "digest_mismatch"
    f.unlink()
    assert not inspect_deployment(tmp_path, ref, f)["valid"]


def test_partial_binding_and_nonmonotonic_canary_are_reported(tmp_path):
    pytest.importorskip("jsonschema")
    path = tmp_path / "deployment.json"
    definition = examples()[0]
    del definition["target"]["bindingDigest"]
    path.write_text(json.dumps(definition))
    assert any("bindingDigest" in f["message"] for f in inspect_deployment(tmp_path)["findings"])
    definition = examples()[0]
    definition["strategy"].update(type="canary", stages=[40, 5, 100])
    path.write_text(json.dumps(definition))
    assert inspect_deployment(tmp_path)["findings"][0]["code"] == "GOV-DEPLOYMENT-CANARY-STAGES"


def test_automation_policy_posture_and_validator_guard(tmp_path):
    pytest.importorskip("jsonschema")
    path = tmp_path / "deployment.json"
    definition = examples()[0]
    definition["automation"] = {
        "mode": "auto-update-pull",
        "trigger": "validator-merge-receipt",
        "requireValidatorAttestation": True,
        "driftPolicy": "reconcile",
        "fleetTargets": [
            {"nodeRef": "nvidia-212", "runtime": "systemd", "bindingRef": "binding:oqllm-nvidia"},
            {"nodeRef": "orin-13", "runtime": "systemd", "bindingRef": "binding:oqllm-orin"},
        ],
        "guards": {"maxLoadRatio": 2.0, "minFreeDiskBytes": 1073741824, "rollbackOnHealthFail": True},
    }
    path.write_text(json.dumps(definition))
    report = inspect_deployment(tmp_path)
    assert report["valid"] is True
    assert report["automation"] == {
        "declared": True,
        "mode": "auto-update-pull",
        "trigger": "validator-merge-receipt",
        "requireValidatorAttestation": True,
        "driftPolicy": "reconcile",
        "targetCount": 2,
    }
    # Auto mode without Validator attestation MUST be rejected fail-closed.
    definition["automation"]["requireValidatorAttestation"] = False
    path.write_text(json.dumps(definition))
    bad = inspect_deployment(tmp_path)
    assert bad["valid"] is False
    assert bad["findings"][0]["code"] == "GOV-DEPLOYMENT-CONTRACT-INVALID"


def test_runner_auto_validates_deployment_json_when_present(tmp_path):
    import subprocess
    from wellman.runner import ConformanceRunner

    pytest.importorskip("jsonschema")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "manifest.json").write_text(
        json.dumps({"schema": "wellmanifest.manifest/v1", "standard": {"id": "wellmanifest/new-project", "version": "0.20.92"}}),
        encoding="utf-8",
    )
    definition = examples()[0]
    definition["automation"] = {
        "mode": "auto-update-pull",
        "trigger": "validator-merge-receipt",
        "requireValidatorAttestation": True,
        "driftPolicy": "reconcile",
        "fleetTargets": [{"nodeRef": "nvidia-212", "runtime": "systemd", "bindingRef": "binding:test"}],
        "guards": {"maxLoadRatio": 2.0, "minFreeDiskBytes": 1073741824, "rollbackOnHealthFail": True},
    }
    (tmp_path / "deployment.json").write_text(json.dumps(definition), encoding="utf-8")
    codes = [f.code for f in ConformanceRunner(tmp_path).run_all()]
    assert "GOV-DEPLOYMENT-CONTRACT-INVALID" not in codes

    definition["automation"]["requireValidatorAttestation"] = False
    (tmp_path / "deployment.json").write_text(json.dumps(definition), encoding="utf-8")
    bad_codes = [f.code for f in ConformanceRunner(tmp_path).run_all()]
    assert "GOV-DEPLOYMENT-CONTRACT-INVALID" in bad_codes


def test_service_update_policy_examples_and_integrated_posture(tmp_path):
    pytest.importorskip("jsonschema")
    (tmp_path / "deployment.json").write_text(json.dumps(examples()[0]), encoding="utf-8")
    without = inspect_deployment(tmp_path)
    assert without["valid"] is True
    assert without["service_update_policy"] == {"declared": False}

    # Index 0: single-unit reconciler-timer + immutable-symlink
    policy_0 = service_update_examples()[0]
    (tmp_path / "service-update-policy.json").write_text(json.dumps(policy_0), encoding="utf-8")
    standalone_0 = inspect_service_update_policy(tmp_path, required=True)
    assert standalone_0["declared"] is True
    assert standalone_0["valid"] is True
    assert standalone_0["posture"] == {
        "declared": True,
        "valid": True,
        "mode": "immutable-symlink",
        "trigger": "reconciler-timer",
        "coupling": "single-unit",
        "componentCount": 1,
        "dependentPinCount": 0,
    }
    combined_0 = inspect_deployment(tmp_path)
    assert combined_0["valid"] is True
    assert combined_0["service_update_policy"] == standalone_0["posture"]

    # Index 1: coupled-atomic-group + dependentPins
    policy_1 = service_update_examples()[1]
    (tmp_path / "service-update-policy.json").write_text(json.dumps(policy_1), encoding="utf-8")
    combined_1 = inspect_deployment(tmp_path)
    assert combined_1["valid"] is True
    assert combined_1["service_update_policy"] == {
        "declared": True,
        "valid": True,
        "mode": "immutable-slot",
        "trigger": "validator-merge-receipt",
        "coupling": "coupled-atomic-group",
        "componentCount": 2,
        "dependentPinCount": 2,
    }


def test_service_update_policy_schema_and_semantic_rejections(tmp_path):
    pytest.importorskip("jsonschema")
    missing = inspect_service_update_policy(tmp_path, required=True)
    assert missing["valid"] is False
    assert missing["declared"] is False
    assert missing["findings"][0]["code"] == "GOV-SERVICE-UPDATE-CONTRACT-MISSING"

    policy_file = tmp_path / "service-update-policy.json"
    # Duplicate JSON keys rejected unambiguously
    policy_file.write_text('{"serviceId":"a","serviceId":"b"}', encoding="utf-8")
    assert inspect_service_update_policy(tmp_path)["findings"][0]["code"] == "GOV-SERVICE-UPDATE-CONTRACT-INVALID"

    mutators = [
        lambda p: p["releaseBoundary"].__setitem__("mutableCheckoutExecutionForbidden", False),
        lambda p: p["releaseBoundary"].__setitem__("rawGitHookRestartForbidden", False),
        lambda p: p["trigger"].__setitem__("requireSourceAttestation", False),
        lambda p: p["releaseGroup"].__setitem__("mismatchBehavior", "silent-ignore"),
        lambda p: p["telemetry"].__setitem__("isolatedEventSinkRequired", False),
        lambda p: p.__setitem__("rawShellCommand", "git pull && systemctl restart"),
    ]
    for mutate in mutators:
        candidate = json.loads(json.dumps(service_update_examples()[0]))
        mutate(candidate)
        policy_file.write_text(json.dumps(candidate), encoding="utf-8")
        res = inspect_service_update_policy(tmp_path, required=True)
        assert res["valid"] is False
        assert res["findings"][0]["code"] == "GOV-SERVICE-UPDATE-CONTRACT-INVALID"

    # Semantic: duplicate component ID
    dup_comp = json.loads(json.dumps(service_update_examples()[1]))
    dup_comp["releaseGroup"]["components"][1]["id"] = dup_comp["releaseGroup"]["components"][0]["id"]
    policy_file.write_text(json.dumps(dup_comp), encoding="utf-8")
    assert inspect_service_update_policy(tmp_path)["findings"][0]["code"] == "GOV-SERVICE-UPDATE-DUPLICATE-COMPONENT"

    # Semantic: no role="primary" component
    no_primary = json.loads(json.dumps(service_update_examples()[0]))
    no_primary["releaseGroup"]["components"][0]["role"] = "peer"
    policy_file.write_text(json.dumps(no_primary), encoding="utf-8")
    assert inspect_service_update_policy(tmp_path)["findings"][0]["code"] == "GOV-SERVICE-UPDATE-NO-PRIMARY"

    # Semantic: duplicate dependentPin ID
    dup_pin = json.loads(json.dumps(service_update_examples()[1]))
    dup_pin["dependentPins"][1]["id"] = dup_pin["dependentPins"][0]["id"]
    policy_file.write_text(json.dumps(dup_pin), encoding="utf-8")
    assert inspect_service_update_policy(tmp_path)["findings"][0]["code"] == "GOV-SERVICE-UPDATE-DUPLICATE-PIN"


def test_invalid_service_update_policy_fails_descriptor_without_duplicate_findings(tmp_path):
    pytest.importorskip("jsonschema")
    (tmp_path / "deployment.json").write_text(json.dumps(examples()[0]), encoding="utf-8")
    bad_policy = json.loads(json.dumps(service_update_examples()[0]))
    bad_policy["releaseBoundary"]["mutableCheckoutExecutionForbidden"] = False
    (tmp_path / "service-update-policy.json").write_text(json.dumps(bad_policy), encoding="utf-8")

    definition, desc_findings = _inspect_descriptor(tmp_path)
    assert definition is not None
    assert len(desc_findings) == 1
    assert desc_findings[0].code == "GOV-SERVICE-UPDATE-CONTRACT-INVALID"

    report = inspect_deployment(tmp_path)
    assert report["valid"] is False
    assert report["service_update_policy"] == {"declared": True, "valid": False}
    assert len(report["findings"]) == 1
    assert report["findings"][0]["code"] == "GOV-SERVICE-UPDATE-CONTRACT-INVALID"
