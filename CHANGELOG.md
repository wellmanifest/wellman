# Changelog

## [Unreleased]

## [0.30.4] - 2027-01-01

- Accept Planfile `0.1.138` in the Planfile adapter (`ticket-263`, `#295`). 0.30.3 refuses this version.
- Verify shared Planfile bindings for registered ticket worktrees (`ticket-262`, `PLF-44554`, `#294`).
- Recognize bounded released worktree records as historical metadata (`ticket-261`, `PLF-44522`, `#292`).
- Adopt verified squash settlement checks in `new-project` `0.20.190` (`ticket-260`, `PLF-44552`, `#291`).
- Keep `pyproject.toml` under its required integration owner (`ticket-259`, `PLF-44539`, `#289`).
- Skip legacy `wellmanifest.manifest/v1` without a ticket contract in the bundled worktree overlap check (`ticket-258`, `#286`).
- Recognize `wellmanifest/docs` revision `646a4917` in docs adoption checks (`ticket-257`, `PLF-44517`, `#285`).
- Accept completed worktree leases written before the lease schema (`ticket-256`, `#283`).
- Document removal of a passing run's own scratch directory (`ticket-255`, `#282`).

## [0.30.3] - 2026-12-31

- Accept Planfile 0.1.137 in both Planfile exports (`ticket-252`). 0.30.2 refuses this version.
- `wellman run` removes the `tmp` directory of its own run after pytest passes (`ticket-253`). Failed runs and other commands keep it, and `--keep-tmp` keeps it for a passing run.

## [0.30.2] - 2026-12-31

- Accept Planfile 0.1.136 in both Planfile exports (`ticket-250`). 0.30.1 refuses this version.

## [0.30.1] - 2026-12-30

- Accept Planfile 0.1.134 in both Planfile exports (`ticket-248`). 0.30.0 refuses this version.
- `wellman intake --at` passes an RFC 3339 evaluation time to the check (`ticket-247`).

## [0.30.0] - 2026-12-30

- Check coding tickets for autonomous work against the `wellmanifest/autonomy` admission contract, pinned to `7858d88` (`ticket-239`, `ticket-243` to `ticket-245`). A ticket without a named consent is held. `wellman check` reports the adoption, and the new intake command reports the decision and its reasons. It never grants permission to run a ticket.
- `wellman cotutorial run` passes `--command-timeout` on to CoTutorial (`ticket-240`).
- Accept Planfile 0.1.132 and 0.1.133 in both Planfile exports, with the versions declared in one place (`ticket-242`).

## [0.29.1] - 2026-12-27

- Fix `wellman check` in repositories that are deployed to Plesk and have not adopted the standard (`ticket-236`). 0.29.0 failed them with `GOV-PLESK-MISSING`; now they only get the `GOV-PLESK-STANDARD-MISSING` warning. Use 0.29.1 instead of 0.29.0.
- A missing `secrets` or `auth-lifecycle` descriptor is a warning when another registered standard needs that standard (`ticket-237`). An invalid descriptor stays an error.

## [0.29.0] - 2026-12-27

- Route `wellmanifest/plesk` to repositories deployed to Plesk (`ticket-233`). `wellman adopt auto` and `wellman recommend` read a Plesk project manifest, a `plesk:` target in `deployment.json` or a named Plesk publication script. `wellman check` warns with `GOV-PLESK-STANDARD-MISSING` until the standard is registered.
- Register `wellmanifest/plesk` and `wellmanifest/registry`, and check their contracts, the MCP registry and the fleet policy (`ticket-216` to `ticket-220`, `ticket-224`).
- Run the pinned Report and Logs checkers in `wellman check` (`ticket-232`, `ticket-234`).
- Check pinned `.wellmanifest` submodules (`ticket-228`, `ticket-229`) and unfinished worktrees with `GOV-WORKTREE-TOOLING-005` (`ticket-221`).
- Add `wellman cotutorial` and `wellman worktree` (`ticket-209`, `ticket-210`, `ticket-212`, `ticket-227`), and report specification, validator and application test status separately (`ticket-226`).
- Accept the Docs 0.7.0 policy pair, Policy DSL 1.1, Planfile 0.1.129 and the `uri`, `kvm` and `a2a` protocols (`ticket-213`, `ticket-225`, `ticket-230`, `ticket-231`).

