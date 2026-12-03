# Ticket 139: add deployment.json with autoupdate automation policy

- **ID**: ticket-139
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-03

## Goal and scope

Adopt `wellmanifest.deployment/v1` in `deployment.json` with the `auto-update-pull` automation policy triggered on `validator-merge-receipt`, and register `deployment.json` in `.governance/manifest.json` governance paths.

## Acceptance criteria

- [x] AC-01: `deployment.json` satisfies `wellman.deployment_check.inspect_deployment` (`valid=True`, `findings=[]`) and `wellman.cli check` (`ConformanceRunner.check_deployment()`) with `auto-update-pull` automation policy and `src/wellman/cli.py` entrypoint.
- [x] AC-02: `.governance/manifest.json` owns `deployment.json` and `./project/governance-check.sh` passes (`GOV-PASS`).

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 52 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
