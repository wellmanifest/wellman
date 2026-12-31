# Ticket 258: Skip legacy wellmanifest.manifest/v1 without ticket contract in bundled worktree overlap check

- **ID**: ticket-258
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Port the `wellmanifest/new-project#692` compatibility guard into `src/wellman/_bundled/worktree_overlap_check.py`: skip legacy `wellmanifest.manifest/v1` manifests that omit `"ticket"` (contributing no ticket scopes, just like an absent manifest) so `wellman check` does not fail with `GOV-WORKTREE-OVERLAP-003` on repositories like `tellmesh/uri2flow`. Malformed declared `"ticket"` contracts and non-`v1` schemas without `"ticket"` continue to fail closed.

## Acceptance criteria

- [x] AC-01: `active_statuses()` skips `wellmanifest.manifest/v1` manifests without `"ticket"` and returns an empty scope set.
- [x] AC-02: Malformed `"ticket"` contracts and other schemas without `"ticket"` still raise `AuditError`.
- [x] AC-03: Focused unit tests (`tests/test_worktree_overlap_manifest.py`) and `./project/governance-check.sh` pass.
