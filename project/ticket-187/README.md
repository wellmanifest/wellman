# Ticket 187: Check the matching primary lease for registered linked worktrees

- **ID**: ticket-187
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-16

## Goal and scope

Resolve the exact primary change lease in registered linked checkouts when running the static authority checker. Keep writer authorization separate.

## Acceptance criteria

- [x] AC-01: Validate the correct primary lease and reject unrelated, malformed or symlinked evidence.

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
