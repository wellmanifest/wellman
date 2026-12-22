# Ticket 211: Align publish workflow with goal releases

- **ID**: ticket-211
- **Issue**: https://github.com/wellmanifest/wellman/issues/223 (`PLF-29718`)
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

Align `.github/workflows/publish.yml` with the owner's decision to publish PyPI releases with `goal` (because `wellmanifest/wellman` has no PyPI OIDC trusted publisher):
- Keep the exact-head `evidence` job (`wellman check` attestation + `pytest -q` + artifact upload).
- Remove the failing `Publish to PyPI` step and `environment: pypi` from the `publish` job (keeping exact-head verification, build, and GitHub Release attachment).
- Document the `goal` PyPI publish flow in `.github/workflows/publish.yml`.
- Delete the superseded remote branch `ticket/207-install-pyyaml-in-the-release-evidence-job` (diff against merged `59ecade` on `publish.yml` is empty).

## Acceptance criteria

- [x] AC-01: `.github/workflows/publish.yml` parses cleanly as YAML, keeps exact-head evidence and GitHub Release creation, removes the PyPI upload step, and documents `goal` publication.
- [x] AC-02: `./project/governance-check.sh --base origin/main` passes (`0 errors, 0 warnings`).
- [ ] AC-03: CI `evidence` job passes on the PR head; local pytest has 1304 passed and 44 pre-existing failures solely from `Unsupported Planfile adapter version; expected one of 0.1.126, 0.1.127` (host has `planfile 0.1.129`).

## Authorization

`SESSION_EXECUTION_AUTHORIZATION` granted by the user's explicit sequential request to execute `wellman #223`.
