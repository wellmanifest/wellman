# Ticket 254: Prepare Wellman 0.30.3

- **ID**: ticket-254
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Wellman 0.30.2 is on PyPI and refuses Planfile 0.1.137, which is also published. This gives the
code that accepts it (`ticket-252`) its own number. It also contains `ticket-253`: `wellman run`
removes the `tmp` directory of its own run after pytest passes.

The owner approved this version and its publication on 2026-12-31. The upload and the tag follow
after the merge, from the merge commit. Installed copies and the central container stay as they are.

## Acceptance criteria

- [x] AC-01: Every version source says 0.30.3, and the dependencies are unchanged.

| Check | Result |
| --- | --- |
| Full suite with Planfile 0.1.137 from PyPI, Python 3.12 | 1498 passed, 1 skipped, 9 subtests passed |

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
| Estimated effort | 56 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
