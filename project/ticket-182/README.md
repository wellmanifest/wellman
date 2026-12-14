# Ticket 182: Fix wellman deployment descriptor and release 0.24.0

- **ID**: ticket-182
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-13

## Goal and scope

Remove the 0.23.4 vs 0.24.0 deployment drift and placeholder
`artifactDigest`/`bindingDigest` from `deployment.json` for the 0.24.0
release that carries `GOV-NOHARDCODE-018` and `registry_dsl`.

The target binding record is versioned next to this ticket:
`project/ticket-182/fleet-wellman-nvidia-212.binding.json`.

## Acceptance criteria

- [ ] AC-01: Scope is approved by a human owner.
- [x] AC-02: `deployment.json` declares version `0.24.0`, revision
  `62f79138933848bcb6202bbf1fa7e707e8f90a6d`, the built wheel digest, and the
  exact binding-record digest.
- [x] AC-03: `wellman deployment check` returns `binding_status=digest_matches`
  and runtime drift `verified`; focused tests pass.

## Evidence

- Wheel: `dist/wellman-0.24.0-py3-none-any.whl`
  SHA-256 `9e652244cdd4e7ba4b4e9b780da072ec2e4d440240d472239e539166f46ddb30`.
- Binding record SHA-256
  `23654ff5bd817737e198063bcb73611541c8351034ba37514307b6e6c7c6f114`.
- `wellman check --root .`: 0 errors, 2 unrelated warnings.
- `python -m pytest -q tests/test_runtime_drift_check.py
  tests/test_deployment_check.py tests/test_domain_pack_checkers.py
  tests/test_planfile_sync_check.py`: 40 passed.
- `python -m twine check dist/wellman-0.24.0-py3-none-any.whl`: PASSED.
- `python -m wellman.host_agent_sync --if-version-changed`: `up_to_date`.

## Known follow-ups

- The wheel metadata declares only `jsonschema`; the planfile integration check
  uses `PyYAML` and reports fail-closed when it is absent. The installed tool
  was supplemented with `--with pyyaml`; declare that dependency in a separate
  integration ticket before publishing to consumers.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 48/100 |
| Complexity | M |
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
