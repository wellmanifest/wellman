# Ticket 198: Define evidence capability for cache applicability

- **ID**: ticket-198
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

Prerequisite for ticket-197 / PLF-38160. Registry onboarding exposed an import-time KeyError in the deterministic applicability catalog. Define an explicit evidence capability for the published cache declaration. The existing matcher still requires complete evidence and grants no execution or deletion authority.

## Acceptance criteria

- [x] AC-01: Original owner handoff authorizes cache registration compatibility.
- [ ] AC-02: Applicability map contains a dedicated cache declaration capability and existing rules remain valid. Independent test and merge required.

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
