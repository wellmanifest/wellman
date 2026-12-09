# Ticket 160: Add wellman check rules for Planfile GitHub sync binding, Validator secret-pattern parity and runtime drift status

- **ID**: ticket-160
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-09

## Goal and scope

Extend `wellman check` with three delivery-integrity rules. This ticket is
the wellman side of
[wellmanifest/new-project#713](https://github.com/wellmanifest/new-project/issues/713);
the new-project side implements the same conditions inside
`project/governance-check.sh`. The GitHub issue for this work is
[wellmanifest/wellman#154](https://github.com/wellmanifest/wellman/issues/154).

1. **Planfile GitHub sync binding** (`GOV-PLANFILE-SYNC-001`,
   `GOV-PLANFILE-SYNC-002`): a repository with a Planfile store that
   publishes to a GitHub remote must declare `integrations.github.repo`
   aligned with `git remote get-url origin` and must enqueue completed
   tickets with `integrations.github.sync.enqueue_on_done: true`. A store
   without that binding is a silent local-only backlog.
2. **Local Validator secret-pattern parity** (`GOV-SECRET-PATTERN-001`,
   `GOV-SECRET-PATTERN-002`, `GOV-SECRET-PATTERN-003`): the repository's
   managed secret scanner is compared with the independent Validator App
   scanner. The Validator's patterns are read from the installed Validator
   App, never copied into this repository, and a missing Validator App is
   reported as unverified parity rather than as a pass.
3. **Runtime drift status** (`GOV-RUNTIME-DRIFT-001`,
   `GOV-RUNTIME-DRIFT-002`, `GOV-RUNTIME-DRIFT-003`): the declared
   deployment source revision, version carrier and digests are compared with
   the repository, so runtime drift is reported instead of skipped.

The rules read repository-local state and the local Git remote only. They
never contact GitHub or a fleet, never write a ticket, never weaken a
scanner pattern and grant no publication authority.

## Acceptance criteria

- [x] AC-01: `wellman check` reports a Planfile store that is not bound to
  its GitHub remote and one that does not enqueue completed tickets.
- [x] AC-02: The secret-pattern parity rule reads the Validator App's live
  marker vocabulary and keyword exemptions, reports both drift directions,
  and reports a missing Validator App as unverified parity.
- [x] AC-03: The runtime drift rule reports an unknown source revision, a
  version-carrier mismatch and placeholder digests, and exposes the observed
  posture in the deployment report sidecar.
- [x] AC-04: The three rules are registered in the conformance runner and in
  the matching standard selections.
- [x] AC-05: `tests/test_planfile_sync_check.py`,
  `tests/test_secret_parity_check.py` and `tests/test_runtime_drift_check.py`
  pass together with the full `pytest` suite and
  `./project/governance-check.sh`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 72/100 |
| Complexity | L |
| Estimated effort | 69 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
