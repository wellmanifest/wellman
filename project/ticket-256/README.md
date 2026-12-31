# Ticket 256: Accept completed worktree leases written before the lease schema

- **ID**: ticket-256
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

`wellman check` reports finished worktree leases from before the lease schema as
invalid authority documents: 9 in semcod/testwins and 7 in semcod/monag
(PLF-39694, PLF-34342). They grant nothing and cannot be migrated truthfully.

## Acceptance criteria

- [x] AC-01: A finished legacy lease whose branch, worktree and file name one ticket is skipped.
- [x] AC-02: Unfinished, unbound and unknown records stay errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | M |
| Estimated effort | 59 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
