import json
import subprocess
from pathlib import Path

from wellman.runner import ConformanceRunner
from wellman.uribus_check import REQUIRED_ROUTE_FAMILIES, URIBUS_PROFILE_SCHEMA, validate_uribus_autonomy_profile


def _valid_profile():
    return {
        "schema": URIBUS_PROFILE_SCHEMA,
        "version": "1.0.0",
        "extendsProfile": "wellmanifest.logs/uritime-integration-profile/v1",
        "busArchitecture": {
            "uriScheme": "proc",
            "canonicalPrefix": "proc://uribus/",
            "requirePlanToLogPair": True,
            "forbidDirectUrtlogBypass": True,
            "requireSharedHostLedger": True,
            "forbidIsolatedContainerLedger": True,
            "requireBucketedIdempotencyForPolls": True,
            "minReadPollIdempotencyWindowSec": 60,
        },
        "routeFamilies": {
            "requiredFamilies": sorted(REQUIRED_ROUTE_FAMILIES),
            "canonicalCoreRoutes": ["proc://uribus/system/ping"],
            "forbiddenBusRoutes": ["proc://uribus/brief/get"],
            "forbidHandlerShadowing": True,
        },
        "accessAndDelegation": {
            "accessContextFailClosed": True,
            "requireExplicitRoleAllowlist": True,
            "forbidWildcardRoles": True,
            "requireCryptographicGrantVerification": True,
            "requireRevocationSync": True,
            "vaultRedactionDefault": True,
            "forbidUnboundReplay": True,
        },
        "storageAndCqrs": {
            "hotStoreMode": "sqlite-wal-or-lmdb",
            "cqrsReplicatorReadOnly": True,
            "requireHashChainVerificationOnReplicate": True,
            "requireAtomicWatermark": True,
            "forbidDirectSqliteMutationByConsumers": True,
        },
        "autonomyBoundaries": {
            "busGrantsExecutionAuthority": False,
            "busGrantsLeaseAuthority": False,
            "busGrantsMergeAuthority": False,
            "requireIndependentValidatorForMerge": True,
            "recordHumanOverrideDistinctly": True,
        },
        "verification": {
            "requireNegativeBoundaryTests": True,
            "requirePlanToLogRatioTests": True,
            "requireLiveSmokeVerification": True,
            "forbidPytestMarkSkip": True,
            "forbidSecretLikeTestLiterals": True,
        },
    }


def _write_profile(root: Path, data):
    contracts = root / "contracts"
    contracts.mkdir(parents=True, exist_ok=True)
    path = contracts / "uribus-autonomy.profile.v1.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_absent_profile_returns_no_findings(tmp_path):
    assert validate_uribus_autonomy_profile(tmp_path) == []


def test_valid_uribus_autonomy_profile_passes(tmp_path):
    _write_profile(tmp_path, _valid_profile())
    assert validate_uribus_autonomy_profile(tmp_path) == []


def test_malformed_json_reports_invalid(tmp_path):
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    (contracts / "uribus-autonomy.profile.v1.json").write_text('{"a":1,"a":2}', encoding="utf-8")
    findings = validate_uribus_autonomy_profile(tmp_path)
    assert [f.code for f in findings] == ["GOV-URIBUS-PROFILE-INVALID"]


def test_wrong_scheme_and_missing_family_and_open_access_fail(tmp_path):
    profile = _valid_profile()
    profile["busArchitecture"]["uriScheme"] = "http"
    profile["busArchitecture"]["canonicalPrefix"] = "http://uribus/"
    profile["routeFamilies"]["requiredFamilies"].remove("device")
    profile["accessAndDelegation"]["accessContextFailClosed"] = False
    _write_profile(tmp_path, profile)
    codes = [f.code for f in validate_uribus_autonomy_profile(tmp_path)]
    assert codes.count("GOV-URIBUS-PROFILE-INVALID") >= 4


def test_forbidden_route_leak_and_authority_escalation_report_boundary_violation(tmp_path):
    profile = _valid_profile()
    profile["routeFamilies"]["canonicalCoreRoutes"].append("proc://uribus/brief/get")
    profile["autonomyBoundaries"]["busGrantsMergeAuthority"] = True
    _write_profile(tmp_path, profile)
    codes = {f.code for f in validate_uribus_autonomy_profile(tmp_path)}
    assert "GOV-URIBUS-BOUNDARY-VIOLATION" in codes


def test_runner_auto_checks_uribus_profile_when_present(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "manifest.json").write_text(
        json.dumps({"schema": "wellmanifest.manifest/v1", "standard": {"id": "wellmanifest/new-project", "version": "0.20.92"}}),
        encoding="utf-8",
    )
    profile = _valid_profile()
    profile["autonomyBoundaries"]["busGrantsMergeAuthority"] = True
    _write_profile(tmp_path, profile)
    codes = {f.code for f in ConformanceRunner(tmp_path).run_all()}
    assert "GOV-URIBUS-BOUNDARY-VIOLATION" in codes
