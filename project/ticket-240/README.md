# Ticket 240: Forward --command-timeout in wellman cotutorial run

- **ID**: ticket-240
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: VALIDATION
- **Created**: 2026-12-29

## Goal and scope

Forward an optional positive integer `--command-timeout` from `wellman cotutorial run` (`src/wellman/cotutorial.py`) to `cotutorial run`, preventing false 20s timeouts during read-only multi-worktree `fleet-check` runs while rejecting invalid values (`bool`, `<= 0`) fail-closed.

## Acceptance criteria

- [x] AC-01: `--command-timeout 120` is forwarded to `cotutorial run` and omitting it leaves `argv` unchanged.
- [x] AC-02: Invalid values (`0`, `-5`, `True`) fail closed with `CotutorialBridgeError` / exit `2` without invoking `cotutorial`.
- [x] AC-03: Live `wellman cotutorial run fleet-check --command-timeout 120` completes with `receiptVerified=true` and `receiptStatus=completed`.
- [x] AC-04: `tests/test_cotutorial.py`, `./project/governance-check.sh`, and `wellman check` pass with 0 errors.
