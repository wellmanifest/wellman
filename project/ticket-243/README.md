# Ticket 243: Pin the autonomy 57 admission contract

- **ID**: ticket-243
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Autonomy #57 (`08d37aa`) changed the ticket admission contract. Wellman still ran
the checker at `25f7295`, so it admitted revoked consent and `TBD` criteria (#262).
Pin the new revision and test its decisions. Autonomy keeps owning every rule.

## Acceptance criteria

- [x] AC-01: `wellman intake` and `wellman check` run the checker at `08d37aa`.
- [x] AC-02: Placeholder criteria, `missingInputs`, consent, missing schema and unknown fields give the decision of that revision, with `draftPlanAllowed`.
- [ ] AC-03: The joint qualification with the matching Planfile version is repeated (separate work).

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
