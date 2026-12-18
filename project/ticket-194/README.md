# Ticket 194: Measure the pull request delivery cycle and hold tests to a time budget

- **ID**: ticket-194
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-18

## Goal and scope

A pull request should be merged within 5 minutes of being opened. Add
`wellman delivery measure`, which splits that time into stages and names the one
that broke the budget, and `wellman delivery test-budget`, which holds a CI test
command to a time budget and points to `semcod/testless` when it is over. The
budget is defined by wellmanifest/new-project ticket-540.

## Acceptance criteria

- [x] AC-01: The stages of a pull request add up to its total time.
- [x] AC-02: testless is recommended only when verification is the slow stage.
- [x] AC-03: A failing test command keeps its exit code; a slow one fails only when enforced.
- [x] AC-04: An invalid adopted policy is refused instead of replaced by the default.
- [x] AC-05: The intent that ticket-189 left out of its merge is restored, so the gate on main passes again.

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
| Estimated effort | 54 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
