# Ticket 244: Pin the corrected autonomy admission contract

- **ID**: ticket-244
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Autonomy #60 (`6322818`) holds the full waiting notice of real tickets and rejects
consent past its date. Wellman still ran the checker without these fixes. Pin the
new revision (#262).

## Acceptance criteria

- [x] AC-01: `wellman intake` holds the full notice and rejects consent past its date.
- [x] AC-02: The other tested decisions stay as they were at `08d37aa`.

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
