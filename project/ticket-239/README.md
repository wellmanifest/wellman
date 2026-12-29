# Ticket 239: Expose adopted autonomy ticket admission contract through wellman check and intake CLI (issue 123)

- **ID**: ticket-239
- **Owner**: gemini-antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Issue**: `wellmanifest/wellman#123`

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: Explicitly authorized by the repository owner on 2026-12-29 to proceed with `wellmanifest/autonomy#47 → #45 → wellmanifest/wellman#123 → semcod/planfile#477`. Upstream prerequisites `#47` (`a09f7ef4`) and `#45` (`25f72951`) are already merged.

## Goal and scope

Expose the pinned `wellmanifest/autonomy` (`25f729512fe3b0998735a69f5346681700b0b972`) ticket admission contract through:
- `src/wellman/autonomy_pack_checker.py` (delegating to pinned `src/autonomy_check.py`)
- `src/wellman/registry.py`, `src/wellman/applicability.py`, `src/wellman/schemas/standard-packs.json`, `src/wellman/validator.py`
- `src/wellman/runner.py` (`check_autonomy`)
- `src/wellman/cli.py` (`wellman intake <paths...> [--root DIR] [--json]`)
- `tests/test_autonomy_pack_checker.py`

## Acceptance criteria

- [x] AC-01: Repositories declaring `wellmanifest/autonomy` run its pinned checker through `wellman check`.
- [x] AC-02: Documented machine-readable `wellman intake` command returns stable reason codes and process exit codes (`0` admitted, `1` needs_input/rejected, `2` NOT_RUN).
- [x] AC-03: Regression tests cover valid, incomplete, idempotent replay, corrected (same `ticketId`), rejected (`UNSUPPORTED_OPERATION`, `ESCAPING_SCOPE`), and unavailable-source cases.
- [x] AC-04: Repositories without `wellmanifest/autonomy` adoption retain existing check behavior (zero `GOV-AUTONOMY-*` findings).

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
