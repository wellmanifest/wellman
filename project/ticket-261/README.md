# Ticket 261: Recognize the bounded six-field released worktree record in authority checks (PLF-44522)

- **ID**: ticket-261
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2027-01-01

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION under the 2026-12-31 owner request for PLF-44522 (issue #287). Recognize the exact six-field released record as historical worktree metadata during authority checks.

Use the canonical ticket path, literal released phase, bounded owner and session and a valid UTC creation time. Reject malformed or extended records and require separate evidence of authority.

Keep existing historical files, canonical change leases and unrelated checkouts unchanged. No new authority, deployment or installation.

## Acceptance criteria

- [x] AC-01: Exercise a valid release beside a real authority record and reject incomplete, unsafe, mismatched and active variants. A historical record alone supplies no authority.
- [x] AC-02: Verify the three observed historical records by read-only checks and retain their original file hashes. Verify the scoped diff and governance.

## Tracking boundary

The protected Validator must independently verify and approve the submitted commit before integration. Read existing records only for verification. The checker must never grant a writer lease.

## Verification

The original checker failed five new cases. All 129 tests now pass in the catalog checker module, including the missing-authority case.
The read-only check removed all three false positives across two repositories and preserved each record byte for byte.
The governance check passed. The change grants no writer permission and does not install a runtime.
