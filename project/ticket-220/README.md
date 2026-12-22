# Ticket 220: Add wellmanifest/registry S1 contract checker in runner (PLF-29709)

- **ID**: ticket-220
- **Origin**: Planfile `PLF-29709` (https://github.com/wellmanifest/wellman/issues/193)
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Wire the deterministic S1 contract checker `wellmanifest/registry` into `ConformanceRunner.run_standard()` (unblocking `tests/test_runner.py::test_every_catalog_standard_has_implemented_s1_checker` after PR `#234` registered `wellmanifest/registry` in `STANDARDS_CATALOG`).

## Acceptance criteria

- [x] AC-01: `src/wellman/registry_pack_checker.py` validates `wellmanifest.registry/projection/v1` and `wellmanifest.registry/sidecar/v1` artifacts (`REG-SPEC-002`, `REG-AUTH-001`, `REG-SEC-001`, `REG-DRIFT-001`, `REG-DYN-001`).
- [x] AC-02: `src/wellman/runner.py` dispatches `"wellmanifest/registry"` to `self.check_registry`.
- [x] AC-03: `tests/test_registry_pack_checker.py`, `tests/test_runner.py`, and `./project/governance-check.sh` pass cleanly.
