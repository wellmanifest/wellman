# Ticket 260: Use the published work-start check for verified squash settlements in Wellman (PLF-44552)

- **ID**: ticket-260
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2027-01-01

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION under the 2026-12-31 owner request for PLF-44552 (issue #290).
The old work-start check blocks work on wellman after a verified squash merge.
Use the published new-project 0.20.190 allocator and updater for this repository.
The recomputed adoption plan covers 42 paths, including the generated packaging declaration.
Preserve existing worktrees, leases, local files and branches. Leave the host installation and other repositories unchanged.

## Acceptance criteria

- [x] AC-01: Complete immutable package, exact-base scope and independent protected publication

## Tracking boundary

Check every projected digest and mode, the managed caller and required jobs, and the admission decision for a released checkout.
Only the independent Validator may approve and merge this change.

## Verification

All 136 projected file hashes and modes matched. The managed updater reported a clean installation after the 42 planned changes.
The host contract, required jobs, governance gate and 143 Wellman tests passed.
Five release-pinned work-start tests with 14 subtests cover partial receipts, dirty or changed worktrees, unreleased leases and mismatched proofs.
A read-only check now admits the previously blocked scope. The historical checkout and lease remain intact.
