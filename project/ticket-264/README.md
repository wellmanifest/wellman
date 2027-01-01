# Ticket 264: Prepare Wellman 0.30.4

- **ID**: ticket-264
- **Planfile**: PLF-44580
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01

## Goal and scope

Wellman 0.30.3 (`da615b0`) is the currently installed global CLI
(`/home/tom/.local/bin/wellman`) and refuses Planfile `0.1.138`. Nine PRs have
merged onto `main` since `v0.30.3` (`ticket-255` through `ticket-263`, including
Planfile `0.1.138` support, legacy manifest skipping in `worktrees`, completed
pre-schema lease acceptance, and shared Planfile binding verification).

This PR proposes release metadata for Wellman `0.30.4`, matching `ticket-254`
(`0.30.3`). Tagging, PyPI publication, and upgrading `/home/tom/.local/bin/wellman`
follow only after independent Validator review and merge.

## Acceptance criteria

- [x] AC-01: Every version source (`VERSION`, `pyproject.toml`,
  `src/wellman/__init__.py`, `uv.lock`) says `0.30.4`, `CHANGELOG.md` documents
  `ticket-255` through `ticket-263`, and runtime dependencies are unchanged.

| Check | Result |
| --- | --- |
| `wellman.__version__` (`PYTHONPATH=src`) | `0.30.4` |
| `./project/governance-check.sh` | `GOV-PASS: passed (0 errors, 0 warnings)` |
| Full pytest suite (`wellman/.venv/bin/pytest -q`) | `1501 passed, 37 skipped in 309.56s (0:05:09)` |

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
