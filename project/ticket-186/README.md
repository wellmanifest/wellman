# Ticket 186: Adopt wellmanifest/registry Policy DSL v1.1 for errors/catalog.v1.json (PLF-35570)

- **ID**: ticket-186
- **Planfile**: PLF-35570
- **Owner**: coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-15

## Goal and scope

Define declarative `wellmanifest/registry` Policy DSL v1.1 compilation rules in
`src/registry/wellman-errors-catalog.registry.policy` targeting
`errors/catalog.v1.json` (`diagnosticCodes`, 10 entries), emit deterministic
`repo-json@1` and `toon@1` artifacts under `src/registry/generated/`, and add
automated digest/invariant verification in `tests/test_wellman_errors_registry_dsl.py`.
*(Integration of `wellmanifest/registry` into `wellman.registry` runtime is tracked
separately in `PLF-35622`.)*

## Acceptance criteria

- [x] AC-01: `wellman-errors-catalog.registry.policy` compiles cleanly with `wellmanifest_registry.cli` (`validate`, `build`, `check`, `verify`) and `js/registry-check.mjs`, `entry_count == 10`, `grants_execution_authority == false`, and `pytest`, `./project/governance-check.sh`, and `wellman check` pass.
