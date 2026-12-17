# Ticket 191: Respect project Git discovery boundaries in SemVer checks

- **ID**: ticket-191
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-17

## Goal and scope

Keep the executor's Git discovery ceiling when SemVer starts a Git subprocess. SESSION_EXECUTION_AUTHORIZATION covers the owner-approved isolation fix and regression tests in a separate PR. No tag or release.

## Acceptance criteria

- [x] AC-01: Prevent an empty project below a discovery ceiling from being evaluated against an unrelated parent in both staged and revision modes.
- [x] AC-02: Keep valid nested projects working and prevent inherited Git overrides from changing the repository or index.
- [x] AC-03: Verify the CLI, package tests and managed gate, then submit for independent review.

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
