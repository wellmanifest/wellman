# Ticket 149: Register sorust scope webpage usermanual standards

- **ID**: ticket-149
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Register `wellmanifest/sorust`, `wellmanifest/scope`, `wellmanifest/webpage`, and `wellmanifest/usermanual` in Wellman's `STANDARDS_CATALOG`, `standard-packs.json`, `applicability.py`, and S1 static conformance checkers (`sorust_pack_checker.py` + `runner.py`).

## Acceptance criteria

- [x] AC-01: `wellmanifest/{sorust,scope,webpage,usermanual}` are registered in `registry.py`, `standard-packs.json`, and `applicability.py`.
- [x] AC-02: `sorust_pack_checker.py` enforces `SORUST-CFG-001`, `SORUST-RUST-001`, `SORUST-MANIFEST-001`, plus `scope`, `webpage`, and `usermanual` S1 checks.
- [x] AC-03: Targeted and full pytest suites plus `governance-check.sh --actor agent` pass cleanly.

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
