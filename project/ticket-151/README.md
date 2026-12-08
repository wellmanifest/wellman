# Ticket 151: Validate wellmanifest.service-update-policy/v1 in deployment_check

- **ID**: ticket-151
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Bundle the published `wellmanifest.service-update-policy/v1` Draft 2020-12 JSON Schema (`wellmanifest/deployment@7eb2f58fdb7eda8b4e182558b0908c729d2f1d80`) in `src/wellman/schemas/service-update-policy.schema.json` and enforce it offline in `src/wellman/deployment_check.py` (both directly via `inspect_service_update_policy()` and automatically via `_inspect_descriptor()` / `inspect_deployment()` when `service-update-policy.json` is present alongside `deployment.json`).

## Acceptance criteria

- [x] AC-01: `src/wellman/schemas/service-update-policy.schema.json` matches upstream `wellmanifest/deployment@7eb2f58` SHA-256 `5cd81d4d5d88c7fa3867333a6f6646b82abea7a9870bf4b0f817c7d8a6292932` byte-for-byte.
- [x] AC-02: `inspect_service_update_policy` validates Draft 2020-12 rules, duplicate keys, missing required file when `required=True`, duplicate component IDs (`GOV-SERVICE-UPDATE-DUPLICATE-COMPONENT`), missing primary component (`GOV-SERVICE-UPDATE-NO-PRIMARY`), and duplicate dependent pin IDs (`GOV-SERVICE-UPDATE-DUPLICATE-PIN`).
- [x] AC-03: `_inspect_descriptor` and `inspect_deployment` keep repositories without `service-update-policy.json` backward-compatible (`{"declared": False}`), populate `service_update_policy` posture when present, and fail closed without duplicating findings when `service-update-policy.json` is invalid.
- [x] AC-04: Positive and negative unit tests in `tests/test_deployment_check.py`, `tests/test_cli.py -k deployment`, `./project/governance-check.sh --actor agent`, and `wellman check` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
