# Ticket 226: Separate check, validator and application test status (MAN-01)

- **ID**: ticket-226
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: VERIFY
- **Created**: 2026-12-24

## Goal and scope

Scope task MAN-01: one `wellman check` report must not let a reader mistake
specification conformance for tested application code. The report names three
separate facts: the specification result, the validator that produced it, and
the application tests. `wellman check` never runs application tests, so that
status is always `not_run`.

Out of scope: running application tests, and any new installation or gate.

## Acceptance criteria

- [x] AC-01: `--json` has `specification`, `validator` and `application_tests`.
- [x] AC-02: A passed check still reports `application_tests.status = not_run`.
- [x] AC-03: Existing JSON fields and exit codes are unchanged.
- [x] AC-04: The text output says that application tests were not run.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
