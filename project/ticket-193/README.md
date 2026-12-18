# Ticket 193: Require the reviewed Live question set in offline pack checks

- **ID**: ticket-193
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-18

## Goal and scope

Finish the public Live pack registration by binding the reviewed six-question corpus to its schema. SESSION_EXECUTION_AUTHORIZATION covers this Wellman change and a PR for independent review. No release, host change, model call or production event data.

## Acceptance criteria

- [x] AC-01: Register the Live challenge schema and check the reviewed public corpus offline without running target code or following references.
- [x] AC-02: Reject missing, modified, malformed or linked challenge files. Keep the existing record and runbook checks, and leave ordinary consumers unaffected.
- [x] AC-03: Verify a clean built wheel against the reviewed Live revision, negative controls and the full Wellman suite. Preserve the package version.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 64 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
