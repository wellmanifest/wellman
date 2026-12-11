# Ticket 161: support wellmanifest docs 68b1ded logs runbook discovery pin

- **ID**: ticket-161
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

wellmanifest/docs#31 (merge 68b1dedf00b88649ad6fff9e309554d5ee5478d2, policy
sha256 76cbcea7…) stops `check.py --base` from flagging wellmanifest/logs
runbooks under `errors/` as unmanaged documents. Adopters that publish reports
with runbooks (semcod/uncrash) need that pin, but `wellman check` rejects any
revision missing from `SUPPORTED_DOCS_POLICIES` with GOV-DOCS-DRIFT.

Add the revision and its digest, with the parametrized adoption test, the same
way ticket-094 added 0.6.0. The default for new adoptions is unchanged.

## Acceptance criteria

- [x] AC-01: `test_published_docs_adoption_is_preserved` covers the new pin.
- [x] AC-02: `wellman check` on semcod/uncrash with the new pin has no GOV-DOCS-DRIFT.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked to finish the
docs#30 follow-up ("dokończ").

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
