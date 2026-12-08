# Ticket 147: Recognize Click version_option in PYTHON-DIST-002

- **ID**: ticket-147
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Recognize Click `@click.version_option()` decorators in `PYTHON-DIST-002` (`src/wellman/python_pack_checker.py`) when default `--version` registration applies, avoiding false-positive warnings on Click/Typer CLIs while still warning when custom short-only flags override `--version` or when `version_option` is only mentioned in comments. Linked GitHub issue: `wellmanifest/wellman#145`.

## Acceptance criteria

- [x] AC-01: `_module_exposes_version_flag()` recognizes `@click.version_option(...)` calls unless positional `param_decls` override `--version`.
- [x] AC-02: `tests/test_python_pack_checker.py` covers default attribute/direct Click decorators, custom `-V` override, and comment-only false matches.
- [x] AC-03: Full test suite and `governance-check.sh` pass cleanly (`GOV-PASS`).

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 52/100 |
| Complexity | M |
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
