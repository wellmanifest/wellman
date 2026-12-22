# Ticket 217: Register wellmanifest/plesk in standards catalog (PLF-29708)

- **ID**: ticket-217
- **Planfile**: PLF-29708
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

`wellmanifest/plesk` exists in the workspace (`schemas/plesk-operation.v1.json`, `schemas/plesk-project.v1.json`) and is listed in `repos.manifest`, but was missing from `wellman`'s `STANDARDS_CATALOG`, alias map, applicability capability table, and `standard-packs.json`.

This ticket registers `wellmanifest/plesk` in `src/wellman/registry.py`, `src/wellman/applicability.py`, and `src/wellman/schemas/standard-packs.json`, and adds a focused unit test in `tests/test_plesk_standard_registration.py`.

Note: regenerating `wellmanifest/STANDARDS.md` and generating `.governance/manifest.lock.json` inside `wellmanifest/plesk` remain separate cross-repo steps (the `wellmanifest/plesk` primary checkout currently has uncommitted edits from another session).

## Acceptance criteria

- [x] AC-01: `wellmanifest/plesk` is registered in `STANDARDS_CATALOG` with alias `"plesk"`, `minimum_level="S1"`, `execution_model="local-conformance"`, schemas, and `docs_url`.
- [x] AC-02: `CAPABILITIES["plesk"]` and `RULES["wellmanifest/plesk"]` are registered in `applicability.py`.
- [x] AC-03: `src/wellman/schemas/standard-packs.json` includes `wellmanifest/plesk` owns/excludes metadata.
- [x] AC-04: `wellman` CLI recognizes `wellman info plesk` and the full test suite + `governance-check.sh` pass.
