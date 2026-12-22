# Ticket 208: Install PyYAML before the release evidence tests

- **ID**: ticket-208
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

The `v0.28.0` release stopped because the evidence job runs three Planfile tests without PyYAML. Install it, so that a sound release can pass. Replaces ticket-207, whose first commit had an incomplete intent.

## Acceptance criteria

- [ ] AC-01: The Exact-head evidence job passes in the pull request.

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
| Estimated effort | 52 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
