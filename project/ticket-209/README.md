# Ticket 209: Add wellman cotutorial subcommand for governance runbooks and receipts

- **ID**: ticket-209
- **Origin issue**: wellmanifest/wellman#218 (`PLF-29716`)
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Add a `wellman cotutorial` CLI subcommand (`list`, `plan`, `run`) that generates
validated `cotutorial.tutorial/v1` governance runbooks (`worktree-retire`,
`docs-deliverable`, `fleet-check`, `fleet-adopt`) and delegates execution with
fail-closed mutation guards (`--yes` plus per-step exact `--cmd STEP_ID=COMMAND`
allowlist) and `cotutorial.run-receipt/v1` receipt verification.

## Acceptance criteria

- [x] AC-01: `wellman cotutorial list` and `wellman cotutorial plan <runbook>` emit validated `cotutorial.tutorial/v1` DAGs (read-only by default unless `--apply` is specified), rejecting invalid tokens, path traversal, and symlink escapes.
- [x] AC-02: `wellman cotutorial run` enforces `--yes` and exact per-step `--cmd STEP_ID=COMMAND` matching for mutating (`write`) steps before invoking `cotutorial` via argv without `shell=True`, and supports `--dry-run` and read-only runbooks cleanly.
- [x] AC-03: Execution results read back and verify `cotutorial.run-receipt/v1` (`grantsAuthority: false`, never inventing receipts or granting merge/approval authority).
- [x] AC-04: `tests/test_cotutorial.py`, the full `tests` suite, and `./project/governance-check.sh` pass cleanly.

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
| Estimated effort | 54 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
