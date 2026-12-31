# Ticket 252: Accept Planfile 0.1.137 in the Planfile exports

- **ID**: ticket-252
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Wellman 0.30.2 refuses Planfile 0.1.137, because the list of supported versions ends at 0.1.136.
This adds 0.1.137, which semcod/planfile#784 proposes. `planfile/core`, which holds the store and
ticket models used by the exports, did not change between the two versions.

0.1.137 is not on PyPI yet. The checks used a wheel built from the proposed source (`63bbba5bb85c`).
Publishing or installing Wellman is not part of this ticket.

## Acceptance criteria

- [x] AC-01: The full suite passes with the proposed Planfile 0.1.137.

| Check | Result |
| --- | --- |
| Full suite, Python 3.12 | 1495 passed, 1 skipped, 9 subtests passed |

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
