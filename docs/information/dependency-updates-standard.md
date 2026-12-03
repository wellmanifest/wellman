---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "dependency-updates-standard",
  "kind": "information",
  "version": 1,
  "title": "Autonomous Dependency and Standard Updates Standard (wellmanifest/dependency-updates)",
  "status": "accepted",
  "owner": "wellmanifest/wellman",
  "scope": "repository",
  "created": "2026-12-03",
  "updated": "2026-12-03",
  "review_after": "2027-03-03",
  "source_revision": "630338ab1bd965b532cc53c6026da78c8117e36a",
  "affected_repositories": [
    "wellmanifest/wellman"
  ],
  "evidence": [
    "repo://wellmanifest/wellman/src/wellman/dependencies.py",
    "repo://wellmanifest/wellman/src/wellman/schemas/dependency-update-plan.schema.json",
    "repo://wellmanifest/wellman/tests/test_dependencies.py",
    "repo://wellmanifest/wellman/src/wellman/registry.py",
    "repo://wellmanifest/wellman/src/wellman/cli.py"
  ]
}
---

# Autonomous Dependency and Standard Updates Standard (`wellmanifest/dependency-updates`)

<!-- docs:section purpose -->
## Purpose

`wellmanifest/dependency-updates` establishes deterministic, fail-closed validation, freshness auditing, and governed worktree proposal generation for dependencies and embedded Wellmanifest governance standards through `wellman`. Before promotion into `wellmanifest/wellman`, dependency-update proposals existed only as an unpromoted incubator candidate (`wellmanifest/incubator/candidates/dependency-updates/`), leaving repositories divided across ad-hoc Dependabot rules, `goal dependencies` catalogs, uncoordinated `git+https` SHA pins, and manual governance bumps.

<!-- docs:section scope -->
## Scope

This document defines the runtime integration inside `wellmanifest/wellman` (`minimum_level`: `S1`, `execution_model`: `local-conformance`, `requires`: `["wellmanifest/new-project", "wellmanifest/semver"]`):

- **Standard Pack Registration**: `wellmanifest/dependency-updates` in `src/wellman/registry.py` and `src/wellman/schemas/standard-packs.json`, checked automatically by `wellman check`, `src/wellman/applicability.py`, `src/wellman/validator.py`, and `src/wellman/runner.py`.
- **Plan Schema**: `src/wellman/schemas/dependency-update-plan.schema.json` validating per-dependency `wellmanifest.incubator/dependency-update-plan/v0` contracts and aggregate `wellmanifest.dependency-update-plan/v1` outputs (`executionAuthorized: false`).
- **CLI & Audit Engine**: `src/wellman/dependencies.py` and `src/wellman/cli.py` exposing `wellman deps check`, `wellman deps plan`, `wellman deps sync`, `wellman deps validate-plan`, and fleet aggregation via `wellman fleet deps`.

<!-- docs:section evidence -->
## Evidence

Empirical verification across the implementation and local workspace establishes both the need for the standard and the constraints governing rollouts:

1. **Workspace & Package Footprint (1,014 checked-out repositories)**:
   - Manifest distribution: `560` `pyproject.toml`, `167` `uv.lock`, `110` `requirements.txt`, `102` `package.json`, `23` `Cargo.toml`.
   - Update mechanism fragmentation: `58` `.github/dependabot.yml` files (`49` governance conflicts across `355` core-org repositories), `27` `.github/internal-dependencies.json` catalogs (`goal dependencies`), `34` `pyproject.toml` files carrying hardcoded `git+https` revision pins, and `396` `.governance/manifest.lock.json` locks (`335` core-org repos showing governance standard drift).
   - Direct import vs workflow tooling split: `11` downstream `pyproject.toml` files declare `"wellman"` directly, `189` configure `addopts = "-p wellmanifest_governance"`, and `244` CI workflows reference `wellman` or `wellmanifest-governance` (`wellmanifest/new-project#subdirectory=packages/wellman`, `0.20.169`).
   - Fleet readiness: `378` clean vs `636` dirty primary checkouts; `343` repositories listed in `direct-pr-registry.json` (`316` matched in the workspace scan, `178` both admitted and clean).
2. **Upstream Publishing & Compatibility Findings**:
   - PyPI OIDC Trusted Publishing for `wellmanifest/wellman` failed on tags `v0.22.0`, `v0.23.0`, `v0.23.1`, and `v0.23.4` (`invalid-publisher`), keeping PyPI latest at `0.21.0`.
   - `procache`, `uritime-urtlog`, and `wellmanifest-governance` return PyPI 404 (not published to PyPI), preventing pure PyPI version resolution for those packages until published.
   - `Requires-Python` divergence requires CI matrix verification (for example, `goal>=2.2.11` requires Python `>=3.12`, so unconstrained bumps break Python `3.11` builds).
   - `wellmanifest/repos.manifest` and `wellmanifest/STANDARDS.md` still carry the legacy summary `"AI cost tracking and telemetry standard"` for `wellman`.

