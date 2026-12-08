# Ticket 152: Bump wellman release to 0.23.8

- **ID**: ticket-152
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Prepare `wellman` release `0.23.8` covering `ticket-149` (sorust, scope, webpage, usermanual standards), `ticket-150` (manifest router defaults), and `ticket-151` (`wellmanifest.service-update-policy/v1` policy-as-code validation) across `VERSION`, `pyproject.toml`, `uv.lock`, `CHANGELOG.md`, `README.md`, `src/wellman/__init__.py`, and `tests/test_cli.py`.

## Acceptance criteria

- [x] AC-01: All canonical version declarations report `0.23.8` and `uv lock --offline --check` passes.
- [x] AC-02: Targeted tests (`test_cli.py`, `test_deployment_check.py`) and `./project/governance-check.sh` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
