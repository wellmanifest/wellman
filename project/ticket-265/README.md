# Ticket 265: Align the standalone worktree overlap audit with verified release and integration evidence (PLF-44605)

- **ID**: ticket-265
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2027-01-01

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION under the 2026-12-31 owner request for PLF-44605 (issue #298). Make the portable worktree audit recognize a clean released peer only for paths proven to have landed in the target branch.

Ship the three readers already verified by the managed adoption lock. Test the fallback for installations without a local checker and keep the stricter path for adopted projects.

No change to the managed policy, approval process, registry, release or host deployment No mutation of existing worktrees, leases or receipts by the audit

## Acceptance criteria

- [x] AC-01 — Verify all three portable inputs against the managed pins and preserve legacy manifest behavior.
- [x] AC-02 — Exercise the portable path and reject incomplete integration evidence, missing release, dirty files and active writers. Compare the affected inventory with the approved checker.
- [x] AC-03 — Confirm repository governance and exact scope. Require independent validation before integration.

## Tracking boundary

The protected Validator must independently verify and approve the submitted commit before integration. Keep active writers, unverified integration and dirty files protected. This ticket carries no authorization to publish or install a release.

## Verification

The previous portable readers failed four local regression tests and six of the seven published integration cases. All 182 targeted tests and all seven published cases passed after the three bundled files matched the approved managed inputs byte for byte.

The full CLI accepted the original pair of registered checkouts. The peer remained clean and the staged tree, release ledger and leases were unchanged. Repository governance passed without errors or warnings.

Independent review is required. This ticket covers the source and tests only.
