# Ticket 154: Inspect called same-package CLI helpers for PYTHON-DIST-002 (#155)

- **ID**: ticket-154
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Extend `PYTHON-DIST-002` in `src/wellman/python_pack_checker.py` to inspect 1-hop same-package helper functions/classes imported via `from <submod> import ...` and actually called inside the CLI module (keeping uncalled re-exports flagged), with unit tests in `tests/test_python_pack_checker.py` (closes #155).

## Acceptance criteria

- [x] AC-01: Called same-package CLI helpers exposing `--version` satisfy `PYTHON-DIST-002`, while uncalled imports and uncalled sibling functions remain flagged.
- [x] AC-02: `tests/test_python_pack_checker.py` and the full repository test suite pass, eliminating false positives on modular CLIs such as `coru`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
