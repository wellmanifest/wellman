# Ticket 212: Fix cotutorial worktree-retire flags for prune_merged_worktrees

- **ID**: ticket-212
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Fix `_build_worktree_retire` in `src/wellman/cotutorial.py` so the
`prune-worktree` step invokes `prune_merged_worktrees.py` with its real CLI
flags (`--repo <root> --target-branch main [--dry-run] --json`) instead of the
unsupported `--root`, `--ticket`, and `--apply` flags.

## Acceptance criteria

- [x] AC-01: `_build_worktree_retire` emits `--repo <root> --target-branch main --dry-run --json` when `apply=False`, and omits `--dry-run` when `apply=True` (never emitting `--root`, `--ticket`, or `--apply` for `prune_merged_worktrees.py`).
- [x] AC-02: `_make_step` populates `probe: {"type": "shell", "command": cmd}` on `read` steps so CoTutorial executes read-only preview runbooks end-to-end, and `_read_receipt` parses canonical `overallStatus` / `runId` / `planSha256` receipt fields.
- [x] AC-03: Running `wellman cotutorial run worktree-retire` against the live repository in preview mode executes both `terminal_lease_release.py` and `prune_merged_worktrees.py` cleanly (`returncode: 0`, `receiptVerified: true`, `receiptStatus: "completed"`).
- [x] AC-04: `tests/test_cotutorial.py` and `./project/governance-check.sh` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
