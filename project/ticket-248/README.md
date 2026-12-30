# Ticket 248: Accept Planfile 0.1.134 in the Planfile exports

- **ID**: ticket-248
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Wellman 0.30.0 refuses Planfile 0.1.134, because the list of supported versions ends at
0.1.133. In the joint trial 45 Wellman tests failed with the new version. This adds
0.1.134 to the list. Unknown versions are still refused.

Publishing Wellman or Planfile is not part of this ticket.

## Acceptance criteria

- [x] AC-01: The export tests pass with the Planfile 0.1.134 wheel (`a1e9f081a009`).

Full suite with that wheel: 1491 passed, 1 skipped, 1 failed. The failed test used 0.1.134 as
its example of an unknown version; it now uses 0.1.999 and passes.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 48/100 |
| Complexity | M |
| Estimated effort | 44 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
