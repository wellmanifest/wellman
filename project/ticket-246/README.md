# Ticket 246: Pin autonomy 64 standalone owner input placeholder contract

- **ID**: ticket-246
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Pin `wellmanifest/autonomy` to `6655b4b352ed33dd2aeb5c9bdbb6379b38fbb067`
(`wellmanifest/autonomy#64`, `P0-B`) so `wellman intake` and `wellman check`
hold standalone `"owner input is required"` and `"owner decision is required"`
success criteria as `needs_input` / `MISSING_SUCCESS_CRITERIA` with
`draftPlanAllowed=false`, while keeping real measurable criteria admitted.

`SESSION_EXECUTION_AUTHORIZATION`: authorized by the user's explicit
continuation request (`kontynuuj`). Publication proceeds only through the
declared promoted Local Validator (`autonomous-validator-proof`).

## Acceptance criteria

- [x] AC-01: `AUTONOMY_STANDARD_REVISION` points to `6655b4b352ed33dd2aeb5c9bdbb6379b38fbb067`.
- [x] AC-02: `tests/test_autonomy_pack_checker.py` verifies standalone `"owner input is required"`, `"Owner input is required."`, and `"owner decision is required"` return `needs_input` / `MISSING_SUCCESS_CRITERIA` / `draftPlanAllowed=false`, while measurable mentions stay `admitted`.
- [x] AC-03: `pytest tests/test_autonomy_pack_checker.py`, `./project/governance-check.sh`, `wellman check`, GitHub Actions, and `onedev/local-verify` pass.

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
