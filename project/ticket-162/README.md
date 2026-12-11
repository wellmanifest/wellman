# Ticket 162: let fleet adopt emit a remediation ticket instead of refusing a governed checkout

- **ID**: ticket-162
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11
- **Workstream**: application

## Goal and scope

The fleet blocker already tells the operator what to do:

> governed primary checkout requires ticket allocation via ./project/new-ticket.sh
> (never write directly on main); run inside a ticket worktree or emit remediation tickets

Only the first half existed. `wellman fleet adopt --apply` skipped every governed checkout, so 359 of
979 repositories in this workspace could never be adopted by the fleet, no matter how many times the
workspace was cleaned. This ticket adds the second half: `--emit-ticket`.

With the flag, a repository whose only blocker is the governed-checkout rule gets a real remediation
ticket created by its own `./project/new-ticket.sh`, the report records the ticket id, and **no files
are written**. When the allocator refuses (its own governance, e.g. a scope reservation or a closed
workstream), the refusal text is recorded as a blocker instead of being guessed away.

## Acceptance criteria

- [x] AC-01: `fleet adopt --emit-ticket --apply` reports `ticket-emitted` and the ticket id for a
  governed checkout, and writes nothing into that repository.
- [x] AC-02: Without the flag the behaviour is unchanged: `skipped` with the original blocker.
- [x] AC-03: An allocator refusal surfaces as a blocker that names the diagnostic
  (`GOV-…`), never as success.
- [x] AC-04: Both allocator generations are supported: identity flags are used when
  `NEW_PROJECT_WRITER_ACTOR`/`NEW_PROJECT_WRITER_SESSION` are exported and dropped when the allocator
  reports `Unknown option: --writer-actor`.
- [x] AC-05: `tests/test_fleet.py` covers the three paths and the whole file passes (79 passed).

## Not in scope

- Emitting tickets during `fleet plan`; the plan stays read-only.
- Choosing a workstream per repository; the remediation ticket is allocated in `governance` for
  `.governance/**`, which is what the adoption writes.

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
