# Ticket 199: Prepare Wellman 0.26.0 cache standard release

- **ID**: ticket-199
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

Prepare 0.26.0 from the operator-transferred draft after independently merged checker PR #207, applicability PR #208 and registry PR #209. The schema is pinned to published cache v0.1.0 commit `39cddea96e386afeffa8049d01d072698dc75787`. Synchronize version carriers and changelog without changing dependencies. The original owner .cache draft remains preserved pending the new-project ownership adoption.

## Acceptance criteria

- [x] AC-01: Operator approved the existing cache draft handoff.
- [ ] AC-02: VERSION, pyproject, editable lock entry and fallback version agree at 0.26.0.
- [ ] AC-03: Protected PR, independent suite and merge; publish immutable release from exact integrated commit.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 64/100 |
| Complexity | L |
| Estimated effort | 67 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
