# Ticket 131: Validate the canonical POA process contract for RP2040 PLF-25980

- **ID**: ticket-131
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-30

## Goal and scope

Validate the canonical process and capability references in poa.process/v1 using the packaged POA contract. Preserve the legacy wellmanifest.poa/v1 action list and graph checks.

## Acceptance criteria

- [x] AC-01: The real RP2040 descriptor passes the packaged checker.
- [x] AC-02: Malformed references, undeclared fields, invalid dependencies and incompatible effects are rejected.
- [x] AC-03: Legacy documents under wellmanifest.poa/v1 keep their action-list checks.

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
