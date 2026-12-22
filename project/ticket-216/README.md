# Ticket 216: Validate wellmanifest/mcp registry and config contracts in check_mcp (PLF-008)

- **ID**: ticket-216
- **Planfile**: PLF-008
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-22

## Goal and scope

`ConformanceRunner.check_mcp()` previously only checked for `*mcp*.py` filenames and did not validate `wellmanifest.mcp/registry/v1` or `wellmanifest.mcp/config/v1` contract documents.

This ticket adds `src/wellman/mcp_pack_checker.py` implementing deterministic static validation against the live `wellmanifest/mcp` schema (`effect`, `available`, `unavailableReason`, `owner`, `deploymentRevision`, `inputSchema`, `outputSchema`, `expiresAt`, unique IDs, canonical URIs, no embedded executable commands, fail-closed on unknown schemas or duplicate JSON keys, and separating schema validity from observed runtime availability), wires `ConformanceRunner.check_mcp()` to delegate to it, and adds comprehensive unit tests in `tests/test_mcp_pack_checker.py`.

## Acceptance criteria

- [x] AC-01: Unknown `wellmanifest.mcp/*` schemas and duplicate JSON keys fail closed with `ERROR` findings (`GOV-MCP-SCHEMA-UNKNOWN` / `GOV-MCP-CONTRACT-INVALID`).
- [x] AC-02: `wellmanifest.mcp/registry/v1` validates required fields, `effect` enum (`read|pure|mutating`), unique operation IDs, canonical URIs, and rejects extra executable fields (`GOV-MCP-EXEC-FORBIDDEN`).
- [x] AC-03: Runtime evidence separation is enforced: `available=true` requires an observed `deploymentRevision` (`!= "not-observed"`) and unexpired `expiresAt`; disabled `available=false` examples pass schema validation (warning if `unavailableReason` is missing).
- [x] AC-04: `wellmanifest.mcp/config/v1` validates required fields, `allowed_uris` uniqueness, `execution_timeout`, `decision`, and `dockuri` bounds.
- [x] AC-05: Existing `*mcp*.py`-only repositories continue to pass without regression.
