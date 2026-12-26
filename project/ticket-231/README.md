# Ticket 231: Accept the published Wellmanifest Docs 0.7.0 policy pair

- **ID**: ticket-231
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-26

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION covers the Wellman compatibility check
required for the approved Wellmanifest Docs 0.7.0 adoption in Scope, the
regression tests and protected publication. The release defaults, installed
tools, existing policies and repository adoption files remain unchanged.

Scope already binds the revision merged by wellmanifest/docs#33 to the
SHA-256 of `docs/standard/policy.json`. Follow wellmanifest/wellman#165 by
accepting exactly that pair. The parent revision has identical policy bytes
but was not selected for this adoption.

## Acceptance criteria

- [x] AC-01: Accept the exact published revision and file digest without rewriting the adoption record.
- [x] AC-02: Reject crossed digests, the unlisted parent and a record for the wrong repository. Preserve every existing pair and the default.
- [x] AC-03: Verify Scope and compare all registered adoption records before protected publication.

## Verification

The exact new pair reproduced one failure before this change. All 32
validator tests and the wider 116-test selection passed after the change.
The offline matrix exercised 182 variations. Each of the 11 supported pairs
was accepted for its owner. All other combinations and all cross-repository
records were rejected without rewriting the files.

Of the 98 registered checkouts, only Scope changed from drift to valid.
The 37 missing records and two other drifts were unchanged. Running
`wellman check --standard wellmanifest/docs` on Scope with the candidate
source returned no findings. The separately installed runtime still needs
its normal release and adoption cycle.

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
