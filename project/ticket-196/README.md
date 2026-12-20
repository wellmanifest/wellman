# Ticket 196: Align cache v1 validator with published reference contract

- **ID**: ticket-196
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

Complete the operator-transferred Wellman cache checker portion of #206 /
PLF-38160. The cache standard was independently merged and released as v0.1.0
at `39cddea96e386afeffa8049d01d072698dc75787`. Reuse the published schema,
make malformed JSON deterministic, and keep file validation read-only.

This scope contains only the checker, schema, runner/validator entrypoints
and tests. The registry files overlap the preserved terminal ticket-193 and
are reserved for a separately admitted follow-up. Existing release metadata
and the unrelated analysis report remain recoverable and untouched.

## Acceptance criteria

- [x] AC-01: Published schema bytes match exactly and the checker handles
  malformed JSON, identifiers, path patterns and special files safely.
- [ ] AC-02: Existing entrypoints and targeted regressions pass; the native
  governance gate and independent review are recorded.

Local verification: 21 cache tests and 80 tests covering the cache checker,
runner and validator passed. The schema matches the published cache v1 bytes.
Nonblocking regular-file reads reject FIFO replacement.

## Evidence

The owner recovery archive preserves the original 13 cache-related edits and
the exact stash. Raw test records remain outside tracked files.

Independent review rejected platform test skips. The replacement tests
exercise real symlinks and FIFO swaps where available, use alternative
filesystem or metadata observations on other hosts, and verify rejection
of nonregular opened descriptors on every platform.
