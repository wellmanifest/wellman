# Ticket 259: Remove conflicting governance ownership of the required integration packaging path in Wellman (PLF-44539)

- **ID**: ticket-259
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2027-01-01

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION under the 2026-12-31 owner request for PLF-44539 (issue #288). Give pyproject.toml one owner so that the published adoption planner can verify the packaging declaration.

Remove only the duplicate literal in governance. The integration workstream already owns this path and requires it.

Keep the packaging file, managed digests, lock, other rules and existing checkouts unchanged. No upgrade, release or distribution is part of this change.

## Acceptance criteria

- [x] AC-01: Verify that integration alone owns pyproject.toml. The remaining document and the packaging file must be byte-identical.
- [x] AC-02: Check the governance and adoption rules. Preserve the existing release evidence, worktrees, branches and local files.

## Tracking boundary

The protected Validator must independently verify and approve the submitted commit before integration. Read the upgrade plan only after committing the corrected manifest. Review any extra prerequisites separately.

## Verification

The two adoption modules and the governance module passed all 143 tests. The only implementation change removes one duplicate path. The package declaration and managed file hashes remain intact. The full allocation preview requires the registered primary checkout after integration.
