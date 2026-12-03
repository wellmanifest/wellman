# Ticket 142: Prepare wellman 0.23.5 release

- **ID**: ticket-142
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-03

## Goal and scope

Pre-bump `wellmanifest/wellman` version from `0.23.4` to `0.23.5` across the
release projections (`VERSION`, `pyproject.toml`, `src/wellman/__init__.py`,
`tests/test_cli.py`, `README.md`, `uv.lock`) so `goal -a --delivery-mode publish-only`
can publish the merged changes after `v0.23.4` (`0.23.5` on PyPI).

SESSION_EXECUTION_AUTHORIZATION: The user requested continuation (`kontynuuj`)
after merging `wellman#138` to prepare `0.23.5` for `goal -a` publishing. This
ticket authorizes release metadata preparation, tests, and requesting protected
CI / independent Validator publication; it is not trusted review or merge approval.

## Acceptance criteria

- [x] AC-01: Release version projections (`VERSION`, `pyproject.toml`,
  `src/wellman/__init__.py`, `README.md`, `uv.lock`) and `tests/test_cli.py`
  are synchronized cleanly to `0.23.5` without unrelated `uv.lock` changes.
- [x] AC-02: Targeted `pytest` suites and `wellman check --root .` pass cleanly.
- [x] AC-03: `./project/governance-check.sh --base origin/main` passes cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
