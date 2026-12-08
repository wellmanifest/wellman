# Ticket 155: add-semver-bump-gate-and-helper-cli

- **ID**: ticket-155
- **Owner**: agent:gemini
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Add `wellmanifest/semver` `SEMVER-025`/`SEMVER-026` material-change bump policy conformance (`wellmanifest.semver/bump-policy/v1`) and atomic version-bump CLI helpers (`wellman semver check-bump`, `wellman semver bump`, `wellman bump`), plus integration into `check_semver_pack()`.

## Acceptance criteria

- [x] AC-01: Bundle `src/wellman/schemas/bump-policy.schema.json` and register it in `wellman.registry`.
- [x] AC-02: Implement `wellman.semver_bump` (`check_bump_against_base`, `check_version_sync`, `apply_bump`) and expose CLI subcommands `wellman semver check-bump`, `wellman semver bump`, and `wellman bump`.
- [x] AC-03: Validate `.governance/semver-policy.json` and enforce `SEMVER-026` carrier sync inside `check_semver_pack()`.
- [x] AC-04: Tests in `tests/test_semver_bump.py`, `tests/test_domain_pack_checkers.py`, and full `pytest` pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
