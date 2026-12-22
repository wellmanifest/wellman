# Ticket 210: Add wellman worktree subcommand wrapping new-project lifecycle scripts

- **ID**: ticket-210
- **Origin issue**: wellmanifest/wellman#217 (`PLF-29715`)
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Add a thin, fail-closed `wellman worktree` CLI subcommand (`allocate`,
`activity`, `settle`, `prune`, `observe`, `takeover`) delegating via `argv`
(never `shell=True`) to the repository's pinned `.governance/` lifecycle scripts
(`project/new-ticket.sh`, `ticket_activity.py`, `terminal_lease_release.py`,
`prune_merged_worktrees.py`, `idle_takeover.py`) without duplicating or
bypassing controller authority.

## Acceptance criteria

- [x] AC-01: `wellman worktree` exposes `allocate`, `activity`, `settle`, `prune`, `observe`, and `takeover`, delegating with each script's exact CLI flags (`--repo`/`--dry-run` for `prune_merged_worktrees.py`, `--settle-verified` for `terminal_lease_release.py`, `--no-write` default for `observe`).
- [x] AC-02: Mutating `takeover` requires explicit `--yes` (or `--dry-run`), `settle`/`prune` default to read-only preview unless `--apply` is given, and symlinked scripts or invalid tokens/paths are refused before subprocess invocation.
- [x] AC-03: JSON reports always declare `grantsAuthority: false` and propagate subprocess exit codes without inventing receipts or approvals.
- [x] AC-04: `tests/test_worktree_cli.py`, the full `tests` suite, and `./project/governance-check.sh` pass cleanly.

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
