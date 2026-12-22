# Ticket 214: Add PyYAML wheel-dependency regression test for Planfile sync check

- **ID**: ticket-214
- **Origin**: https://github.com/wellmanifest/wellman/issues/166
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Issue `#166` reported that the `0.24.0` wheel omitted `PyYAML` from runtime dependencies, causing `GOV-PLANFILE-SYNC-001` (`PyYAML is unavailable`). Current `0.28.0` `pyproject.toml` already declares `PyYAML>=6`; this ticket adds offline regression tests guarding `pyproject.toml`, installed package metadata, and YAML inspection in `tests/test_planfile_sync_check.py`.

## Acceptance criteria

- [x] AC-01: `tests/test_planfile_sync_check.py` asserts `pyproject.toml` `[project].dependencies` declares `PyYAML` without environment/extra markers.
- [x] AC-02: `tests/test_planfile_sync_check.py` verifies `importlib.metadata.requires("wellman")` (when installed) declares `PyYAML` and `check_planfile_github_sync` parses a valid YAML integration doc with zero findings.
- [x] AC-03: `pytest tests/test_planfile_sync_check.py` and `./project/governance-check.sh` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
