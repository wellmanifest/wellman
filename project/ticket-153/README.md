# Ticket 153: Follow single-hop CLI re-exports in PYTHON-DIST-002 (#152)

- **ID**: ticket-153
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Resolve `#152` in `wellmanifest/wellman` by resolving single-hop `from <mod> import <symbol>` CLI re-exports in `PYTHON-DIST-002` (`src/wellman/python_pack_checker.py`) with regression tests in `tests/test_python_pack_checker.py`.

## Acceptance criteria

- [x] AC-01: Single-hop CLI re-exports (absolute and relative, including Click `@version_option`) clear `PYTHON-DIST-002` cleanly.
- [x] AC-02: Full `pytest` suite (`1059 passed, 34 skipped in 225.53s (0:03:45)`), live check on `semcod/fixos` (`0` `PYTHON-DIST-002`), and governance checks pass (`GOV-PASS`).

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
