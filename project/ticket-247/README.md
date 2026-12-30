# Ticket 247: Forward --at RFC 3339 evaluation time in wellman intake

- **ID**: ticket-247
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION (autonomous continuation request to resolve Atlas r6.82 P0.3 wall-clock evaluation drift in `wellman intake` without modifying central queues, installed wheels, foreign worktrees, or bypassing protected review/merge boundaries).

## Goal and scope

Forward an optional `--at <RFC 3339>` evaluation timestamp from `wellman intake` and `validate_autonomous_ticket_intake(..., at=...)` to the pinned `wellmanifest/autonomy` checker, preserving exact existing behavior when `--at` is omitted and failing closed (exit `2`, `NOT_RUN`, `admitted: false`, `grantsAuthority: false`) on invalid `--at` or checker errors.

## Acceptance criteria

- [x] AC-01: `wellman intake --at <RFC 3339>` forwards `--at` to the pinned autonomy checker and records `evaluatedAt` in JSON output.
- [x] AC-02: Boundary test for `consent.expiresAt = 2026-12-30T12:00:00Z` returns `admitted` at `11:59:59Z` and `rejected` (`EXPIRED_CONSENT`, `draftPlanAllowed: false`) at `12:00:00Z` and `12:00:01Z`.
- [x] AC-03: Invalid `--at` fails closed with exit `2`, `status: NOT_RUN`, `admitted: false`, `grantsAuthority: false`.
- [ ] AC-04: Tests, 3-way `92/92` fixture check, governance check, `wellman check`, hygiene scan, and protected Validator merge pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
