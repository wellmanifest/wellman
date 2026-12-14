# Delegated Owner Execution via Cotutorial, Twinerd, Lockerless, and TellMesh

This specification defines the standard procedure for executing owner-delegated
tasks when an authorized agent must act across remote repositories, desktop
workflows, or service bindings on behalf of the human owner.

## Components and Roles

- **Cotutorial (`cotutorial/cotutorial`)**: Orchestrates repeatable operational
  steps and captures auditable step-by-step execution records.
- **Twinerd (`twinerd/*`)**: Provides the isolated control plane, VM/desktop
  execution boundary, and receipt-backed action dispatch.
- **Lockerless**: Stores credentials behind opaque references. Agents pass
  only opaque reference identifiers and never read, print, copy, or commit
  raw secrets.
- **TellMesh**: Provides account- and scope-isolated communication channels
  (`wellmanifest/scope`) for delegated service interactions and authorization
  grants.

## Required Procedure

1. Prefer `cotutorial` + `twinerd` when a task requires executing multi-step
   operational actions on behalf of the owner across protected services or
   interactive UIs.
2. Reference credentials strictly via opaque **Lockerless** handles; never
   request, embed, or persist plaintext tokens, passwords, or private keys in
   repository files, logs, or chat transcripts.
3. Scope every external interaction to an explicitly granted **TellMesh**
   channel matching the target repository/service binding (`wellmanifest/scope`).
4. Retain execution receipts (command, target binding, outcome, timestamp) in
   the owning ticket or ignored `.subactor/receipts/` directory.
5. Verify outcomes independently via read-back of the target service state
   before reporting completion.

## Non-Delegable Boundaries

This standard does **not** weaken or bypass protected delivery controls:

- Passing checks or holding a TellMesh/Lockerless handle never grants an AI
  agent PR approval or merge authority (`wellmanifest/merge`).
- Only the independent Validator App may approve and merge autonomous PRs;
  human manual overrides remain strictly authenticated human actions.
- Do not bypass `.githooks/pre-commit`, reclaim expired foreign leases without
  accepted controller handoff/CAS, or overwrite another writer's worktree.
