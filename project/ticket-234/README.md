# Ticket 234: Run the pinned Logs checker for consumer event streams

- **ID**: ticket-234
- **Owner**: agent:claude-code (`SESSION_EXECUTION_AUTHORIZATION`)
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-27

## Goal and scope

`wellman check` looked only for `errors/README.md` when a repository requires
wellmanifest/logs. Now it also runs the `streams` command of the pinned Logs
commit for tracked `logs/*.jsonl`. Logs keeps every rule. The code that finds
and unpacks a pinned standard is shared with the Report check.

## Acceptance criteria

- [x] AC-01: A changed event is an error. An extra file in `logs/` is a warning.
- [x] AC-02: A check that could not run is reported as not run, never as a pass.
