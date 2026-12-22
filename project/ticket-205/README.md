# Ticket 205: Check known causes of errors with benefit

- **ID**: ticket-205
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

The owner asked for `benefit` to run by default, so that known causes of errors are fixed before new work.
This ticket adds the adapter; an integration ticket connects it to `wellman check`.

## Acceptance criteria

- [x] AC-01: A broken version requirement is an ERROR, other findings are a WARNING, and missing evidence is INFO.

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
