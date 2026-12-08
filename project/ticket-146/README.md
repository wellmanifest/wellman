# Ticket 146: Prepare wellman 0.23.6 release

- **ID**: ticket-146
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-08

## Goal and scope

Bump `wellmanifest/wellman` version from `0.23.5` to `0.23.6` across the release
projections (`VERSION`, `pyproject.toml`, `src/wellman/__init__.py`,
`tests/test_cli.py`, `README.md`, `CHANGELOG.md`, `uv.lock`) so the fixes in
`ticket-143`, `ticket-144`, and `ticket-145` can be published cleanly.

## Acceptance criteria

- [x] AC-01: Release version projections (`VERSION`, `pyproject.toml`,
  `src/wellman/__init__.py`, `README.md`, `CHANGELOG.md`, `uv.lock`) and
  `tests/test_cli.py` are synchronized cleanly to `0.23.6` without unrelated
  `uv.lock` changes.
- [x] AC-02: `uv lock --offline --check`, targeted `pytest` suites, and
  `wellman check --root .` pass cleanly.
- [x] AC-03: `./project/governance-check.sh --base origin/main` passes cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
