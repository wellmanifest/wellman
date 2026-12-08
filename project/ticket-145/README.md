# Ticket 145: Adopt new-project 0.20.168

- **ID**: ticket-145
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-08

## Goal and scope

Upgrade `wellmanifest/wellman` governance adoption from `wellmanifest/new-project` `0.20.162` (`8e6b51dc91a2ac7e1e771908e0fac5e12da0b9a0`) to published `0.20.168` (`b7d2de9ad8d1e993262d99cd92d89dfede23a116`).

## Acceptance criteria

- [x] AC-01: `goal governance adopt --target-root . --source-revision b7d2de9ad8d1e993262d99cd92d89dfede23a116 --check` exits 0 with zero drift.
- [x] AC-02: `./project/governance-check.sh --base origin/main` passes with zero errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
