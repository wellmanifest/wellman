"""A dependency added by registration must not fail a repository by itself."""
import json

import pytest

from wellman.adoption import register
from wellman.runner import ConformanceRunner, _as_dependency

AUTH = "GOV-AUTH-LIFECYCLE-MISSING"
SECRETS = "GOV-SECRETS-MISSING"


def severities(root):
    """Apply the registration rule to both checks without the slow host checks of run_all."""
    runner = ConformanceRunner(root)
    registered = runner.validator.registered_requirements()
    return {
        finding.code: finding.severity
        for name, check in (("auth-lifecycle", runner.check_auth_lifecycle), ("secrets", runner.check_secrets))
        if f"wellmanifest/{name}" in registered
        for finding in _as_dependency(f"wellmanifest/{name}", registered, check())
    }


def require(root, *names):
    path = root / ".governance/standard-requirements.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema": "wellman.standard-requirements/v1", "profiles": [],
        "requirements": [{"id": f"wellmanifest/{name}", "minimumLevel": "S1"} for name in names],
    }), encoding="utf-8")


def test_full_check_reports_dependencies_of_an_adopted_standard_as_warnings(tmp_path):
    register(tmp_path, standards=["wellmanifest/plesk"])
    found = {f.code: f.severity for f in ConformanceRunner(tmp_path).run_all() if f.code in (AUTH, SECRETS)}
    assert found == {AUTH: "WARNING", SECRETS: "WARNING"}


@pytest.mark.parametrize("names, expected", [
    (("secrets",), {SECRETS: "ERROR"}),
    (("auth-lifecycle",), {AUTH: "ERROR"}),
    (("auth-lifecycle", "secrets"), {AUTH: "WARNING", SECRETS: "ERROR"}),
])
def test_direct_registration_stays_an_error(tmp_path, names, expected):
    require(tmp_path, *names)
    assert severities(tmp_path) == expected


def test_invalid_descriptor_of_a_dependency_stays_an_error(tmp_path):
    register(tmp_path, standards=["wellmanifest/plesk"])
    (tmp_path / ".governance/vault-manifest.json").write_text("{broken", encoding="utf-8")
    found = severities(tmp_path)
    assert SECRETS not in found
    assert {severity for code, severity in found.items() if code != AUTH} == {"ERROR"}


def test_single_standard_check_is_unchanged(tmp_path):
    register(tmp_path, standards=["wellmanifest/plesk"])
    assert [f.severity for f in ConformanceRunner(tmp_path).run_standard("wellmanifest/secrets") if f.code == SECRETS] == ["ERROR"]
