# Ticket 257: Recognize wellmanifest/docs revision 646a4917 in GOV-DOCS-DRIFT (PLF-44517)

- **ID**: ticket-257
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Add the published `wellmanifest/docs` revision
`646a4917d1c9dc58c57310507cfb165e5c9b652f` (`wellmanifest/docs#37`,
`policy.json` SHA-256 `40744f7fadc83d1b38ddd370f6dabd7de13d7b0ee718aaad79057a929b4c1239`,
identical to Docs `0.7.0`) to `SUPPORTED_DOCS_POLICIES` in
`src/wellman/docs_adoption.py` without altering existing pins or weakening
repository/digest binding checks (`PLF-44517`).

Authority: `SESSION_EXECUTION_AUTHORIZATION` (`PLF-44517`, `grantId: owner-chat-20261231-serviceradar-architecture-uri`).

## Acceptance criteria

- [x] AC-01: `646a4917d1c9dc58c57310507cfb165e5c9b652f` with digest `40744f7fadc83d1b38ddd370f6dabd7de13d7b0ee718aaad79057a929b4c1239` passes `validate_docs(required=True)` and clears `GOV-DOCS-DRIFT` on `prototypowanie/fabless` while preserving all earlier pins.
- [x] AC-02: Wrong digest, wrong repository, and unknown revision with matching bytes are still rejected with `GOV-DOCS-DRIFT` (`tests/test_validator.py`).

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