## [0.28.0] - 2026-12-22

- `wellman check` runs `benefit check` by default (`ticket-205`, `ticket-206`). A version requirement that the project's environment breaks is `GOV-BENEFIT-001` ERROR. Libraries behind their source and urgent upstream defects are warnings, and missing evidence is `GOV-BENEFIT-002` INFO.

## [0.27.0] - 2026-12-20

- Validate the alternate `.cache.json` declaration alongside a real `.cache` directory under the published `wellmanifest/cache` 0.2.0 contract at `7336398ba2c4ced7a28a4a21c48db1c51fc09aa6`, preserve existing data, and reject ambiguous or unsafe declaration locations.

## [0.26.0] - 2026-12-20

- Register and validate `wellmanifest/cache` project `.cache` declarations and enforce new-project `requiredFiles` during `wellman check`, using the published `wellmanifest/cache` v0.1.0 schema at revision `39cddea96e386afeffa8049d01d072698dc75787`.

## [0.25.0] - 2026-12-19

### Added
- Add `wellman delivery measure`, which splits the time from opening a pull request to its merge into stages and names the slow one, and `wellman delivery test-budget`, which holds a CI test command to a time budget (`ticket-194`).
- Register the Live standard and check its public diagnostic histories and reviewed question set offline (`ticket-192`, `ticket-193`).
- Add the offline API contract and cross-surface plan parity checks (`ticket-188`).

### Fixed
- Accept canonical `wellmanifest.com` schema URLs (`ticket-189`).
- Preserve Git discovery boundaries in SemVer validation (`ticket-191`).

## [0.24.0] - 2026-12-08

### Added
- Add `wellmanifest/semver` `SEMVER-025`/`SEMVER-026` material-change bump enforcement (`wellman.semver_bump`), `wellman semver check-bump`, `wellman semver bump` / `wellman bump` CLI helpers, and `schemas/bump-policy.schema.json` (`ticket-155`).

### Fixed
- Inspect called same-package CLI helpers and module-level `try`/`if`/`with` definitions in `PYTHON-DIST-002` (`ticket-153`, `ticket-154`, `ticket-156`).

### Changed
- Bump `wellman` release metadata to `0.24.0` (`ticket-157`).

## [0.23.8] - 2026-12-08

### Added
- Validate `wellmanifest.service-update-policy/v1` descriptors and semantic invariants in `wellman.deployment_check` (`ticket-151`).
- Register `sorust`, `scope`, `webpage`, and `usermanual` standards and S1 checkers (`ticket-149`).

### Changed
- Enhance manifest router defaults in `wellman adopt` and `wellman recommend` (`ticket-150`).
- Bump `wellman` release metadata to `0.23.8` (`ticket-152`).

## [0.23.7] - 2026-12-08

### Fixed
- Recognize Click `@click.version_option()` in `PYTHON-DIST-002` introspection checks [ticket-147].

### Changed
- Bump `wellman` release metadata to `0.23.7` [ticket-148].

## [0.23.6] - 2026-12-08

### Fixed
- Normalize PEP 440 and SemVer dev versions in `PYTHON-DIST-001` [ticket-144].
- Resolve CLI modules under setuptools `packages.find` `where` roots in `PYTHON-DIST-002` [ticket-143].

### Changed
- Adopt `wellmanifest/new-project` `0.20.168` [ticket-145].
- Prepare `wellman` release `0.23.6` [ticket-146].

## [0.23.5] - 2026-12-03

### Changed
- Bump release metadata to `0.23.5` [ticket-142].

## [0.23.4] - 2026-11-30

### Fixed
- Report the installed wheel version when a consumer has its own VERSION file [ticket-132].
- Validate canonical POA process declarations and retain action-list validation for legacy descriptors [ticket-131].

