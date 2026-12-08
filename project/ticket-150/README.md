# Ticket 150: Enhance wellman manifest router defaults

- **ID**: ticket-150
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Enhance Wellman's manifest router in `src/wellman/adoption.py` (`register()` and `recommend()`) so projects declaring contract manifests (`[tool.sorust]` / `[project.scripts]`, `goal.yaml`, `deployment.json`, `scripts/deploy.jsonl`, `dockuri.{json,yaml}`, `openapi/`, `schemas/*.api-registry.json`, `webpage.yaml`, `contracts/*scope*.json`, `mkdocs.yml`) automatically receive the appropriate Wellmanifest standards and profiles by default without breaking empty marker handling.

## Acceptance criteria

- [x] AC-01: Empty `.touch()` marker files still select `baseline` only.
- [x] AC-02: Declared project contracts deterministically route matching profiles and standards in `register()` and `recommend()`.
- [x] AC-03: Full pytest suite and `governance-check.sh --actor agent` pass.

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
