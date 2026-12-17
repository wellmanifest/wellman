# Ticket 180: Register wellmanifest/uribench continuous quality-first benchmark standard

- **ID**: ticket-180
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-13

## Goal and scope

Register `wellmanifest/uribench` (`StandardPack`, S1 conformance checker `uribench_check`, capability `quality:continuous-benchmark`, and pack schema entry) in `wellman`.

SESSION_EXECUTION_AUTHORIZATION covers the owner-approved handoff, completion of the existing scope and a separate protected pull request. Preserve the staged contribution, verify it against the current UriBench specification and add regression cases. No execution grant, tag or release.

## Acceptance criteria

- [x] AC-01: `wellman` recognizes `wellmanifest/uribench` in `STANDARDS_CATALOG`, `get_standard("uribench")`, `applicability.CAPABILITIES`, and `standard-packs.json`.
- [x] AC-02: `check_uribench_pack` validates `.governance/uribench.json` (`wellmanifest.uribench/policy/v1`) and emits deterministic `GOV-URIBENCH-*` findings.
- [x] AC-03: Unit tests and `./project/governance-check.sh` pass.
- [x] AC-04: Match the pinned schema and checker, detect policies at both supported locations, and reject malformed input without printing private values.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 68/100 |
| Complexity | L |
| Estimated effort | 73 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
