# Ticket 144: Normalize PEP 440 and SemVer dev versions in PYTHON-DIST-001

- **ID**: ticket-144
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Normalize equivalent SemVer and PEP 440 pre-release tags (e.g., `0.1.0-dev` vs `0.1.0.dev0`) in `src/wellman/python_pack_checker.py` (`PYTHON-DIST-001`) and add regression tests in `tests/test_python_pack_checker.py`.

## Acceptance criteria

- [x] AC-01: Equivalent SemVer/PEP 440 tags pass `PYTHON-DIST-001`, real mismatches still fail, and all `wellman` tests (`1113 passed`) pass.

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
