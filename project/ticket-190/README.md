# Ticket 190: Prevent host instruction downgrades during automatic Wellman sync

- **ID**: ticket-190
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-17

## Goal and scope

Keep managed host instructions and the standards index at the newest synchronized SemVer when project dependencies differ. SESSION_EXECUTION_AUTHORIZATION covers the owner-requested synchronization fix and a public pull request for independent validation. No package release, global installation or live host writes are part of this ticket.

## Acceptance criteria

- [x] AC-01: Reproduce a downgrade in an isolated host and protect every managed output during conditional synchronization.
- [x] AC-02: Keep initial sync, upgrades, manual refresh and read-only checks working. Cover invalid stamps, partial state, SemVer ordering and concurrent writers.
- [x] AC-03: Verify the project tests and managed gate, then submit for independent review.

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
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
