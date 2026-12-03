# Ticket 135: wire deployment descriptor and uribus autonomy profile checks into wellman check

- **ID**: ticket-135
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-03

## Goal and scope

Wire offline `deployment.json` schema validation (`wellmanifest/deployment`) and `wellmanifest.logs/uribus-autonomy-profile/v1` (`uribus_check.py`) into `ConformanceRunner` so `wellman check` automatically validates both contracts whenever present.

## Acceptance criteria

- [x] AC-01: `wellman.uribus_check.validate_uribus_autonomy_profile` validates `wellmanifest.logs/uribus-autonomy-profile/v1` boundaries and schema (`GOV-URIBUS-PROFILE-INVALID`, `GOV-URIBUS-BOUNDARY-VIOLATION`).
- [x] AC-02: `ConformanceRunner.run_all()`, `check_deployment()`, and `check_logs()` enforce `deployment.json` and UriBus autonomy profiles automatically when present, verified by `pytest` and against `wellmanifest/logs`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 64/100 |
| Complexity | L |
| Estimated effort | 65 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
