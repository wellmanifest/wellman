# Ticket 129: Add deterministic refactor-check preflight and workspace v1 modularity verification

- **ID**: ticket-129
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

Splitting a module or extracting a domain (for example the HeyAsa Mesh into its own
project) fails late today: import cycles, 500-line limits on tests, missing paired
tests and fat compatibility facades surface only after a push.

- `wellman refactor-check`: import-time cycle detection (Tarjan, `TYPE_CHECKING` ignored),
  size limits on package and tests with an early warning, paired-test admission against a
  base, thin-facade verification (`# wellmanifest: facade`) and an extraction plan
  (`--extract-glob`: host importers needing facades, remaining host couplings, leaf-first order).
- `check_modularity` validates `subactor.modularity/workspace/v1` JSON (layers,
  single-exporter contracts with digests, single-writer state, acyclic links) and keeps the DSL check.
- Observation only; no lease, admission or merge authority is granted.

## Acceptance criteria

- [x] AC-01: `refactor-check` reports cycles, size, paired-test, facade and extraction findings with exit codes 0/1/2.
- [x] AC-02: Workspace v1 JSON boundary violations are reported as GOV-MODULARITY-* findings.
- [x] AC-03: `tests/test_refactor_preflight.py` passes; 3 Planfile-adapter CLI failures are identical on main.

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
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