## [0.23.3] - 2026-11-21

### Added
- Register and implement `wellmanifest/gui` and `wellmanifest/brand` checkers so all 55 catalog standards have S1 coverage [ticket-118, PLF-010].

### Fixed
- Block `main`/primary-checkout write guidance in `wellman fleet` dispatch output (`_primary_checkout_write_blocker`) [ticket-116, PLF-006].
- Surface `redup` reuse evidence discovery hints in `wellman adopt` and `GOV-REUSE-NO-RECEIPT` remediation in `wellman check` [ticket-117, PLF-004, PLF-005].

### Changed
- Declare optional `analysis` extra (`code2llm`) in `pyproject.toml` and emit install guidance when absent [ticket-115, PLF-003].
- Bump release metadata to `0.23.3` [ticket-119].

## [0.23.2] - 2026-11-21

### Fixed
- Accept `new-project` lease phases and legacy worktree records in catalog checkers [ticket-111].
- Skip foreign `*worktree-lease/vN` records in `wellmanifest/authority-lifecycle` conformance checking [ticket-112].

### Changed
- Adopted `wellmanifest/new-project` `0.20.162` governance baseline [ticket-109] and bumped release metadata to `0.23.2` [ticket-113].

## [0.23.1] - 2026-11-18

### Fixed
- Accept the optional `coordination.idleTakeover` policy in the bundled governance checker. Released 0.23.0 rejected every manifest adopted from wellmanifest/new-project 0.20.15x with `GOV-MANIFEST-001` [ticket-104].
- Allow complete bounded worktree conformance scans in the runner [ticket-106].
- Publish both fixes as 0.23.1 so a released `wellman check` no longer fails current adopters [ticket-108].

## [0.23.0] - 2026-11-10

### Added
- Reach 100% (`53/53`) S1 static conformance checker coverage across `STANDARDS_CATALOG`, adding checkers for `wellmanifest/uri` [ticket-098], `wellmanifest/python` [ticket-099], and the remaining 14 catalog standards (`audit-trail`, `data-sovereignty`, `docs`, `fleet-governance`, `github`, `governance-surface`, `llm`, `logging`, `media-pipeline`, `onedev`, `python-packaging`, `safety-interlocks`, `test`, `validation-ladder`) [ticket-100].

### Fixed
- Sync bundled `ticket_activity.py` (`_worktree_registration` checkout isolation) and `worktree_overlap_check.py` (deduplicated `unignored_dirty_paths`, skipped `git merge-tree` for disjoint shared-default pairs), and raise `ConformanceRunner.check_worktrees` timeout to `180s` [ticket-101].
- Prefer source-checkout `VERSION` in `wellman.__version__` before installed distribution metadata so source-tree CLI and test runs never report stale site-packages versions [ticket-102].

## [0.22.0] - 2026-11-10

### Added
- Implement S1 static conformance checkers for `wellmanifest/nohardcode`, `wellmanifest/semver`, and `wellmanifest/ssot` in `domain_pack_checkers.py` [ticket-096].
- Implement S1 static conformance checkers for conformance standard packs (`wellmanifest/conformance-*` and sibling static contracts) [ticket-095].
- Register `conformance.py` standard packs in `STANDARDS_CATALOG` [ticket-093] and Python capability/schema SSOT pack [ticket-090].

### Fixed
- Support `wellmanifest/docs` `0.6.0` pin in `SUPPORTED_DOCS_POLICIES` [ticket-094].
- Reject unverified conformance checks, require native fleet admission, and batch native selection exports without redundant rewrites [ticket-092].
- Skip virtualenv and dependency trees during `nohardcode` path scanning [ticket-091].

## [0.21.0] - 2026-10-31

### Added
- `wellman multipack validate MANIFEST` exposes offline candidate validation as structured JSON outside a Git checkout.
- Multipack descriptors preserve URI namespaces, optionally use independent stable artifact versions, and distinguish internal cores with `publish: false`.
- The illustrative npm/PyPI family and installed-wheel verification retain declaration-only results and no execution or publication authority.

