# Ticket 200: Validate CLI version against canonical release metadata

- **ID**: ticket-200
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

Prerequisite for release ticket-199 / PLF-38160. The existing CLI test embeds 0.25.0 even though VERSION is authoritative. Verify semantic version syntax, installed runtime, project and editable lock version parity, and preserve the CLI output assertion. This permits future release preparation without a stale duplicate literal.

## Acceptance criteria

- [x] AC-01: Original owner handoff authorizes release preparation compatibility.
- [ ] AC-02: Canonical version carriers and CLI output agree; native and independent tests pass.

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
