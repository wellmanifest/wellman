# Ticket 206: Run benefit in wellman check and prepare 0.28.0

- **ID**: ticket-206
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

The owner asked for `benefit` to run by default, so that known causes of errors are fixed before new work.

## Acceptance criteria

- [x] AC-01: `wellman check` fails for a broken version requirement and not for missing evidence.
- [x] AC-02: `--standard`, `--actor ci`, fleet checks and `run_all` keep their results.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 62 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
