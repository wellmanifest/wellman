# Ticket 192: Register Wellmanifest Live and verify public diagnostic records offline

- **ID**: ticket-192
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-17

## Goal and scope

Register wellmanifest/live in Wellman after Uribench. SESSION_EXECUTION_AUTHORIZATION covers the offline check, registry integration and a separate public PR for independent verification. No release, host refresh, production changes or access to private diagnostic stores.

## Acceptance criteria

- [x] AC-01: Expose Live in the registry, applicability rules, pack schema and CLI.
- [x] AC-02: Check the published catalog, public revision chains, runbook links and schema offline without executing target code.
- [x] AC-03: Exercise rejection and opt-in behavior, validate the wheel and submit for independent review.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 68/100 |
| Complexity | L |
| Estimated effort | 73 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
