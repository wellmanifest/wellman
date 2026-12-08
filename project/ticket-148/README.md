# Ticket 148: Bump wellman release to 0.23.7

- **ID**: ticket-148
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-08

## Goal and scope

Prepare `wellman` patch release `0.23.7` covering PR #146 (`ticket-147` Click
`@click.version_option()` recognition in `PYTHON-DIST-002`) across `VERSION`,
`pyproject.toml`, `uv.lock`, `CHANGELOG.md`, `README.md`, `src/wellman/__init__.py`,
and `tests/test_cli.py`.

## Acceptance criteria

- [x] AC-01: All canonical version declarations report `0.23.7` and `uv lock --offline --check` passes.
- [x] AC-02: Targeted tests (`test_cli.py`, `test_python_pack_checker.py`) and `./project/governance-check.sh --base origin/main` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
