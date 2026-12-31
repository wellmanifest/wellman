# Ticket 250: Accept Planfile 0.1.136 in the Planfile exports

- **ID**: ticket-250
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Wellman 0.30.1 refuses Planfile 0.1.136, because the list of supported versions ends at
0.1.134. This adds 0.1.136. The Planfile store and ticket models, which the exports use, did
not change between the two versions. 0.1.135 was not qualified and is still refused, like every
unknown version.

Publishing or installing Wellman is not part of this ticket.

## Acceptance criteria

- [x] AC-01: The export tests pass with Planfile 0.1.136 from PyPI (wheel `29fd1f8567d5`).

| Check | Result |
| --- | --- |
| Export tests before the change | 45 failed, 343 passed |
| Full suite, Python 3.12 | 1494 passed, 1 skipped, 0 failed |
| Export tests, Python 3.13 | 137 passed |
| Joint trial with CoTutorial 0.13.0 | 46 documents, 14 lifecycle steps, 93 of 93 fixture cases equal |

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
