# Ticket 242: Accept Planfile 0.1.132 and 0.1.133 in the export adapters

- **ID**: ticket-242
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

The Planfile exports refuse 0.1.132, the current release, and the proposed 0.1.133
(issue #259). Accept both after qualification and declare the versions in one place.

## Acceptance criteria

- [x] AC-01: The export tests pass with Planfile 0.1.132 and the 0.1.133 trial wheel.
- [x] AC-02: The supported versions are declared in one module.
- [x] AC-03: An unknown version is still refused before anything is written.

## Validation

- Full suite with Planfile 0.1.132: 1476 passed. Before the change 44 tests failed there.
- Five export-related test files, each with one real Planfile version: 0.1.126 and
  0.1.127, 295 passed; 0.1.129 and 0.1.132, 295 passed and 1 skipped (no admission
  check in these versions); 0.1.133 trial wheel, 296 passed.
- Trial wheel SHA-256 `e9d5c0e7884f6ab0e9a7911e81679a52fef7d6514763cd050d64f20bcc1733e7`.
  It is not published. Repeat the test with the published 0.1.133 wheel.
- `docs/standard-selection.md` still names only 0.1.126. It belongs to the integration
  workstream and is not changed here.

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
| Estimated effort | 63 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