## [0.20.46] - 2026-10-13

### Added
- `wellmanifest/ssot` and `wellmanifest/semver` are registered as reference-only
  S0 standards (aliases `ssot`, `semver`), so `wellman adopt auto --standard`
  accepts them [ticket-056].

### Notes
- PyPI already carried 0.20.45 while the repository declared 0.20.38; this
  release continues above the published version [ticket-057].

### Added
- `wellman adopt` writes `.governance/local-ci-publication.json` with the
  unrestricted default (local OneDev + Validator for every repository) when it
  is absent, and keeps an existing adopter restriction [ticket-011].
- `wellman check` reports an invalid local CI publication scope as
  `GOV-LOCAL-CI-001` while the unrestricted default applies [ticket-008].

## [0.20.38] - 2026-10-02

### Fixed
- Admit registered Worktrees v5 branches named `ticket/NNN-slug`, matching
  their `ticket-NNN--slug` directory. Keep rejecting mismatched identities,
  legacy branch spellings, detached delivery worktrees and noncanonical paths
  [ticket-021].

## [0.20.37] - 2026-09-19

### Added
- Additive language-independent standard requirements registration and explicit non-Git bootstrap.
- Pinned self-adoption of new-project 0.20.38 with governance enforcement in the pytest lifecycle and corrected protected-review guidance.

### Fixed
- Resolve adoption to the active Git checkout from nested directories, including linked worktrees.
- Reject symlink destinations and inherited Git overrides that could redirect repository metadata.

### Documentation
- Distinguish repository-owned metadata and reports from external protected controller state, and registration from enforced conformance.

### Fixed
- Reject unknown standards before adoption and preserve an existing adoption manifest unless `--force` is explicit.
- Make `check --standard` fail closed when the named standard is unknown or has no implemented checker.
- Record the running Wellman version in new adoption manifests and describe adoption as a scaffold until all findings are resolved.

## [0.20.35] - 2026-09-19

### Docs
- Update README.md

## [0.20.35] - 2026-09-19

### Docs
- Update README.md

## [0.20.34] - 2026-09-19

### Docs
- Update README.md

### Other
- Update uv.lock

## [0.20.34] - 2026-09-19

### Docs
- Update README.md

## [0.20.33] - 2026-09-19

### Docs
- Update CHANGELOG.md
- Update README.md

### Test
- Update tests/__init__.py
- Update tests/test_cli.py
- Update tests/test_registry.py
- Update tests/test_runner.py
- Update tests/test_validator.py

### Other
- Update .env.example
- Update .gitignore
- Update VERSION
- Update src/wellman/schemas/adoption-bindings.schema.json
- Update src/wellman/schemas/agent-hosts.schema.json
- Update src/wellman/schemas/agent.schema.json
- Update src/wellman/schemas/approval-evidence.schema.json
- Update src/wellman/schemas/branch-intent-reconciliation.schema.json
- Update src/wellman/schemas/change-evaluation.schema.json
- Update src/wellman/schemas/decision-record.schema.json
- ... and 32 more files


All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.20.32] - 2026-09-19

### Added
- Initial standalone release of `wellman` (Wellmanifest Unified Standards Runtime).
- Standards registry covering all 24+ Wellmanifest standards (new-project, git-lifecycle, worktrees, ticket-lifecycle, merge, validation-attestation, agent, docs, dsl, code-dsl, nl-dsl-llm, authority-lifecycle, repair-lifecycle, deployment, etc.).
- Governance profiles: `baseline`, `domain-pack`, `runtime-service`, `agent-executor`, `deployment`, `full`.
- Conformance validation engine with finding codes (`GOV-*`, `STD-PACK-*`).
- Bundled schemas directory with 38+ JSON schemas for offline verification.
- Unified CLI with commands: `standards`, `info`, `profiles`, `check`, `adopt`, `validate`, `gate`, `version`.
- Programmatic Python API for standards inspection and compliance checks.
