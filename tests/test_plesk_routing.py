"""Repositories deployed to Plesk receive wellmanifest/plesk without a manual list."""
import json
import subprocess

import pytest

from wellman.adoption import recommend, register
from wellman.plesk_pack_checker import plesk_deployment_evidence
from wellman.validator import StandardsValidator

MISSING = "GOV-PLESK-STANDARD-MISSING"


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def ids(result):
    return {item["id"] for item in result["registration"]["requirements"]}


@pytest.mark.parametrize("rel, text", [
    ("deploy/publish-plesk.sh", "#!/bin/sh\nrsync app plesk:\n"),
    ("scripts/deploy-plesk.py", "print('deploy')\n"),
    ("infra/deploy/plesk-project.yaml", "schema: wellmanifest.plesk/project/v1\nproject: demo\n"),
    ("deploy/demo.plesk-project.yaml", "# note\nschema: 'wellmanifest.plesk/project/v1'  # pinned\n"),
    ("deployment.json", json.dumps({"target": {"bindingRef": "plesk:host.example:site.example"}})),
])
def test_declared_deployment_adds_the_standard_and_its_dependencies(tmp_path, rel, text):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    write(tmp_path, rel, text)
    assert {"wellmanifest/plesk", "wellmanifest/secrets", "wellmanifest/logs"} <= ids(register(tmp_path, dry_run=True))
    row = next(r for r in recommend(tmp_path)["recommendations"] if r["id"] == "wellmanifest/plesk")
    assert any(rel in reason for reason in row["reasons"])


@pytest.mark.parametrize("rel, text", [
    ("README.md", "Deployed with Plesk\n"),
    ("templates/plesk-project.yaml", "schema: wellmanifest.plesk/project/v1\n"),
    ("examples/deploy/publish-plesk.sh", "echo example\n"),
    ("src/app/plesk_deploy.py", "x = 1\n"),
    ("deploy/publish-plesk.sh", "\n"),
    ("deploy/plesk-project.yaml", "schema: other/v1\n"),
    ("deployment.json", json.dumps({"target": {"bindingRef": "docker:host.example"}})),
    ("deployment.json", json.dumps({"target": "plesk:host"})),
    ("deployment.json", "{broken"),
])
def test_mentions_and_other_targets_do_not_route(tmp_path, rel, text):
    write(tmp_path, rel, text)
    assert plesk_deployment_evidence(tmp_path) == []
    assert "wellmanifest/plesk" not in ids(register(tmp_path, dry_run=True))


def test_symlinked_evidence_is_ignored(tmp_path):
    outside = tmp_path / "outside"
    write(outside, "publish-plesk.sh", "echo x\n")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "deploy").symlink_to(outside, target_is_directory=True)
    assert plesk_deployment_evidence(root) == []


def test_check_warns_until_the_requirement_is_registered(tmp_path):
    write(tmp_path, "deploy/publish-plesk.sh", "echo deploy\n")

    def found():
        return [f for f in StandardsValidator(tmp_path).validate_required_standards() if f.code == MISSING]

    before = found()
    assert [f.severity for f in before] == ["WARNING"]
    assert "deploy/publish-plesk.sh" in before[0].message
    register(tmp_path)
    assert found() == []


def test_registration_keeps_existing_entries(tmp_path):
    write(tmp_path, "deploy/publish-plesk.sh", "echo deploy\n")
    write(tmp_path, ".governance/standard-requirements.json", json.dumps({
        "schema": "wellman.standard-requirements/v1", "profiles": ["baseline"],
        "requirements": [{"id": "wellmanifest/plesk", "minimumLevel": "S3", "note": "kept"}],
    }))
    register(tmp_path)
    data = json.loads((tmp_path / ".governance/standard-requirements.json").read_text(encoding="utf-8"))
    assert {"id": "wellmanifest/plesk", "minimumLevel": "S3", "note": "kept"} in data["requirements"]


def plesk_findings(root):
    return [(f.code, f.severity) for f in StandardsValidator(root).validate_required_standards()
            if f.code.startswith("GOV-PLESK")]


def test_unregistered_deployment_gets_one_warning_and_no_error(tmp_path):
    write(tmp_path, "deploy/publish-plesk.sh", "echo deploy\n")
    assert plesk_findings(tmp_path) == [(MISSING, "WARNING")]


def test_registered_deployment_without_a_contract_is_a_warning(tmp_path):
    write(tmp_path, "deploy/publish-plesk.sh", "echo deploy\n")
    register(tmp_path)
    assert plesk_findings(tmp_path) == [("GOV-PLESK-MISSING", "WARNING")]


def test_requirement_without_deployment_or_contract_stays_an_error(tmp_path):
    write(tmp_path, ".governance/standard-requirements.json", json.dumps({
        "schema": "wellman.standard-requirements/v1", "profiles": [],
        "requirements": [{"id": "wellmanifest/plesk", "minimumLevel": "S1"}],
    }))
    assert plesk_findings(tmp_path) == [("GOV-PLESK-MISSING", "ERROR")]


def test_required_standard_checks_the_contract(tmp_path):
    write(tmp_path, "deploy/publish-plesk.sh", "echo deploy\n")
    register(tmp_path)
    write(tmp_path, ".governance/plesk.json", json.dumps({"schema": "wellmanifest.plesk/operation/v1"}))
    codes = {f.code for f in StandardsValidator(tmp_path).validate_required_standards()}
    assert "GOV-PLESK-CONTRACT-INVALID" in codes
