# Ticket 228: Validate pinned .wellmanifest standard submodule topology (wm-submodule-01)

- **ID**: ticket-228
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-25

## Goal and scope

Scope task `wellmanifest/wellman/wm-submodule-01`. Add an offline, read-only
`.wellmanifest` pinned submodule topology validator (`src/wellman/standards_submodules.py`)
and unit tests (`tests/test_standards_submodules.py`) enforcing:
- No automatic submodule fetch during PR/offline validation (`WM-SUB-001`).
- Optional `full` profile vs dependency-only `minimal` profile (`WM-SUB-002`).
- Single-level `.wellmanifest/<name>` paths, full 40-char commit SHAs, valid `sha256:` digests (`WM-SUB-003`).
- No self-submodules (`WM-SUB-004`), no nested recursive `.gitmodules`/`.wellmanifest/` (`WM-SUB-005`),
  no dependency cycles or missing dependencies (`WM-SUB-006`).
- Exact SHA and digest parity with `.governance` lock pins and committed mode-160000 Git gitlinks (`WM-SUB-007`).

## Acceptance criteria

- [x] AC-01: Minimal profile allows only transitive required dependencies; full profile allows optional standards.
- [x] AC-02: Auto-fetch, self-submodules, nested recursion, cycles, missing dependencies, invalid SHAs/digests/paths, and `.governance`/gitlink mismatches fail closed.
- [x] AC-03: Offline `read_local_gitlinks()` reads mode-160000 gitlinks from Git index with zero network calls.
- [x] AC-04: `pytest` and `./project/governance-check.sh --actor agent` pass.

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
