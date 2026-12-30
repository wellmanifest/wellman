# Ticket 245: Pin the autonomy contract that requires consent

- **ID**: ticket-245
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Autonomy #62 (`7858d88`) holds a ticket that names no consent to execute. Wellman
still ran the checker that admits it. Pin the new revision (#262).

## Acceptance criteria

- [x] AC-01: `wellman intake` holds a document without consent or without a `grantId`.
- [x] AC-02: A draft plan is allowed when only consent, only scope or both are missing.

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
