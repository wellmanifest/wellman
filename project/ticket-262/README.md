# Ticket 262: Verify the shared Planfile GitHub binding for registered linked worktrees (PLF-44554)

- **ID**: ticket-262
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2027-01-01

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION under the 2026-12-31 owner request for PLF-44554 (issue #293). Resolve a Planfile GitHub binding shared by the registered primary checkout when no linked checkout declaration exists.

Confirm the canonical linked checkout and reciprocal Git metadata. Read only a bounded, regular integration declaration. Keep the local declaration authoritative and validate the origin and explicit enqueue flag.

No changes to Git metadata, Planfile stores, integrations, repository settings, sync services or remote issues. No host installation or grant of authority.

## Acceptance criteria

- [x] AC-01: Exercise registered absolute and relative worktrees, reject ambiguous, unsafe, mismatched and malformed bindings, and require explicit completion enqueue.
- [x] AC-02: Compare the affected checkout with the deployed Planfile resolver read-only. Verify the store and existing worktree files remain unchanged.

## Tracking boundary

The protected Validator must independently verify and approve the submitted commit before integration. Read existing checkouts only. Use synthetic Git fixtures for failure cases.

## Verification

The previous implementation failed four regression cases. Three more cases exposed ambiguous local documents and a linked configuration. All 225 tests passed with Planfile 0.1.137, including the adapter, catalog, runner and worktree tooling checks.
The complete checker passed in the originally affected registered checkout. The primary and linked results agreed and the six observed files remained unchanged during the run. After that checkout was retired, the checker and Planfile agreed on a second registered checkout.
Repository governance passed. The checker performs no synchronization or configuration changes.
