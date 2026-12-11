# Ticket 166: Register wellmanifest/menu in the standards catalog

- **ID**: ticket-166
- **Owner**: agent:opencode
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

Register the published `wellmanifest/menu` 0.1.0 standard in the runtime
`STANDARDS_CATALOG` so `wellman standards`, dependency expansion and
`wellman adopt` can resolve it.

## Acceptance criteria

- [x] AC-01: `wellmanifest/menu` is in `STANDARDS_CATALOG` with the menu
  schema, S1 level and `local-conformance` execution model.
- [x] AC-02: the `menu` alias resolves through `get_standard`.
- [x] AC-03: the catalog/aliases tests and the governance gate pass.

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
