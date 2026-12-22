# Ticket 219: Register wellmanifest/registry in standards catalog (PLF-29709)

- **ID**: ticket-219
- **Origin**: Planfile `PLF-29709` (https://github.com/wellmanifest/wellman/issues/193)
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Register `wellmanifest/registry` (`0.3.0`) in `STANDARDS_CATALOG`, alias `"registry"` in `get_standard()`, mirror ownership in `src/wellman/schemas/standard-packs.json`, and add offline regression coverage so `wellman info registry` resolves instead of returning `GOV-STANDARD-UNKNOWN`. Follow-up slices (separate from this catalog registration) handle `runner.py` S1 conformance wiring (currently blocked by foreign `ticket-203`) and fleet-policy freshness/TTL checks.

## Acceptance criteria

- [x] AC-01: `wellmanifest/registry` is registered in `STANDARDS_CATALOG` with `minimum_level="S1"`, `execution_model="local-conformance"`, exact schemas, and `requires=["wellmanifest/dsl", "wellmanifest/policy-dsl", "wellmanifest/new-project"]`.
- [x] AC-02: `get_standard("registry")` resolves cleanly and `src/wellman/schemas/standard-packs.json` matches `owns`/`excludes`.
- [x] AC-03: `tests/test_registry_standard_registration.py`, registry tests, and `./project/governance-check.sh` pass cleanly.
