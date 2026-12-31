# Ticket 253: Remove test scratch after a successful wellman run

- **ID**: ticket-253
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Each `wellman run` keeps a private `tmp` directory. Nothing removed it: on the
owner's computer 25,987 runs held 49 GB, almost all of it test leftovers. A
passing pytest run now removes the directory that the launcher created for it.
The run record stays and states the result in `tmpdir_state`.

## Acceptance criteria

- [x] AC-01: A passing pytest run removes its own scratch, without following links or touching other runs.
- [x] AC-02: Failed runs, other commands and `--keep-tmp` keep the scratch.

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
