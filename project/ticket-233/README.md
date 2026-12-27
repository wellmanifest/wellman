# Ticket 233: Route the Plesk standard to repositories deployed to Plesk

- **ID**: ticket-233
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-27

## Goal and scope

The owner asked on 2026-12-27 that Wellmanifest complete the Plesk standard
automatically in repositories deployed to Plesk.

`wellman adopt auto` and `wellman recommend` now read declared deployment files
(a Plesk project manifest, a `plesk:` target in `deployment.json`, or a named
Plesk publication script) and add `wellmanifest/plesk` with its dependencies.
`wellman check` warns with `GOV-PLESK-STANDARD-MISSING` until it is registered,
so `wellman fleet check` lists every repository that still needs it.

Mentions in documentation, templates and examples do not count. The change
contacts no host and changes no repository by itself.

## Acceptance criteria

- [x] AC-01: The owner requested this scope on 2026-12-27.
- [x] AC-02: Each kind of deployment evidence adds the standard and its dependencies.
- [x] AC-03: Documentation, templates, examples, symlinks and other targets do not route.
- [x] AC-04: A missing registration is a warning; existing entries are preserved.
- [x] AC-05: The complete test suite passes.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
