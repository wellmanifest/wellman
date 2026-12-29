# Ticket 241: Prepare Wellman 0.30.0 release metadata

- **ID**: ticket-241
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29

## Goal and scope

Three commits report 0.29.1: `dc019c5` without the intake check, `ecb57ca` and `ab422c3` with it. This proposal gives the current code its own number. The new intake command makes it a minor release.

Preparation only: no upload, no tag and no installation. The owner decides about publishing.

## Acceptance criteria

- [x] AC-01: Every version source says 0.30.0, and the dependencies are unchanged.

## Release record

| | |
| --- | --- |
| Version | 0.30.0 (PyPI has 0.29.1) |
| Source of the code | `main` `ab422c3`; metadata commit `3c82037` |
| Dependencies | unchanged: jsonschema >=4.18,<5, PyYAML >=6, benefit >=0.2,<0.3 on Python 3.11 and later; admission contract pinned to `wellmanifest/autonomy` `25f7295` |
| Trial wheel | `wellman-0.30.0-py3-none-any.whl`, SHA-256 `efef292bd1ba4dfbf6b9721360ff77acd02db00676822898fe1c50a05762fe9c`, not published |
| Clean installation | PASS on Python 3.12; `wellman intake` is present |
| Full suite | 1419 passed, 44 failed with Planfile 0.1.132 installed; the four affected files pass with Planfile 0.1.129 (283 passed) |

Open before publishing:

- The Planfile export adapter refuses 0.1.132 and 0.1.133: https://github.com/wellmanifest/wellman/issues/259
- A `v0.30.0` tag starts the publish workflow, so no tag is created here.
- The changelog date is the preparation date. Set it again when publishing.

The wheel does not contain its source commit. This table is the record until the build adds one. A published wheel must be built again from the merge commit.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 64 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
