# Ticket 158: fix-semver-bump-worktree-head-merge-base

- **ID**: ticket-158
- **Owner**: agent:gemini
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Fix `check_bump_against_base` in `src/wellman/semver_bump.py` so `--head WORKTREE` resolves `git merge-base` against `HEAD` instead of passing the literal `WORKTREE` sentinel as a Git ref, and add unit test coverage in `tests/test_semver_bump.py`.

## Acceptance criteria

- [x] AC-01: Resolve `merge_head = "HEAD" if head == "WORKTREE" else head` before calling `git merge-base` in `src/wellman/semver_bump.py`.
- [x] AC-02: Add regression test covering `head="WORKTREE"` fail (unbumped) and pass (bumped) paths in `tests/test_semver_bump.py`.
- [x] AC-03: `pytest tests/test_semver_bump.py tests/test_cli.py` and `./project/governance-check.sh --base main --head HEAD --actor agent` pass.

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
