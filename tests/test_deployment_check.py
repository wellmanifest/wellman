import hashlib
import json
from importlib import resources

import pytest

from wellman.deployment_check import inspect_deployment, main


def examples():
    raw = resources.files("wellman.schemas").joinpath("deployment.schema.json").read_bytes()
    # wellmanifest/deployment 4b514d7, schemas/deployment.schema.json
    assert hashlib.sha256(raw).hexdigest() == "1b0c55e4288c21bb6fb21ae686204d274d01fe25dccc68a2b643c42f51f5d80e"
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
