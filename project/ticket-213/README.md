# Ticket 213: Support Planfile adapter version 0.1.129

- **ID**: ticket-213
- **Planfile**: `PLF-29719`
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Allow `planfile` adapter version `0.1.129` alongside `0.1.126` and `0.1.127` in `src/wellman/fleet.py` and `src/wellman/ssot_backlog.py`, eliminating the 44 local test failures caused by the version-tuple mismatch when `planfile 0.1.129` is installed.

## Acceptance criteria

- [x] AC-01: `_SUPPORTED_PLANFILE_VERSIONS` includes `0.1.129` in `fleet.py` and `ssot_backlog.py` with dynamic error messages.
- [x] AC-02: `tests/test_ssot_backlog.py`, `tests/test_fleet.py`, `tests/test_selection_e2e.py`, `tests/test_cli.py` (`281 passed`) and `./project/governance-check.sh --base origin/main` (`GOV-PASS: passed (0 errors, 0 warnings)`) pass with `planfile 0.1.129`.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION` granted by the user's explicit request to fix dependencies and execute Planfile tickets.
