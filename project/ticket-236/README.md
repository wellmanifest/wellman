# Ticket 236: Report a missing Plesk contract as a warning

- **ID**: ticket-236
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-27

## Goal and scope

Wellman 0.29.0 fails `wellman check` in repositories that are deployed to Plesk
and have not adopted the standard. It must only warn there.

## Acceptance criteria

- [x] AC-01: An unregistered deployment gets one warning and no error.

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
