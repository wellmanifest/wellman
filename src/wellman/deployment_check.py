"""Inspect a WellManifest deployment descriptor and independently identified binding offline."""
from __future__ import annotations

import argparse
import hashlib
import json
from importlib import resources
from pathlib import Path
from typing import Optional

from .validator import Finding


def _unique_map(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate property")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError("non-JSON constant")


def _load_and_validate_json(
    root: Path,
    filename: str,
    schema_name: str,
    *,
    missing_code: str,
    missing_msg: str,
    missing_remediation: str,
    invalid_code: str,
    invalid_label: str,
    invalid_remediation: str,
    optional: bool = False,
):
    """Read a <=1 MiB unambiguous JSON object and validate it against a bundled Draft 2020-12 schema."""
    try:
        with (root / filename).open("rb") as stream:
            raw = stream.read(1_048_577)
        if len(raw) > 1_048_576:
            raise ValueError("oversized descriptor")
        document = json.loads(raw, object_pairs_hook=_unique_map, parse_constant=_invalid_constant)
    except FileNotFoundError:
        if optional:
            return None, []
        return None, [Finding(missing_code, missing_msg, path=filename, remediation=missing_remediation)]
    except (OSError, ValueError, RecursionError):
        return None, [Finding(invalid_code, f"Cannot read an unambiguous {invalid_label} JSON object.",
                              path=filename, remediation="Check readability, JSON syntax, duplicate keys and the 1 MiB limit.")]
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        return None, [Finding("GOV-DEPLOYMENT-CHECKER-UNAVAILABLE", "Draft 2020-12 schema validation is unavailable.",
                              remediation="Install jsonschema 4.x in the environment running this inspection.")]
    # The upstream schema is part of this package. All its references are local.
    schema = json.loads(resources.files("wellman.schemas").joinpath(schema_name).read_bytes())
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    findings = []
    for error in validator.iter_errors(document):
        location = ".".join(str(part) for part in error.absolute_path) or "root"
        if error.validator == "required" and isinstance(error.instance, dict):
            missing = sorted(set(error.validator_value) - error.instance.keys())
            location += "." + ",".join(missing)
        finding = Finding(invalid_code, f"{invalid_label} field {location} fails the {error.validator} constraint.",
                          path=filename, remediation=invalid_remediation)
        if finding not in findings:
            findings.append(finding)
        if len(findings) == 20:
            break
    if findings:
        return None, findings
    return document, []


def _duplicate_ids(items) -> list[str]:
    seen = set()
    duplicates = []
    for item in items:
        item_id = item["id"]
        if item_id in seen and item_id not in duplicates:
            duplicates.append(item_id)
        seen.add(item_id)
    return duplicates


def _inspect_service_update_policy(root: Path, filename: str = "service-update-policy.json", *, required: bool = False):
    """Validate an optional or required wellmanifest.service-update-policy/v1 companion document."""
    policy, findings = _load_and_validate_json(
        root,
        filename,
        "service-update-policy.schema.json",
        missing_code="GOV-SERVICE-UPDATE-CONTRACT-MISSING",
        missing_msg=f"Companion {filename} is missing.",
        missing_remediation="Declare immutable release boundaries, trigger, group coupling, and rollback in wellmanifest.service-update-policy/v1.",
        invalid_code="GOV-SERVICE-UPDATE-CONTRACT-INVALID",
        invalid_label="Service-update",
        invalid_remediation="Check the field against the canonical service-update-policy v1 schema.",
        optional=not required,
    )
    if policy is None:
        return None, findings

    components = policy["releaseGroup"]["components"]
    dup_components = _duplicate_ids(components)
    if dup_components:
        findings.append(Finding(
            "GOV-SERVICE-UPDATE-DUPLICATE-COMPONENT",
            f"Duplicate releaseGroup.components id(s): {', '.join(dup_components)}.",
            path=filename,
            remediation="Assign a unique stable id to every component in releaseGroup.components.",
        ))
    if not any(comp.get("role") == "primary" for comp in components):
        findings.append(Finding(
            "GOV-SERVICE-UPDATE-NO-PRIMARY",
            "releaseGroup.components must include at least one component with role 'primary'.",
            path=filename,
            remediation="Mark the primary service unit with role='primary' in releaseGroup.components.",
        ))
    pins = policy.get("dependentPins") or []
    dup_pins = _duplicate_ids(pins)
    if dup_pins:
        findings.append(Finding(
            "GOV-SERVICE-UPDATE-DUPLICATE-PIN",
            f"Duplicate dependentPins id(s): {', '.join(dup_pins)}.",
            path=filename,
            remediation="Assign a unique stable id to every entry in dependentPins.",
        ))
    if findings:
        return None, findings
    return policy, []


def _service_update_posture(policy, findings) -> dict:
    if policy is not None:
        return {
            "declared": True,
            "valid": True,
            "mode": policy["releaseBoundary"]["mode"],
            "trigger": policy["trigger"]["mechanism"],
            "coupling": policy["releaseGroup"]["coupling"],
            "componentCount": len(policy["releaseGroup"]["components"]),
            "dependentPinCount": len(policy.get("dependentPins") or []),
        }
    if findings and not any(f.code == "GOV-SERVICE-UPDATE-CONTRACT-MISSING" for f in findings):
        return {"declared": True, "valid": False}
    return {"declared": False}


def inspect_service_update_policy(root: Path, filename: str = "service-update-policy.json", *, required: bool = False) -> dict:
    """Inspect a service-update-policy.json document and return structured validation posture."""
    policy, findings = _inspect_service_update_policy(root, filename, required=required)
    posture = _service_update_posture(policy, findings)
    return {
        "standard": "wellmanifest/deployment#service-update-policy",
        "declared": posture["declared"],
        "valid": not findings,
        "posture": posture,
        "findings": [f.to_dict() for f in findings],
    }


def _inspect_descriptor(root: Path):
    definition, findings = _load_and_validate_json(
        root,
        "deployment.json",
        "deployment.schema.json",
        missing_code="GOV-DEPLOYMENT-CONTRACT-MISSING",
        missing_msg="Consumer deployment.json is missing.",
        missing_remediation="Declare the immutable source, target binding and verification in a wellmanifest.deployment/v1 descriptor.",
        invalid_code="GOV-DEPLOYMENT-CONTRACT-INVALID",
        invalid_label="Deployment",
        invalid_remediation="Check the field against the canonical deployment v1 schema.",
    )
    if definition is None:
        return None, findings
    strategy = definition["strategy"]
    if strategy["type"] == "canary":
        stages = strategy["stages"]
        if stages[-1] != 100 or stages != sorted(stages):
            return None, [Finding("GOV-DEPLOYMENT-CANARY-STAGES", "Canary stages must increase and end at 100.",
                                  path="deployment.json", remediation="Order the percentages and finish the plan at 100 percent.")]
    if (root / "service-update-policy.json").is_file():
        _, policy_findings = _inspect_service_update_policy(root, required=True)
        return definition, policy_findings
    return definition, []


def inspect_deployment(root: Path, binding_ref: Optional[str] = None, binding_file: Optional[Path] = None) -> dict:
    """The operator supplies the independently resolved logical name and exact bytes as a pair."""
    definition, findings = _inspect_descriptor(root)
    status = "unchecked"
    target = None
    automation_posture = {"declared": False, "mode": "manual"}
    policy, policy_findings = _inspect_service_update_policy(root, required=False)
    service_update_posture = _service_update_posture(policy, policy_findings)
    if definition is not None:
        target = definition["target"]
        status = "declared"
        auto = definition.get("automation")
        if isinstance(auto, dict):
            automation_posture = {
                "declared": True,
                "mode": auto["mode"],
                "trigger": auto["trigger"],
                "requireValidatorAttestation": auto["requireValidatorAttestation"],
                "driftPolicy": auto["driftPolicy"],
                "targetCount": len(auto.get("fleetTargets") or []),
            }
        if binding_ref is not None or binding_file is not None:
            if binding_ref != target["bindingRef"] or binding_file is None:
                status = "reference_mismatch"
            else:
                digest = hashlib.sha256()
                try:
                    with binding_file.open("rb") as stream:
                        for block in iter(lambda: stream.read(65536), b""):
                            digest.update(block)
                    status = "digest_matches" if "sha256:" + digest.hexdigest() == target["bindingDigest"] else "digest_mismatch"
                except OSError:
                    status = "unreadable"
            if status != "digest_matches":
                findings.append(Finding("GOV-DEPLOYMENT-BINDING-UNVERIFIED", f"Trusted inventory comparison returned {status}.",
                                        remediation="Resolve the declared logical target through the owning executor and compare the exact versioned bytes."))
    from wellman.runtime_drift_check import inspect_runtime_drift

    return {"standard": "wellmanifest/deployment", "valid": not findings,
            "target": target, "binding_status": status, "automation": automation_posture,
            "service_update_policy": service_update_posture,
            "runtime_enforcement": "not_checked",
            "deployment_drift": inspect_runtime_drift(root),
            "deployment_authorized": False, "findings": [f.to_dict() for f in findings]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Directory containing deployment.json")
    parser.add_argument("--binding-ref", help="Logical name obtained from the trusted executor inventory")
    parser.add_argument("--binding-file", type=Path, help="Exact record bytes resolved by that inventory")
    args = parser.parse_args(argv)
    if (args.binding_ref is None) != (args.binding_file is None):
        parser.error("--binding-ref and --binding-file must be supplied together")
    report = inspect_deployment(args.root, args.binding_ref, args.binding_file)
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
