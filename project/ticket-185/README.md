# Ticket 185: Accept packaged Cython/sorust .so/.pyd extensions for source .py modules in PYTHON-DIST-003

- **ID**: ticket-185
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-14

## Goal and scope

Accept compiled `.so` / `.pyd` binary extension modules inside built wheels as satisfying source `.py` module packaging parity in `PYTHON-DIST-003` (`src/wellman/python_pack_checker.py`), so packages compiled via `[tool.sorust]` or Cython (which package `pkg/<mod>.<abi>.so` instead of `pkg/<mod>.py`) pass wheel parity while still failing closed when neither `.py` nor a compiled extension with matching module stem is packaged.

## Acceptance criteria

- [x] AC-01: Wheels packaging `pkg/<mod>.<abi>.so` or `.pyd` satisfy `PYTHON-DIST-003` parity for source `<mod>.py`.
- [x] AC-02: Missing both `.py` and `.so`/`.pyd` for a source module still raises `PYTHON-DIST-003` (`build_file_missing`).
- [x] AC-03: Unit tests in `tests/test_python_pack_checker.py` pass and cross-repo verification on `cotutorial` produces zero `PYTHON-DIST-003` findings.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 58 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
