# Ticket 141: Enforce goal -a distribution contract in wellmanifest/python

- **ID**: ticket-141
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-03

## Goal and scope

Enforce the `wellmanifest/python` governed distribution lifecycle (`goal -a` /
`goal.yaml`) directly inside `wellmanifest/wellman`:

- Add `PYTHON-GOAL-001` / `PYTHON-GOAL-002` checks to
  `src/wellman/python_pack_checker.py` (dependency-free YAML parser fallback
  with `PyYAML` support when available, bounded symlink-safe reads, and explicit
  vs auto-detected two-tier severity).
- Auto-activate `check_python()` in `ConformanceRunner.run_all()` for
  repositories containing `pyproject.toml` or `goal.yaml`, and update
  `wellmanifest/python` metadata in `src/wellman/registry.py`.
- Fix `_resolve_module_file` package precedence (`__init__.py` before sibling
  `.py` shims) so `semcod/goal` (`goal/cli/__init__.py`) passes cleanly.

SESSION_EXECUTION_AUTHORIZATION: The user explicitly selected option `1` to
enforce `goal.yaml` / `require_goal_a` for Python packages via `wellmanifest/wellman`.
This ticket authorizes implementation, tests, and requesting protected CI /
independent Validator publication; it is not trusted review or merge approval.

## Acceptance criteria

- [x] AC-01: `check_python_pack` validates `goal.yaml` presence (`PYTHON-GOAL-001`)
  and configuration (`PYTHON-GOAL-002` for `governance.delivery.require_goal_a`,
  `versioning.files`, and `strategies.python.publish` / `publish_enabled`) with
  two-tier severity and exemptions for private / tool-only / publish-disabled repos.
- [x] AC-02: `ConformanceRunner.run_all()` auto-activates `check_python()` for
  `pyproject.toml` / `goal.yaml` repositories and `_resolve_module_file` prefers
  package `__init__.py` over sibling `.py` modules.
- [x] AC-03: Targeted `pytest` suites, `wellman check`, and
  `./project/governance-check.sh --base origin/main` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
