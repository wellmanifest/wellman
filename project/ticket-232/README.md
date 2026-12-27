# Ticket 232: Run the pinned Report checker for tracked report manifests

- **ID**: ticket-232
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-27

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION. The owner asked on 2026-12-27 for real checkers
in Wellman. Issue #249: `check_report` only looked for a `docs/` directory, and
the pack named a schema file that does not exist.

Wellman now runs the checker of the pinned wellmanifest/report commit for each
tracked report manifest. It keeps no copy of the schema or rules of Report.

## Acceptance criteria

- [x] AC-01: The pack names the three real schema files.
- [x] AC-02: Each tracked `*.report.json` with a report manifest schema is checked with the pinned commit. Local changes of the standard do not matter.
- [x] AC-03: Findings in manifest v2 are errors. Findings in published v1 manifests are warnings, so history stays valid.
- [x] AC-04: A check that could not run gives `GOV-REPORT-NOT-RUN` and is never a pass.
- [x] AC-05: A repository without reports has no finding.
- [ ] AC-06: Independent review of the exact head.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