<!-- docs:section content -->
## Content

### Finding and Reason Codes

`src/wellman/dependencies.py` enforces deterministic fail-closed validation and classification codes:

- **Plan Validation**: `DEP-CLOCK`, `DEP-SCHEMA`, `DEP-AUTHORITY-FORBIDDEN`, `DEP-ADAPTER-OPS`, `DEP-ADAPTER-DUPLICATE`, `DEP-ADAPTER-UNSUPPORTED`, `DEP-OBSERVATION-STALE`, `DEP-NO-CHANGE`, `DEP-DIRECTION-UNSAFE`, `DEP-COMPATIBILITY`, `DEP-SELECTION`, `DEP-PRERELEASE`, `DEP-AUTO-MERGE-POLICY`, `DEP-CATALOG-INVALID`.
- **Audit & Drift Diagnostics**: `DEP-GIT-PIN-BEHIND`, `DEP-PIN-BEHIND-WORKSPACE`, `DEP-LOCK-BEHIND-PYPI`, `DEP-EXACT-PIN-BEHIND`, `DEP-FLOOR-BEHIND`, `DEP-PYPI-STALE-VS-SOURCE`, `DEP-STANDARD-BEHIND`.

### Command Surface

```bash
# Audit one repository against workspace siblings and optionally PyPI
wellman deps check --root . --workspace-root /path/to/workspace --pypi --json

# Generate propose-only update plans (executionAuthorized: false)
wellman deps plan --root . --workspace-root /path/to/workspace --pypi --json

# Validate an update plan document against adapter registry and freshness rules
wellman deps validate-plan --plan plan.json

# Apply dependency manifest updates strictly inside a clean linked ticket worktree
wellman deps sync --root .worktrees/ticket-NNN--slug --workspace-root /path/to/workspace --pypi --apply --json

# Audit an entire workspace and optionally emit governed remediation tickets
wellman fleet deps --workspace-root /path/to/workspace --pypi --emit-planfile plan.json --json
```

### Delivery Boundaries

- **Propose-Only Authority**: `wellman deps plan` and `wellman fleet deps --emit-planfile` emit structured evidence (`executionAuthorized: false`) and never grant merge, review, or deployment authority.
- **Linked Worktree Isolation**: `wellman deps sync` refuses writes on primary checkouts or checkouts with unrelated dirty files, permitting only freshly allocated ticket carrier artifacts (`project/TICKETS.md`, `TODO.md`, `project/ticket-*`, `.subactor/`) inside a ticket worktree.
- **High-Risk Delivery Contracts**: Because `pyproject.toml` and lockfiles match `dependencyManifestPaths`, target repositories enforcing `GOV-DELIVERY-001` require an explicit `delivery` contract in `project/ticket-NNN/intent.json` alongside CI test verification and independent Validator approval.

<!-- docs:section limitations -->
## Limitations

- `wellman` maintains zero third-party runtime dependencies (`requires-python = ">=3.9"`), so network lookups to PyPI are opt-in (`--pypi`) and offline environments rely on workspace source discovery or cached indexes.
- `wellman deps sync` rewrites direct PEP 508 constraints and `git+https` pins in `pyproject.toml` (including quoted environment markers), but skips multi-line custom solver expressions, unpinned specs, or packages missing from both PyPI and workspace sources.
- Repositories with dirty primary checkouts, active external writer leases, pre-existing allocator drift, or unconfigured PyPI OIDC Trusted Publishers cannot be updated safely in an unattended batch pass.

<!-- docs:section next_actions -->
## Next Actions

1. Repair the PyPI OIDC Trusted Publisher configuration for `wellmanifest/wellman` so tagged releases (`0.22.0+` / `0.23.4+`) publish to PyPI instead of stopping at `0.21.0`.
2. Publish internal reusable libraries (`procache`, `uritime-urtlog`, and either PyPI `wellmanifest-governance` or standardized `wellman` installs) so downstream manifests do not fall back to broken `git+https` or unversioned pins.
3. Update `wellmanifest/repos.manifest` and `wellmanifest/STANDARDS.md` descriptions for `wellman` to match its unified standards runtime role.
4. Roll out `wellman fleet deps` remediation tickets repository-by-repository in clean linked ticket worktrees, enforcing Python compatibility matrices (`requires-python`) and independent Validator review.
