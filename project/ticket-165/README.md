# Ticket 165: adopt the wellmanifest baseline files that fleet adoption cannot write on main

- **ID**: ticket-165
- **Owner**: agent:opencode
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION: the owner answered "kontynuuj" on 2026-12-11
and the expired allocation for this remediation ticket was continued through the
managed idle-takeover route (lease revision 4, fencing token 4).
`wellman fleet adopt baseline --apply` refused to write in the governed primary
checkout and, through `--emit-ticket` (wellman ticket-162), allocated this ticket
in workstream `governance` with scope `.governance/**`.

This ticket carries that write into a delivery checkout using the merged runtime
at `71b2a07fe6ea42ac3c99adcff841e81a03a18371`. The `baseline` profile adoption
creates three generated files:

- `.governance/local-ci-publication.json` — default protected local CI policy
  (`new-project.local-ci-publication/v1`, scope `all`);
- `.governance/standard-requirements.json` — the runtime `baseline` +
  `deployment` registration (14 requirements, no `wellmanifest/menu` entry);
- `.governance/docs.json` — `wellmanifest.docs/adoption/v1` metadata for this
  repository.

The applied output is byte-identical (SHA-256) to the output staged by the
original allocation session before this continuation, which confirms the
generated content is reproducible from the runtime.

Non-goals: no hand edits of the generated files, no `wellmanifest/menu`
registration, no changes outside `.governance/**` and this ticket directory.

## Acceptance criteria

- [x] AC-01: Scope was approved by the owner execution order recorded above.
- [x] AC-02: The three files are written by `wellman fleet adopt baseline
  --apply`; the requirements equal the runtime `baseline` + `deployment`
  expansion and contain no `wellmanifest/menu` entry.
- [x] AC-03: `./project/governance-check.sh` passes in the ticket checkout.
- [ ] AC-04: The change is delivered through the ticket branch and the protected
  local CI/validator route; no direct write on `main`.

## Validation

- Fleet plan before applying: actions `create .governance/local-ci-publication.json`,
  `register .governance/standard-requirements.json`, `write .governance/docs.json`;
  blockers: none.
- Fleet apply: `status=updated`, no blockers; SHA-256 of all three files equals
  the output staged by the original allocation session.
- `./project/governance-check.sh`: passes in the ticket checkout (see the
  protected route evidence for the exact head).

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
