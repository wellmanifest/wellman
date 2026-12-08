# Ticket 157: Bump wellman release to 0.24.0

- **ID**: ticket-157
- **Owner**: agent:gemini
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Prepare `wellman` release `0.24.0` covering `ticket-155` (`wellmanifest/semver` `SEMVER-025`/`SEMVER-026` bump gate and `wellman bump` CLI) and `PYTHON-DIST-002` fixes (`ticket-153`, `ticket-154`, `ticket-156`) across `VERSION`, `pyproject.toml`, `uv.lock`, `CHANGELOG.md`, `README.md`, `src/wellman/__init__.py`, and `tests/test_cli.py`.

## Acceptance criteria

- [x] AC-01: All canonical version declarations report `0.24.0` and `uv lock --offline --check` passes.
- [x] AC-02: `test_cli.py`, `test_semver_bump.py`, `test_domain_pack_checkers.py`, `test_registry.py`, `./project/governance-check.sh`, and `wellman check` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
