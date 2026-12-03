"""Validate wellmanifest.logs/uribus-autonomy-profile/v1 contracts offline."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from wellman.validator import Finding

URIBUS_PROFILE_SCHEMA = "wellmanifest.logs/uribus-autonomy-profile/v1"
URIBUS_PROFILE_CANDIDATES: Tuple[str, ...] = (
    "contracts/uribus-autonomy.profile.v1.json",
    ".governance/uribus-autonomy.profile.v1.json",
    "uribus-autonomy.profile.v1.json",
)
REQUIRED_ROUTE_FAMILIES = frozenset({
    "system",
    "permissions",
    "delegation",
    "registry",
    "task",
    "decision",
    "eval",
    "telemetry",
    "sandbox",
    "device",
    "app",
    "code",
})
FORBIDDEN_BRIEF_ROUTE = "proc://uribus/brief/get"


def _unique_map(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate property: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"non-JSON constant: {value}")


def find_uribus_profile(root: Path) -> Optional[Path]:
    """Return the first declared UriBus autonomy profile path under root, if any."""
    for rel_path in URIBUS_PROFILE_CANDIDATES:
        candidate = root / rel_path
        if candidate.is_file():
            return candidate
    return None


def _check_bool_flags(
    section: Any,
    expected: Dict[str, bool],
    section_name: str,
    code: str,
    rel_path: str,
    findings: List[Finding],
) -> None:
    if not isinstance(section, dict):
        findings.append(Finding(
            code=code,
            message=f"UriBus autonomy section '{section_name}' must be a JSON object.",
            severity="ERROR",
            path=rel_path,
            remediation="Define the required UriBus autonomy contract section.",
        ))
        return
    for key, want in expected.items():
        if section.get(key) is not want:
            findings.append(Finding(
                code=code,
                message=f"UriBus autonomy field '{section_name}.{key}' must be {want!r}.",
                severity="ERROR",
                path=rel_path,
                remediation=f"Set '{section_name}.{key}' to {want!r} per wellmanifest.logs/uribus-autonomy-profile/v1.",
            ))


def _validate_bus_architecture(profile: Dict[str, Any], rel_path: str, findings: List[Finding]) -> None:
    bus = profile.get("busArchitecture")
    _check_bool_flags(
        bus,
        {
            "requirePlanToLogPair": True,
            "forbidDirectUrtlogBypass": True,
            "requireSharedHostLedger": True,
            "forbidIsolatedContainerLedger": True,
            "requireBucketedIdempotencyForPolls": True,
        },
        "busArchitecture",
        "GOV-URIBUS-PROFILE-INVALID",
        rel_path,
        findings,
    )
    if not isinstance(bus, dict):
        return
    if bus.get("uriScheme") != "proc":
        findings.append(Finding(
            code="GOV-URIBUS-PROFILE-INVALID",
            message="UriBus autonomy field 'busArchitecture.uriScheme' must be 'proc'.",
            severity="ERROR",
            path=rel_path,
            remediation="Set 'busArchitecture.uriScheme' to 'proc'.",
        ))
    if bus.get("canonicalPrefix") != "proc://uribus/":
        findings.append(Finding(
            code="GOV-URIBUS-PROFILE-INVALID",
            message="UriBus autonomy field 'busArchitecture.canonicalPrefix' must be 'proc://uribus/'.",
            severity="ERROR",
            path=rel_path,
            remediation="Set 'busArchitecture.canonicalPrefix' to 'proc://uribus/'.",
        ))
    window = bus.get("minReadPollIdempotencyWindowSec")
    if isinstance(window, bool) or not isinstance(window, int) or window < 60:
        findings.append(Finding(
            code="GOV-URIBUS-PROFILE-INVALID",
            message="UriBus autonomy field 'busArchitecture.minReadPollIdempotencyWindowSec' must be an integer >= 60.",
            severity="ERROR",
            path=rel_path,
            remediation="Set 'busArchitecture.minReadPollIdempotencyWindowSec' to at least 60.",
        ))


def _validate_route_families(profile: Dict[str, Any], rel_path: str, findings: List[Finding]) -> None:
    rf = profile.get("routeFamilies")
    _check_bool_flags(
        rf,
        {"forbidHandlerShadowing": True},
        "routeFamilies",
        "GOV-URIBUS-PROFILE-INVALID",
        rel_path,
        findings,
    )
    if not isinstance(rf, dict):
        return
    families = rf.get("requiredFamilies")
    if not isinstance(families, list) or not all(isinstance(item, str) for item in families):
        findings.append(Finding(
            code="GOV-URIBUS-PROFILE-INVALID",
            message="UriBus autonomy field 'routeFamilies.requiredFamilies' must be a list of strings.",
            severity="ERROR",
            path=rel_path,
            remediation="Declare all 12 required UriBus route families.",
        ))
    else:
        missing = sorted(REQUIRED_ROUTE_FAMILIES - set(families))
        if missing:
            findings.append(Finding(
                code="GOV-URIBUS-PROFILE-INVALID",
                message=f"UriBus autonomy profile is missing required route families: {', '.join(missing)}.",
                severity="ERROR",
                path=rel_path,
                remediation="Add all required route families to 'routeFamilies.requiredFamilies'.",
            ))

    forbidden = rf.get("forbiddenBusRoutes")
    core = rf.get("canonicalCoreRoutes")
    if not isinstance(forbidden, list) or FORBIDDEN_BRIEF_ROUTE not in forbidden:
        findings.append(Finding(
            code="GOV-URIBUS-BOUNDARY-VIOLATION",
            message=f"UriBus autonomy profile must forbid '{FORBIDDEN_BRIEF_ROUTE}' in 'routeFamilies.forbiddenBusRoutes'.",
            severity="ERROR",
            path=rel_path,
            remediation=f"Include '{FORBIDDEN_BRIEF_ROUTE}' in 'routeFamilies.forbiddenBusRoutes'.",
        ))
    if isinstance(forbidden, list) and isinstance(core, list):
        overlap = sorted(set(str(r) for r in core) & set(str(r) for r in forbidden))
        if overlap:
            findings.append(Finding(
                code="GOV-URIBUS-BOUNDARY-VIOLATION",
                message=f"Forbidden UriBus route(s) leaked into canonicalCoreRoutes: {', '.join(overlap)}.",
                severity="ERROR",
                path=rel_path,
                remediation="Remove forbidden routes from 'routeFamilies.canonicalCoreRoutes'.",
            ))


def validate_uribus_autonomy_profile(root: Path) -> List[Finding]:
    """Validate a repository's UriBus autonomy profile when declared."""
    profile_path = find_uribus_profile(root)
    if profile_path is None:
        return []
    rel_path = str(profile_path.relative_to(root))
    try:
        raw = profile_path.read_text(encoding="utf-8")
        profile = json.loads(raw, object_pairs_hook=_unique_map, parse_constant=_invalid_constant)
        if not isinstance(profile, dict):
            raise ValueError("root must be an object")
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        return [Finding(
            code="GOV-URIBUS-PROFILE-INVALID",
            message=f"Cannot read an unambiguous UriBus autonomy profile: {exc}",
            severity="ERROR",
            path=rel_path,
            remediation="Ensure valid JSON without duplicate keys or non-standard constants.",
        )]

    findings: List[Finding] = []
    if profile.get("schema") != URIBUS_PROFILE_SCHEMA:
        findings.append(Finding(
            code="GOV-URIBUS-PROFILE-INVALID",
            message=f"UriBus autonomy profile schema must be '{URIBUS_PROFILE_SCHEMA}'.",
            severity="ERROR",
            path=rel_path,
            remediation=f"Set 'schema' to '{URIBUS_PROFILE_SCHEMA}'.",
        ))

    _validate_bus_architecture(profile, rel_path, findings)
    _validate_route_families(profile, rel_path, findings)
    _check_bool_flags(
        profile.get("accessAndDelegation"),
        {
            "accessContextFailClosed": True,
            "requireExplicitRoleAllowlist": True,
            "forbidWildcardRoles": True,
            "requireCryptographicGrantVerification": True,
            "requireRevocationSync": True,
            "vaultRedactionDefault": True,
            "forbidUnboundReplay": True,
        },
        "accessAndDelegation",
        "GOV-URIBUS-PROFILE-INVALID",
        rel_path,
        findings,
    )
    _check_bool_flags(
        profile.get("storageAndCqrs"),
        {
            "cqrsReplicatorReadOnly": True,
            "requireHashChainVerificationOnReplicate": True,
            "requireAtomicWatermark": True,
            "forbidDirectSqliteMutationByConsumers": True,
        },
        "storageAndCqrs",
        "GOV-URIBUS-PROFILE-INVALID",
        rel_path,
        findings,
    )
    _check_bool_flags(
        profile.get("autonomyBoundaries"),
        {
            "busGrantsExecutionAuthority": False,
            "busGrantsLeaseAuthority": False,
            "busGrantsMergeAuthority": False,
            "requireIndependentValidatorForMerge": True,
            "recordHumanOverrideDistinctly": True,
        },
        "autonomyBoundaries",
        "GOV-URIBUS-BOUNDARY-VIOLATION",
        rel_path,
        findings,
    )
    _check_bool_flags(
        profile.get("verification"),
        {
            "requireNegativeBoundaryTests": True,
            "requirePlanToLogRatioTests": True,
            "requireLiveSmokeVerification": True,
            "forbidPytestMarkSkip": True,
            "forbidSecretLikeTestLiterals": True,
        },
        "verification",
        "GOV-URIBUS-PROFILE-INVALID",
        rel_path,
        findings,
    )
    return findings
