# Ticket 267: Accept the exact published Docs 0.8.0 policy (PLF-44683)

- **ID**: ticket-267
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2027-01-01

## Goal and scope

A valid adopter using wellmanifest/docs#41 at 8806cd20cb9143dfb042a81b3432b561649c9648 passes the standard checker but reports GOV-DOCS-DRIFT under Wellman 0.30.4. Reconcile this immutable revision and digest in the compatibility list. Use only a synthetic repository in tests. Preserve default adoption and do not edit an installed release.

SESSION_EXECUTION_AUTHORIZATION under the owner request to repair the compatibility of the reviewed documentation dependency and submit the scoped revision for independent validation. PLF-44683 owns only the application paths listed in this ticket. No change to the default adoption, a release or any deployed runtime.

## Acceptance criteria

- [x] AC-01: Check the published Docs policy bytes and release version, reproduce rejection of a matching sample and accept only that revision paired with its exact digest.
- [x] AC-02: Reject mismatched policy, unknown revision, unrelated repository and invalid metadata. Keep all existing supported policies and the default writer stable.
- [x] AC-03: Run focused regressions and the repository checks. Submit for independent review. An implementation merge does not issue, publish or deploy a new Wellman release.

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
