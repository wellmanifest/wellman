# Ticket 218: Add wellmanifest/plesk S1 contract checker in runner (PLF-29708)

- **ID**: ticket-218
- **Planfile**: PLF-29708
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

`tests/test_runner.py::test_every_catalog_standard_has_implemented_s1_checker` requires every standard registered in `STANDARDS_CATALOG` to have an S1 conformance checker wired into `ConformanceRunner.run_standard()`.

This ticket lands the `wellmanifest/plesk` S1 checker (`src/wellman/plesk_pack_checker.py`), wires `check_plesk()` into `src/wellman/runner.py`, and adds focused tests in `tests/test_plesk_pack_checker.py` as the prerequisite to registering `wellmanifest/plesk` in `STANDARDS_CATALOG` (`ticket-217`).

## Acceptance criteria

- [x] AC-01: `ConformanceRunner.run_standard("wellmanifest/plesk")` returns `GOV-PLESK-MISSING` (not `GOV-STANDARD-NOT-IMPLEMENTED`) when no contract files exist.
- [x] AC-02: `wellmanifest.plesk/operation/v1` validates required fields, method/actor/effect enums, target host, verification entries, evidence receipt, and requires approval for `effect=root` (PLS-003).
- [x] AC-03: `wellmanifest.plesk/policy/v1`, unknown schemas, and duplicate JSON keys are validated fail-closed.
- [x] AC-04: Focused unit tests pass and `governance-check.sh` reports `GOV-PASS`.
