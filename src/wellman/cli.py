"""Wellman Command-Line Interface.

Unified CLI for managing, validating, and enforcing all Wellmanifest standards.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Set

from wellman import __version__
from wellman.registry import (
    CONFORMANCE_LEVELS,
    PROFILES_CATALOG,
    STANDARDS_CATALOG,
    get_profile,
    get_standard,
    list_profiles,
    list_standards,
)
from wellman.runner import ConformanceRunner, _worktree_admission
from wellman.validator import Finding, StandardsValidator, load_bundled_schema, validate_json_structure
from wellman.docs_adoption import render_adoption
from wellman.fleet import (
    apply_plan,
    build_plan,
    check_fleet,
    discover_repositories,
    emit_standardization_tickets,
    feed_to_planfile,
    sync_fleet_agents,
    trigger_koru_execution,
    trigger_taskand_execution,
)
from wellman.repository import RepositoryIdentityError


def _conformance_context(requested, *, require_repository):
    """Bind Git checks to their actual checkout; static checks keep their target."""
    from wellman.adoption import repository_root, safe_path

    try:
        root = repository_root(requested) if require_repository else safe_path(requested)
        admission = _worktree_admission(root) if require_repository or (root / ".git").exists() else None
        return root, admission
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        root = Path(requested).absolute()
        return root, Finding(
            code="GOV-WORKTREE-ADMISSION-005",
            message=f"Cannot establish the requested check context: {error}",
            path=str(root),
            remediation="Select an existing readable Git checkout without symlinked path components.",
        )


def _report_layers(scope: str, valid: bool) -> dict[str, dict[str, object]]:
    """Name what this report proves; a passed check never implies tested code."""
    return {
        "specification": {"status": "passed" if valid else "failed", "scope": scope},
        "validator": {
            "name": "wellman", "version": __version__,
            "registered_standards": len(STANDARDS_CATALOG),
        },
        "application_tests": {"status": "not_run"},
    }


def print_banner() -> None:
    print(f"wellman v{__version__} — Wellmanifest Unified Standards Runtime")


def cmd_version(args: argparse.Namespace) -> int:
    print(f"wellman {__version__}")
    print(f"Standards suite: wellmanifest 0.20.x")
    print(f"Registered standards: {len(STANDARDS_CATALOG)}")
    print(f"Registered profiles: {len(PROFILES_CATALOG)}")
    return 0


def cmd_standards(args: argparse.Namespace) -> int:
    standards = list_standards()

    if args.json:
        out = [s.to_dict() for s in standards]
        print(json.dumps(out, indent=2))
        return 0

    print_banner()
    print(f"\nSupported Wellmanifest Standards ({len(standards)} registered):\n")
    fmt = "{:<32} {:<6} {:<24} {:<40}"
    print(fmt.format("STANDARD ID", "LEVEL", "EXECUTION MODEL", "NAME"))
    print("-" * 105)

    for std in sorted(standards, key=lambda s: s.id):
        print(fmt.format(std.id, std.minimum_level, std.execution_model, std.name[:38]))

    print("\nRun `wellman info <standard-id>` for detailed specification and schemas.")
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    std = get_standard(args.standard_id)
    if not std:
        print(f"Error: Unknown standard '{args.standard_id}'.", file=sys.stderr)
        print("Run `wellman standards` to view available standards.", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(std.to_dict(), indent=2))
        return 0

    print_banner()
    print(f"\nStandard: {std.name} ({std.id})")
    print("=" * 60)
    print(f"Owner:           {std.owner}")
    print(f"Description:     {std.description}")
    print(f"Minimum Level:   {std.minimum_level} ({CONFORMANCE_LEVELS.get(std.minimum_level, '')})")
    print(f"Execution Model: {std.execution_model}")
    print(f"Documentation:   {std.docs_url or 'N/A'}")

    if std.owns:
        print("\nOwned Concerns:")
        for own in std.owns:
            print(f"  ✓ {own}")

    if std.excludes:
        print("\nExcluded Concerns:")
        for exc in std.excludes:
            print(f"  ✗ {exc}")

    if std.schemas:
        print("\nAssociated Schemas:")
        for schema in std.schemas:
            print(f"  • {schema}")

    return 0


def cmd_profiles(args: argparse.Namespace) -> int:
    profiles = list_profiles()

    if args.json:
        out = [p.to_dict() for p in profiles]
        print(json.dumps(out, indent=2))
        return 0

    print_banner()
    print(f"\nWellmanifest Adoption Profiles:\n")

    for p in profiles:
        print(f"Profile: {p.name}")
        print(f"  Description: {p.description}")
        if p.extends:
            print(f"  Extends:     {', '.join(p.extends)}")
        print("  Requirements:")
        for req in p.requirements:
            print(f"    - {req.get('id')} ({req.get('minimumLevel')})")
        print()

    return 0


def _installed_governance_check(args: argparse.Namespace) -> int:
    """Delegate only to the installed governance distribution in isolated Python."""
    bootstrap = '''
import importlib.util
import runpy
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

try:
    if sys.prefix == sys.base_prefix:
        raise ValueError("an isolated tool environment is required")
    installed = distribution("wellmanifest-governance")
    entries = [(e.name, e.value) for e in installed.entry_points
               if e.group == "console_scripts"]
    if entries != [("wellman-governance", "wellmanifest_governance_runtime.check:main")]:
        raise ValueError("incompatible governance entry point")
    owned = {Path(installed.locate_file(f)).resolve() for f in installed.files or ()}
    spec = importlib.util.find_spec("wellmanifest_governance_runtime")
    if spec is None or spec.origin is None:
        raise ValueError("governance module is missing")
    package = Path(spec.origin).resolve().parent
    if not package.is_relative_to(Path(sys.prefix).resolve()):
        raise ValueError("governance module is outside the tool environment")
    if any(package / name not in owned for name in ("__init__.py", "__main__.py", "check.py")):
        raise ValueError("governance module is not owned by its installed distribution")
except (PackageNotFoundError, OSError, ValueError) as error:
    print("GOV-RUNTIME-MISSING: install an independently approved wellmanifest-governance "
          "wheel into this tool environment: " + str(error), file=sys.stderr)
    raise SystemExit(2)
sys.argv[0] = "wellman-governance"
runpy.run_module("wellmanifest_governance_runtime", run_name="__main__")
'''
    command = [sys.executable, "-I", "-c", bootstrap, "check", "--root", args.root, "--actor", "ci"]
    if args.json:
        command.append("--json")
    if args.base:
        command.extend(["--base", args.base, "--head", args.head])
    try:
        return subprocess.run(command, check=False).returncode
    except OSError as error:
        print(f"GOV-RUNTIME-MISSING: governance runtime could not execute: {error}", file=sys.stderr)
        return 2


def cmd_advise(args: argparse.Namespace) -> int:
    from wellman.advise import advise, render
    root = Path(args.root).resolve()
    if not (root / ".git").exists():
        print(f"Not a repository checkout: {root}", file=sys.stderr)
        return 2
    result = advise(root, ConformanceRunner(root).run_all(), llm=args.llm, timeout=max(1.0, min(args.timeout, 120.0)))
    print(json.dumps(result, indent=2, default=str) if args.json else render(result))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    actor, base, head = (getattr(args, name, None) for name in ("actor", "base", "head"))
    has_range = base is not None or head is not None
    if actor and getattr(args, "deliverable", None):
        print("Use aggregate check for --deliverable; CI governance is a separate gate.", file=sys.stderr)
        return 2
    if ((has_range and (not base or not head or not actor)) or (actor and args.standard)):
        print("Use --base and --head together with --actor ci; --standard selects aggregate checks only.", file=sys.stderr)
        return 2
    if actor == "ci":
        return _installed_governance_check(args)
    selected_standard = get_standard(args.standard) if args.standard else None
    root, admission = _conformance_context(
        args.root or ".",
        require_repository=not args.standard or args.standard in {"wellmanifest/worktrees", "wellmanifest/git-lifecycle"},
    )
    runner = ConformanceRunner(root)
    if args.standard and selected_standard is None:
        findings = [
            Finding(
                code="GOV-STANDARD-UNKNOWN",
                message=f"Unknown standard '{args.standard}'.",
                remediation="Run `wellman standards` to view registered standards.",
            )
        ]
    elif admission is not None:
        findings = [admission]
    elif selected_standard is not None:
        findings = runner.run_standard(selected_standard.id)
    else:
        findings = runner.run_all()
    if getattr(args, "deliverable", None):
        delivery = _docs_result(args, "complete")
        if not delivery.get("ok"):
            findings.append(Finding(
                code="DOCS-DELIVERY-001", message=json.dumps(delivery),
                remediation="Prepare and complete the explicit document in its owning checkout.",
            ))
    if not args.standard and admission is None:
        from wellman.benefit_check import check_known_causes
        # Host evidence stays out of run_all(), whose result CI must be able to repeat.
        findings.extend(check_known_causes(root))
    errors = [f for f in findings if f.severity == "ERROR"]
    warnings = [f for f in findings if f.severity == "WARNING"]

    if args.json:
        out = {
            "root": str(root),
            "valid": len(errors) == 0,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "findings": [f.to_dict() for f in findings],
            "validation_scope": args.standard or "implemented-checks",
            "runtime_enforcement": "not_checked",
            **_report_layers(args.standard or "implemented-checks", not errors),
        }
        print(json.dumps(out, indent=2))
        return 0 if not errors else 1

    print_banner()
    print(f"\nChecking standards compliance in: {root}")
    print("-" * 60)

    if not findings:
        print("✓ The selected implemented conformance checks passed.")
        print("Runtime enforcement was not checked. Application tests were not run.")
        return 0

    for f in findings:
        color_prefix = {"ERROR": "❌", "INFO": "ℹ️ "}.get(f.severity, "⚠️ ")
        print(f"{color_prefix} {f}")
        if f.remediation:
            print(f"   Remediation: {f.remediation}")

    print(f"\nSummary: {len(errors)} error(s), {len(warnings)} warning(s)")
    print("Application tests were not run.")
    return 1 if errors else 0


def _artifact_path(root: Path, value: str, *, receipt: bool = False) -> Path:
    """Bind an artifact to one checkout, including its existing ancestors."""
    from wellman.adoption import safe_path

    relative = Path(value)
    if not value or not relative.parts or relative.is_absolute() or ".." in relative.parts or "\\" in value:
        raise ValueError("Artifact paths must be repository-relative without traversal")
    if receipt and (relative.parts[:2] != (".subactor", "receipts") or len(relative.parts) < 3):
        raise ValueError("Preparation evidence belongs under .subactor/receipts/")
    if not receipt and relative.parts[0] in {".git", ".subactor", ".worktrees"}:
        raise ValueError("Recovery, cache and other worktrees are not document delivery")
    destination = safe_path(root / relative)
    destination.relative_to(root)
    for parent in (destination, *destination.parents):
        if parent == root:
            break
        if (parent / ".git").exists():
            raise ValueError("Artifact belongs to a different checkout")
    return destination


def _docs_runtime(directory: str, expected: str) -> dict[str, bytes]:
    """Read once, bind all executable/package bytes, then run only that snapshot."""
    from wellman.adoption import safe_path

    if not re.fullmatch(r"[0-9a-f]{64}", expected or ""):
        raise ValueError("An independently supplied Docs runtime SHA256 is required")
    root = safe_path(directory)
    files = {}
    size = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Docs runtime must not contain symlinks")
        if path.is_dir():
            continue
        if not path.is_file() or path.suffix == ".pyc":
            raise ValueError("Docs runtime must contain regular source files only")
        size += path.stat().st_size
        if size > 16 * 1024 * 1024 or len(files) >= 256:
            raise ValueError("Docs runtime exceeds the bounded package size")
        files[path.relative_to(root).as_posix()] = path.read_bytes()
    inventory = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    digest = hashlib.sha256(json.dumps(inventory, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest != expected or "check.py" not in files or "policy.json" not in files:
        raise ValueError("Docs runtime digest mismatch or incomplete package")
    return files


def _docs_result(args: argparse.Namespace, mode: str) -> dict:
    try:
        root, admission = _conformance_context(args.root, require_repository=True)
        if admission is not None:
            raise ValueError(str(admission))
        deliverable = _artifact_path(root, args.deliverable)
        revision = args.docs_standard_revision
        if not re.fullmatch(r"[0-9a-f]{40}", revision or ""):
            raise ValueError("An independently supplied immutable Docs revision is required")
        receipt = None
        if mode == "prepare":
            if not all((args.kind, args.document_id, args.scope, args.receipt)):
                raise ValueError("Preparation requires kind, id, scope and a new receipt path")
            receipt = _artifact_path(root, args.receipt, receipt=True)
            if receipt.exists():
                raise ValueError("Preparation receipt already exists; preserve the prior observation")
        else:
            if not deliverable.is_file():
                raise ValueError("Explicit deliverable is missing")
            if not re.fullmatch(r"[0-9a-f]{40}", args.docs_base or ""):
                raise ValueError("Completion requires the exact trusted base SHA")
            prepared = _artifact_path(root, args.prepared_plan, receipt=True)
            if not prepared.is_file():
                raise ValueError("Preparation receipt is missing")
        files = _docs_runtime(args.docs_runtime_root, args.docs_runtime_sha256)
        # Snapshot under the admitted owner, never shared host scratch or another checkout.
        cache = _artifact_path(root, ".subactor/receipts/docs-runtime", receipt=True)
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="check-", dir=cache) as temporary:
            runtime = Path(temporary)
            for name, data in files.items():
                target = runtime / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            command = [sys.executable, "-I", "-S", "-B", str(runtime / "check.py"),
                       "--root", str(root), "--standard-revision", revision,
                       "--deliverable", args.deliverable, "--" + mode]
            if mode == "prepare":
                command += ["--kind", args.kind, "--id", args.document_id, "--scope", args.scope]
            else:
                command += ["--base", args.docs_base, "--prepared-plan", str(prepared)]
            environment = {key: value for key, value in os.environ.items()
                           if not key.startswith(("GIT_", "PYTHON"))}
            environment.update(TMPDIR=temporary, TMP=temporary, TEMP=temporary)
            completed = subprocess.run(command, cwd=root, env=environment,
                                       capture_output=True, text=True, timeout=60, check=False)
        if completed.returncode:
            return {"ok": False, "code": "DOCS_CHECK_FAILED", "exit_code": completed.returncode,
                    "stdout": completed.stdout[:4096], "stderr": completed.stderr[:4096]}
        result = json.loads(completed.stdout)
        if not isinstance(result, dict) or completed.returncode or result.get("ok") is not True:
            return {"ok": False, "code": "DOCS_CHECK_FAILED", "result": result}
        if mode == "complete":
            completion = result.get("completion")
            if not isinstance(completion, dict) or completion.get("ready") is not True:
                raise ValueError("Docs runtime did not attest explicit document completion")
        if mode == "prepare":
            plan = result.get("plan", {})
            if (not isinstance(plan, dict) or plan.get("path") != args.deliverable or plan.get("standard_revision") != revision
                    or plan.get("owner") != plan.get("repository") or not plan.get("owner")):
                raise ValueError("Docs preparation did not bind the requested owner/path/revision")
            # Recheck ancestors before the sole durable write. Exclusive creation preserves evidence.
            receipt = _artifact_path(root, args.receipt, receipt=True)
            receipt.parent.mkdir(parents=True, exist_ok=True)
            with receipt.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(result, indent=2) + "\n")
        return result
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        return {"ok": False, "code": "DOCS_DELIVERY_BOUNDARY", "message": str(error)}


def cmd_docs(args: argparse.Namespace) -> int:
    result = _docs_result(args, args.docs_mode)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") is True else 1


def _docs_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--docs-runtime-root", help="Independently installed Docs standard package directory")
    parser.add_argument("--docs-runtime-sha256", help="Trusted SHA256 of the complete package inventory")
    parser.add_argument("--docs-standard-revision", help="Trusted immutable Docs revision")
    parser.add_argument("--docs-base", help="Exact trusted base SHA for completion")
    parser.add_argument("--prepared-plan", help="Project-relative preparation receipt")


def cmd_gate(args: argparse.Namespace) -> int:
    """Run canonical deterministic governance gate."""
    root, admission = _conformance_context(args.root or ".", require_repository=True)
    if admission is not None:
        print(f"❌ {admission}", file=sys.stderr)
        if admission.remediation:
            print(f"   Remediation: {admission.remediation}", file=sys.stderr)
        return 1
    runner = ConformanceRunner(root)
    extra_args = []
    if args.preflight:
        extra_args.append("--preflight")
    if args.workstream:
        extra_args.extend(["--workstream", args.workstream])
    if args.ticket:
        extra_args.extend(["--ticket", args.ticket])
    return runner.run_canonical_gate(extra_args)


def cmd_validate(args: argparse.Namespace) -> int:
    target_file = Path(args.file).resolve()
    if not target_file.is_file():
        print(f"Error: File '{target_file}' not found.", file=sys.stderr)
        return 1

    schema_name = args.schema
    if not schema_name:
        # Infer schema from filename
        schema_name = target_file.name.replace(".json", "")

    schema = load_bundled_schema(schema_name)
    if not schema:
        print(f"Error: Schema '{schema_name}' not found in bundled schemas.", file=sys.stderr)
        return 1

    try:
        data = json.loads(target_file.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Error reading JSON from '{target_file}': {e}", file=sys.stderr)
        return 1

    findings = validate_json_structure(data, schema)
    if findings:
        print(f"❌ Validation failed for {target_file.name} against schema {schema_name}:")
        for f in findings:
            print(f"  • {f}")
        return 1

    print(f"✓ {target_file.name} is valid against schema {schema_name}.")
    return 0


def cmd_adopt(args: argparse.Namespace) -> int:
    from wellman.adoption import register, repository_root, safe_path
    try:
        root = repository_root(args.root or '.', bootstrap=args.bootstrap)
        for name in ('manifest.json', 'manifest.lock.json', 'standard-packs.json', 'standard-requirements.json'):
            safe_path(root / '.governance' / name)
    except (OSError, ValueError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    if args.standard_id == 'auto':
        try:
            if args.force:
                raise ValueError('--force is not supported by additive auto registration')
            result = register(root, args.profile, standards=args.standard, dry_run=args.dry_run,
                              reconcile_lock_from=args.reconcile_lock_from,
                              expected_lock_sha256=args.expected_lock_sha256)
        except (OSError, ValueError, TypeError, UnicodeError) as error:
            print(f'Error: {error}', file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            action = 'Would register' if args.dry_run else 'Registered'
            print(f"{action} {len(result['registration']['requirements'])} required standards: {result['path']}")
            print('Requirements only: adoption pins, conformance and protected enforcement remain unverified.')
        return 0
    if args.dry_run or args.profile or args.standard or args.json or args.reconcile_lock_from or args.expected_lock_sha256:
        print('Error: --dry-run, --profile, --standard and --json require adopt auto.', file=sys.stderr)
        return 1
    std = get_standard(args.standard_id)
    profile = get_profile(args.standard_id)

    gov_dir = root / ".governance"
    manifest_path = gov_dir / "manifest.json"
    if std is None and profile is None:
        print(f"Error: Unknown standard or profile '{args.standard_id}'.", file=sys.stderr)
        print("Run `wellman standards` or `wellman profiles` to view supported values.", file=sys.stderr)
        return 1
    if manifest_path.exists() and not args.force:
        print(
            f"Error: {manifest_path} already exists; refusing to overwrite it without --force.",
            file=sys.stderr,
        )
        return 1

    # A scaffold is not an updater for an immutable native adoption.
    native_adoption = (gov_dir / 'manifest.lock.json').exists()
    if manifest_path.exists():
        try:
            existing = json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError, ValueError, UnicodeError) as error:
            print(f'Error: cannot inspect existing adoption: {error}', file=sys.stderr)
            return 1
        schema = existing.get('schema') if isinstance(existing, dict) else None
        native_adoption = native_adoption or (
            isinstance(schema, str) and schema.startswith('new-project.governance/')
        )
    if native_adoption:
        print('Error: explicit scaffold adoption cannot replace native governance, even with --force; '
              'use the pinned new-project adoption/updater. '
              'Use adopt auto for additive requirement registration.', file=sys.stderr)
        return 1

    selected_profiles = [profile.name] if profile else []
    selected_standards = [std.id] if std else []
    try:
        # Validate the registration before the legacy scaffold writes anything.
        register(root, selected_profiles, standards=selected_standards, dry_run=True)
    except (OSError, ValueError, UnicodeError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1

    def profile_includes(profile_name: str, target: str, seen: Optional[Set[str]] = None) -> bool:
        seen = seen or set()
        if profile_name in seen:
            return False
        seen.add(profile_name)
        current = get_profile(profile_name)
        if current is None:
            return False
        if any(item.get("id") == target for item in current.requirements):
            return True
        return any(profile_includes(parent, target, seen) for parent in current.extends)

    adopts_docs = bool(std and std.id == "wellmanifest/docs") or bool(
        profile and profile_includes(profile.name, "wellmanifest/docs")
    )
    docs_content = None
    if adopts_docs:
        try:
            docs_content = render_adoption(root, args.repository)
        except RepositoryIdentityError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if docs_content is not None:
        docs_path = gov_dir / "docs.json"
        if docs_path.exists() and not args.force:
            try:
                existing = docs_path.read_text(encoding="utf-8")
            except OSError as exc:
                print(f"Error: cannot read {docs_path}: {exc}", file=sys.stderr)
                return 1
            if existing != docs_content:
                print(
                    f"Error: {docs_path} already contains a different repository binding; "
                    "use --force only after reviewing it.",
                    file=sys.stderr,
                )
                return 1

    gov_dir.mkdir(parents=True, exist_ok=True)
    print(f"Adopting '{args.standard_id}' into {root}...")
    manifest_data = {
        "schema": "wellmanifest.manifest/v1",
        "standard": {
            "id": std.id if std else (f"profile:{profile.name}" if profile else args.standard_id),
            "version": __version__,
        },
    }
    manifest_path.write_text(json.dumps(manifest_data, indent=2) + "\n", encoding="utf-8")
    print(f"✓ Created {manifest_path.relative_to(root)}")

    # Copy standard-packs.json
    bundled_packs = Path(__file__).parent / "schemas" / "standard-packs.json"
    if bundled_packs.is_file():
        target_packs = gov_dir / "standard-packs.json"
        if not target_packs.exists():
            target_packs.write_text(bundled_packs.read_text(encoding="utf-8"), encoding="utf-8")
            print(f"✓ Attached {target_packs.relative_to(root)}")

    try:
        register(root, selected_profiles, standards=selected_standards)
    except (OSError, ValueError, UnicodeError) as error:
        print(f'Error: scaffold created but requirement registration failed: {error}', file=sys.stderr)
        return 1

    if docs_content is not None:
        docs_path = gov_dir / "docs.json"
        if not docs_path.exists() or args.force:
            docs_path.write_text(docs_content, encoding="utf-8")
            print(f"✓ Created {docs_path.relative_to(root)}")

    print("✓ Adoption scaffolded. Requirements registered, not verified. Run `wellman check` and resolve remaining findings before treating it as conformant.")
    return 0


def _print_fleet_payload(payload: object, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    if isinstance(payload, dict) and "repositories" in payload:
        repositories = payload["repositories"]
        for item in repositories:
            if isinstance(item, dict):
                status = "READY" if item.get("ready", item.get("valid", False)) else "BLOCKED"
                if "status" in item:
                    status = str(item["status"]).upper()
                print(f"{status}: {item.get('path', '<unknown>')}")
                for action in item.get("actions", []):
                    print(f"  action: {action}")
                for blocker in item.get("blockers", []):
                    print(f"  blocker: {blocker}")
                for finding in item.get("findings", []):
                    print(f"  finding: {finding.get('code', 'UNKNOWN')}: {finding.get('message', '')}")
            elif isinstance(item, str):
                print(item)
        if "ready" in payload or "blocked" in payload:
            print(f"ready={payload.get('ready', 0)} blocked={payload.get('blocked', 0)}")
        elif "valid" in payload:
            print(f"valid={payload['valid']} repositories={len(repositories)}")
        elif "synchronized_count" in payload:
            print(f"synchronized={payload['synchronized_count']} repositories={len(repositories)}")
        return
    for item in payload if isinstance(payload, list) else []:
        print(item)


def cmd_fleet_discover(args: argparse.Namespace) -> int:
    repositories = discover_repositories(Path(args.root), args.recursive)
    payload = {"root": str(Path(args.root).resolve()), "repositories": [str(path) for path in repositories]}
    _print_fleet_payload(payload, args.json)
    return 0


def cmd_fleet_sync_agents(args: argparse.Namespace) -> int:
    payload = sync_fleet_agents(Path(args.root), args.recursive, overwrite=getattr(args, "overwrite", False))
    _print_fleet_payload(payload, args.json)
    return 0


def cmd_fleet_plan(args: argparse.Namespace) -> int:
    try:
        payload = build_plan(
            Path(args.root), args.target, args.recursive, args.allow_dirty, args.update_manifests
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    _print_fleet_payload(payload, args.json)
    return 0 if payload["blocked"] == 0 else 2


def cmd_fleet_adopt(args: argparse.Namespace) -> int:
    try:
        plan = build_plan(
            Path(args.root), args.target, args.recursive, args.allow_dirty, args.update_manifests
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not args.apply:
        _print_fleet_payload(plan, args.json)
        print("dry-run only; pass --apply to write changes", file=sys.stderr)
        return 0 if plan["blocked"] == 0 else 2
    payload = apply_plan(plan, args.target, args.update_manifests, emit_ticket=args.emit_ticket)
    _print_fleet_payload(payload, args.json)
    return 0 if plan["blocked"] == 0 and all(
        item.get("status") == "updated" for item in payload["repositories"]
    ) else 2


def cmd_fleet_check(args: argparse.Namespace) -> int:
    payload = check_fleet(Path(args.root), args.recursive)
    _print_fleet_payload(payload, args.json)

    emit_planfile = getattr(args, "emit_planfile", None)
    feed_planfile_arg = getattr(args, "feed_planfile", None)
    koru_handoff = getattr(args, "koru_handoff", False)
    taskand_handoff = getattr(args, "taskand_handoff", False)
    taskand_exec = getattr(args, "taskand_exec", False)
    monag_triage = getattr(args, "monag_triage", False)
    auto_remediate = getattr(args, "auto_remediate", False) or getattr(args, "koru_exec", False)

    if taskand_exec:
        taskand_handoff = True
        if feed_planfile_arg is None:
            feed_planfile_arg = ""

    if auto_remediate:
        koru_handoff = True
        if feed_planfile_arg is None:
            feed_planfile_arg = ""

    if emit_planfile or feed_planfile_arg is not None or koru_handoff or taskand_handoff:
        tickets_doc = emit_standardization_tickets(
            payload,
            koru_ready=koru_handoff,
            monag_triage=monag_triage,
            taskand_ready=taskand_handoff,
        )
        if emit_planfile:
            target_path = Path(emit_planfile)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(json.dumps(tickets_doc, indent=2) + "\n", encoding="utf-8")
            if not args.json:
                print(f"Emitted {tickets_doc.get('count', 0)} standardization tickets to {target_path}")

        if feed_planfile_arg is not None:
            project_dir = Path(feed_planfile_arg) if feed_planfile_arg else None
            feed_result = feed_to_planfile(tickets_doc, project_dir)
            if not args.json:
                if feed_result.get("ok"):
                    print(f"Fed {feed_result.get('count', 0)} tickets to Planfile")
                else:
                    print(f"Failed to feed Planfile: {feed_result.get('error')}", file=sys.stderr)

            if auto_remediate and feed_result.get("ok"):
                for proj_path_str in feed_result.get("target_projects", []):
                    proj_path = Path(proj_path_str)
                    if not args.json:
                        print(f"Triggering autonomous Koru remediation for {proj_path.name}...")
                    exec_result = trigger_koru_execution(proj_path)
                    if not args.json:
                        if exec_result.get("ok"):
                            print(f"✓ Koru remediation completed for {proj_path.name}")
                        else:
                            print(
                                f"✗ Koru remediation failed for {proj_path.name}: {exec_result.get('stderr') or exec_result.get('error')}",
                                file=sys.stderr,
                            )

            if taskand_exec and feed_result.get("ok"):
                for proj_path_str in feed_result.get("target_projects", []):
                    proj_path = Path(proj_path_str)
                    if not args.json:
                        print(f"Triggering autonomous Taskand remediation for {proj_path.name}...")
                    exec_result = trigger_taskand_execution(proj_path)
                    if not args.json:
                        if exec_result.get("ok"):
                            print(f"✓ Taskand remediation completed for {proj_path.name}")
                        else:
                            print(
                                f"✗ Taskand remediation failed for {proj_path.name}",
                                file=sys.stderr,
                            )

    return 0 if payload["valid"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wellman",
        description="Wellman — Wellmanifest Unified Standards Runtime & Governance CLI",
    )
    parser.add_argument("--version", "-v", action="store_true", help="Show version information")
    subparsers = parser.add_subparsers(dest="command", help="Sub-commands")

    from wellman.execution import add_parser as add_execution_parser
    from wellman.delivery_cycle import add_parser as add_delivery_parser
    from wellman.dependencies import add_fleet_deps_parser, add_parser as add_deps_parser
    from wellman.semver_bump import add_parser as add_semver_parser
    from wellman.cotutorial import add_parser as add_cotutorial_parser
    from wellman.worktree_cli import add_parser as add_worktree_parser
    add_execution_parser(subparsers)
    add_deps_parser(subparsers)
    add_delivery_parser(subparsers)
    add_semver_parser(subparsers)
    add_cotutorial_parser(subparsers)
    add_worktree_parser(subparsers)

    # check
    p_check = subparsers.add_parser("check", help="Check standards compliance")
    p_check.add_argument("--root", "-r", default=".", help="Target repository root path")
    p_check.add_argument("--standard", "-s", help="Check compliance for a specific standard id")
    p_check.add_argument("--json", action="store_true", help="Output findings as JSON")
    p_check.add_argument("--actor", choices=["ci"], help="Delegate to the separately installed governance runtime")
    p_check.add_argument("--base", help="Exact governance comparison base (requires --head and --actor ci)")
    p_check.add_argument("--head", help="Exact governance comparison head (requires --base and --actor ci)")
    p_check.add_argument("--deliverable", help="Explicit project-relative document requiring Docs completion")
    _docs_options(p_check)
    p_check.set_defaults(func=cmd_check)

    p_docs = subparsers.add_parser("docs", help="Prepare or complete a document using the pinned Docs runtime")
    p_docs.add_argument("docs_mode", choices=["prepare", "complete"])
    p_docs.add_argument("--root", default=".")
    p_docs.add_argument("--deliverable", required=True)
    p_docs.add_argument("--receipt", help="New project-relative .subactor/receipts/ preparation result")
    p_docs.add_argument("--kind")
    p_docs.add_argument("--id", dest="document_id")
    p_docs.add_argument("--scope", choices=["repository", "organization"])
    _docs_options(p_docs)
    p_docs.set_defaults(func=cmd_docs)

    # standards / list
    p_std = subparsers.add_parser("standards", help="List all supported Wellmanifest standards")
    p_std.add_argument("--json", action="store_true", help="Output list as JSON")
    p_std.set_defaults(func=cmd_standards)

    p_list = subparsers.add_parser("list", help="Alias for 'standards'")
    p_list.add_argument("--json", action="store_true", help="Output list as JSON")
    p_list.set_defaults(func=cmd_standards)

    # info
    p_info = subparsers.add_parser("info", help="Show detailed info about a specific standard")
    p_info.add_argument("standard_id", help="Standard ID (e.g. wellmanifest/git-lifecycle)")
    p_info.add_argument("--json", action="store_true", help="Output info as JSON")
    p_info.set_defaults(func=cmd_info)

    # profiles
    p_prof = subparsers.add_parser("profiles", help="List Wellmanifest governance profiles")
    p_prof.add_argument("--json", action="store_true", help="Output profiles as JSON")
    p_prof.set_defaults(func=cmd_profiles)

    # validate
    p_val = subparsers.add_parser("validate", help="Validate a JSON file against standard schemas")
    p_val.add_argument("file", help="Path to JSON file to validate")
    p_val.add_argument("--schema", "-s", help="Schema name (e.g. manifest, worktrees, intent)")
    p_val.set_defaults(func=cmd_validate)

    # adopt
    p_adopt = subparsers.add_parser("adopt", help="Adopt standard or profile into repository")
    p_adopt.add_argument("standard_id", nargs='?', default='auto', help="Standard ID, profile, or auto (default)")
    p_adopt.add_argument("--root", "-r", default=".", help="Target repository root path")
    p_adopt.add_argument('--bootstrap', action='store_true', help='Explicitly allow adoption into a non-Git directory; Git targets still resolve to their checkout root')
    p_adopt.add_argument("--repository", help="Canonical GitHub owner/name when origin is unavailable")
    p_adopt.add_argument("--force", action="store_true", help="Replace an existing adoption manifest")
    p_adopt.add_argument('--profile', action='append', default=[], help='Additional capability profile for auto registration')
    p_adopt.add_argument('--standard', '-s', action='append', default=[], help='Additional standard ID for auto registration')
    p_adopt.add_argument('--dry-run', action='store_true', help='Preview auto registration without writes')
    p_adopt.add_argument('--json', action='store_true', help='Return auto registration as JSON')
    p_adopt.add_argument('--reconcile-lock-from', help='Explicitly reconcile an additive legacy registration against this immutable Git commit')
    p_adopt.add_argument('--expected-lock-sha256', help='Observed current lock digest required for legacy reconciliation')
    p_adopt.set_defaults(func=cmd_adopt)

    p_recommend = subparsers.add_parser('recommend', help='Recommend standards from code2llm structure and optional SubLLM advice')
    p_recommend.add_argument('--root', '-r', default='.')
    ast_input = p_recommend.add_mutually_exclusive_group()
    ast_input.add_argument('--ast', help='Existing code2llm analysis.json (freshness unverified)')
    ast_input.add_argument('--analyze', action='store_true', help='Run installed code2llm with temporary output')
    p_recommend.add_argument('--evidence', action='append', default=[], help='Supporting report TOOL=JSON_PATH')
    p_recommend.add_argument('--hint', action='append', default=[], help='Explicit bounded input for advisory analysis')
    p_recommend.add_argument('--llm', action='store_true', help='Request optional policy-resolved SubLLM advice')
    p_recommend.add_argument('--timeout', type=float, default=30, help='Analysis/provider timeout in seconds (max 120)')
    p_recommend.add_argument('--register', action='store_true', help='Add deterministic requirements; preserve pins and exclude LLM advice')
    p_recommend.add_argument('--json', action='store_true')
    p_recommend.add_argument('--fleet', action='store_true', help='Read-only selection for repositories below --root')
    p_recommend.add_argument('--max-projects', type=int, default=20, help='Reject fleets larger than this explicit limit (max 100)')
    p_recommend.add_argument('--plan', action='store_true', help='Include existing reviewed fleet adoption plans; do not apply')
    p_recommend.add_argument('--selection-plan', action='store_true', help='Compose an evidence-bound nonexecutable standards plan')
    p_recommend.add_argument('--catalog', help='Pinned applicability catalog JSON for --selection-plan')
    p_recommend.add_argument('--observation', help='Saved observation JSON with artifacts beside it; checked against live source')
    p_recommend.add_argument('--scope-policy', help='Classification and exclusion policy JSON')
    p_recommend.add_argument('--export-planfile', help='Explicit local review backlog project outside observed source')
    p_recommend.set_defaults(func=cmd_recommend)

    p_advise = subparsers.add_parser('advise', help='Standard-grounded next steps; optional oqllm/SubLLM advice for undecided items')
    p_advise.add_argument('--root', '-r', default='.')
    p_advise.add_argument('--llm', choices=('auto', 'off'), default='auto',
                          help='Ask oqllm (loopback) or SubLLM only for items no adopted rule decides')
    p_advise.add_argument('--timeout', type=float, default=30, help='LLM timeout in seconds (max 120)')
    p_advise.add_argument('--json', action='store_true')
    p_advise.set_defaults(func=cmd_advise)

    p_ssot = subparsers.add_parser('ssot', help='Analyze declared domain ownership; optionally export a local review backlog')
    p_ssot.add_argument('--observation', required=True, help='Source-bound wellman.observation/v1 JSON snapshot')
    p_ssot.add_argument('--declarations', required=True, help='Digest-bound wellman.ssot-declarations/v1 JSON')
    p_ssot.add_argument('--export-planfile', help='Explicit local review backlog project outside source and artifact trees')
    p_ssot.add_argument('--export-context', help='Bounded JSON with repository_roots, adoptions, artifact_root and optional inventory_options; required with --export-planfile')
    p_ssot.add_argument('--json', action='store_true', help='Output analysis or explicit backlog export receipt as JSON')
    p_ssot.set_defaults(func=cmd_ssot)

    # fleet
    p_fleet = subparsers.add_parser("fleet", help="Discover, plan and check a repository fleet")
    fleet_commands = p_fleet.add_subparsers(dest="fleet_command", required=True)

    p_fleet_discover = fleet_commands.add_parser("discover", help="List repositories below a directory")
    p_fleet_discover.add_argument("--root", "-r", default=".")
    p_fleet_discover.add_argument("--recursive", dest="recursive", action="store_true", default=None, help="Force recursive repository search")
    p_fleet_discover.add_argument("--no-recursive", dest="recursive", action="store_false", help="Disable recursive search")
    p_fleet_discover.add_argument("--json", action="store_true")
    p_fleet_discover.set_defaults(func=cmd_fleet_discover)

    p_fleet_sync = fleet_commands.add_parser("sync-agents", help="Project and sync agent instructions across repositories")
    p_fleet_sync.add_argument("--root", "-r", default=".")
    p_fleet_sync.add_argument("--recursive", dest="recursive", action="store_true", default=None, help="Force recursive repository search")
    p_fleet_sync.add_argument("--no-recursive", dest="recursive", action="store_false", help="Disable recursive search")
    p_fleet_sync.add_argument("--overwrite", action="store_true", help="Overwrite existing agent instruction files when content differs")
    p_fleet_sync.add_argument("--json", action="store_true")
    p_fleet_sync.set_defaults(func=cmd_fleet_sync_agents)

    for command, handler, help_text in (
        ("plan", cmd_fleet_plan, "Create a read-only fleet adoption plan"),
        ("adopt", cmd_fleet_adopt, "Apply a fleet adoption plan"),
    ):
        fleet_parser = fleet_commands.add_parser(command, help=help_text)
        fleet_parser.add_argument("target", help="Standard ID or profile name, e.g. baseline")
        fleet_parser.add_argument("--root", "-r", default=".")
        fleet_parser.add_argument("--recursive", dest="recursive", action="store_true", default=None, help="Force recursive repository search")
        fleet_parser.add_argument("--no-recursive", dest="recursive", action="store_false", help="Disable recursive search")
        fleet_parser.add_argument("--allow-dirty", action="store_true", help="Allow writes to dirty repositories")
        fleet_parser.add_argument("--update-manifests", action="store_true", help="Update only wellman-owned manifest version fields")
        fleet_parser.add_argument("--json", action="store_true")
        if command == "adopt":
            fleet_parser.add_argument("--apply", action="store_true", help="Actually write the planned changes")
            fleet_parser.add_argument(
                "--emit-ticket", action="store_true",
                help="Emit a remediation ticket in governed checkouts instead of refusing to write on main",
            )
        fleet_parser.set_defaults(func=handler)

    p_fleet_check = fleet_commands.add_parser("check", help="Run wellman checks across repositories")
    p_fleet_check.add_argument("--root", "-r", default=".")
    p_fleet_check.add_argument("--recursive", dest="recursive", action="store_true", default=None, help="Force recursive repository search")
    p_fleet_check.add_argument("--no-recursive", dest="recursive", action="store_false", help="Disable recursive search")
    p_fleet_check.add_argument("--json", action="store_true")
    p_fleet_check.add_argument("--emit-planfile", help="Export compliance findings as Planfile tickets JSON")
    p_fleet_check.add_argument("--koru-handoff", action="store_true", help="Add koru refactor executor and remediation intent metadata")
    p_fleet_check.add_argument("--taskand-handoff", action="store_true", help="Add taskand typed operations executor and metadata")
    p_fleet_check.add_argument("--feed-planfile", nargs="?", const="", help="Feed tickets directly to Planfile backlog")
    p_fleet_check.add_argument("--monag-triage", action="store_true", help="Cross-check scope conflicts via monag if installed")
    p_fleet_check.add_argument("--auto-remediate", action="store_true", help="Trigger autonomous Koru execution for imported remediation tickets")
    p_fleet_check.add_argument("--koru-exec", action="store_true", help="Alias for --auto-remediate")
    p_fleet_check.add_argument("--taskand-exec", action="store_true", help="Trigger autonomous Taskand execution for imported remediation tickets")
    p_fleet_check.set_defaults(func=cmd_fleet_check)
    add_fleet_deps_parser(fleet_commands)

    # gate
    p_gate = subparsers.add_parser("gate", help="Run deterministic governance gate")
    p_gate.add_argument("--root", "-r", default=".", help="Target repository root path")
    p_gate.add_argument("--preflight", action="store_true", help="Fast local preflight check")
    p_gate.add_argument("--workstream", help="Active workstream ID")
    p_gate.add_argument("--ticket", help="Active ticket ID")
    p_gate.set_defaults(func=cmd_gate)

    # Offline candidate multipack declarations; never invoke the described processes.
    p_multipack = subparsers.add_parser('multipack', help='Inspect candidate operational multipack declarations')
    multipack_commands = p_multipack.add_subparsers(dest='multipack_command', required=True)
    p_multipack_validate = multipack_commands.add_parser('validate', help='Validate a descriptor and emit JSON; grants no authority')
    p_multipack_validate.add_argument('manifest', type=Path, help='Path to the candidate JSON descriptor')
    p_multipack_validate.set_defaults(func=cmd_multipack_validate)

    # uri
    p_uri = subparsers.add_parser("uri", help="Invoke a URI process with JSON or JSONL payload")
    p_uri.add_argument("address", help="Full URI address (e.g. proc://ast-scan/complexity/horizontal)")
    p_uri.add_argument("payload", nargs="?", default=None, help="JSON object or JSONL stream string (reads stdin if omitted)")
    p_uri.add_argument("--stream", action="store_true", help="Force multi-line JSONL stream output")
    p_uri.add_argument("--timeout", type=float, default=30.0, help="Subprocess timeout in seconds")
    p_uri.add_argument("--raw", action="store_true", help="Emit only the inner data field")
    p_uri.set_defaults(func=cmd_uri)

    # intake
    p_intake = subparsers.add_parser(
        "intake",
        help="Validate autonomous coding tickets against the pinned wellmanifest/autonomy admission contract",
    )
    p_intake.add_argument("paths", nargs="+", type=Path, help="Ticket JSON files to validate")
    p_intake.add_argument("--root", type=Path, default=None, help="Repository root for resolving pinned autonomy checkout")
    p_intake.add_argument(
        "--at",
        default=None,
        help="Evaluate consent expiry at an RFC 3339 date-time with offset (default: now)",
    )
    p_intake.add_argument("--json", action="store_true", help="Output structured JSON decisions")
    p_intake.set_defaults(func=cmd_intake)

    return parser


def cmd_multipack_validate(args: argparse.Namespace) -> int:
    from wellman.multipack import main as multipack_main

    return multipack_main([str(args.manifest)])


def cmd_uri(args: argparse.Namespace) -> int:
    from wellman.uri import main as uri_main

    argv = [args.address]
    if args.payload is not None:
        argv.append(args.payload)
    if args.stream:
        argv.append("--stream")
    if args.timeout != 30.0:
        argv.extend(["--timeout", str(args.timeout)])
    if args.raw:
        argv.append("--raw")
    return uri_main(argv)


def cmd_intake(args: argparse.Namespace) -> int:
    from wellman.autonomy_pack_checker import validate_autonomous_ticket_intake

    code, payload = validate_autonomous_ticket_intake(
        args.paths,
        root=args.root,
        at=args.at,
    )
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return code
    if payload.get("status") == "NOT_RUN":
        print(f"NOT_RUN: {payload.get('error', 'pinned autonomy checker unavailable')}")
        return code
    for decision in payload.get("decisions", []):
        admitted = decision.get("admitted") is True
        label = "PASS" if admitted else "REJECT"
        verdict = decision.get("decision", "unknown")
        reasons = ", ".join(str(r) for r in decision.get("reasons", []))
        suffix = f" [{reasons}]" if reasons else ""
        ticket_id = decision.get("ticketId") or "(missing-id)"
        print(f"{label} {ticket_id}: {verdict}{suffix}")
    return code


def cmd_recommend(args) -> int:
    from wellman.adoption import recommend, register, safe_path, expand_profiles
    try:
        if args.selection_plan:
            return _cmd_evidence_selection(args)
        if any((args.catalog,args.observation,args.scope_policy,args.export_planfile)):
            raise ValueError('Evidence planning options require --selection-plan')
        if args.fleet and (args.register or args.ast or args.evidence):
            raise ValueError('Fleet selection is read-only and uses per-project --analyze, not shared AST/evidence')
        if not 1 <= args.max_projects <= 100:
            raise ValueError('max-projects must be between 1 and 100')
        if args.fleet:
            projects = discover_repositories(safe_path(args.root))
            if len(projects) > args.max_projects:
                raise ValueError('Fleet exceeds max-projects; narrow the root or increase the explicit limit')
            reports, errors = [], []
            for project in projects:
                try:
                    report = recommend(project, analyze=args.analyze, hints=args.hint,
                                       llm=args.llm, timeout=args.timeout)
                    if args.plan:
                        _selection_plans(report, expand_profiles)
                    reports.append(report)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    errors.append({'root': str(project), 'error': str(error)})
            result = {'schema': 'wellman.fleet-standard-selection/v1', 'reports': reports,
                      'errors': errors, 'grantsAuthority': False, 'applied': False}
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 1 if errors else 0
        evidence = []
        for item in args.evidence:
            tool, separator, path = item.partition('=')
            if not separator or not path:
                raise ValueError('Evidence syntax is TOOL=JSON_PATH')
            evidence.append((tool, path))
        report = recommend(args.root, ast_report=args.ast, analyze=args.analyze,
                           evidence=evidence, hints=args.hint, llm=args.llm,
                           timeout=args.timeout)
        if args.plan:
            _selection_plans(report, expand_profiles)
        if args.register:
            # Only deterministic catalog recommendations enter registration.
            # LLM advice/new standards remain proposals for independent review.
            report['registration'] = register(
                report['root'], report['profiles'],
                standards=[item['id'] for item in report['recommendations'] if get_standard(item['id'])],
            )
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"Standard recommendations for {report['root']} (conformance unverified)")
            for item in report['recommendations']:
                print(f"  {item['id']} {item['minimumLevel']}: {'; '.join(item['reasons'])}")
            print(f"SubLLM: {report['advice']['status']}; proposals never auto-register")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Selection failed: {error}", file=sys.stderr)
        return 1


def _selection_plans(report, expand_profiles):
    """Translate deterministic selection to the existing gated fleet planner."""
    covered = expand_profiles(report['profiles'])
    targets = report['profiles'] + [item['id'] for item in report['recommendations']
                                  if item['id'] not in covered and get_standard(item['id'])]
    report['adoptionPlans'] = [build_plan(Path(report['root']), target) for target in targets]


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version or args.command == "version":
        return cmd_version(args)

    if hasattr(args, "func"):
        return args.func(args)

    parser.print_help()
    return 0


def _selection_json(path):
    """Bounded data-only input; duplicate keys and symlink traversal fail closed."""
    from wellman.evidence import _json
    from wellman.selection_contracts import MAX_DOCUMENT_BYTES

    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Selection input must not traverse a symlink")
    if not path.is_file() or path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise ValueError("Selection input is missing or oversized")
    raw = path.read_bytes()
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ValueError("Selection input is oversized")
    return _json(raw)


def _ssot_export_context(path):
    """Closed data-only adapter context; relative paths bind to its file location."""
    context = _selection_json(path)
    required = {'repository_roots', 'adoptions', 'artifact_root'}
    if (not isinstance(context, dict) or not required <= set(context)
            or set(context) - required - {'inventory_options'}):
        raise ValueError('Invalid SSOT export context fields')
    roots = context['repository_roots']
    if (not isinstance(roots, dict) or not roots or len(roots) > 256
            or not all(isinstance(k, str) and k and len(k) <= 256 for k in roots)
            or not isinstance(context['adoptions'], dict)
            or set(context['adoptions']) != set(roots)):
        raise ValueError('Invalid SSOT export repository/adoption context')
    if 'inventory_options' in context and not isinstance(context['inventory_options'], dict):
        raise ValueError('Invalid SSOT inventory options')
    parent = Path(path).absolute().parent

    def bound(value):
        if not isinstance(value, str) or not value.strip() or len(value) > 4096:
            raise ValueError('Invalid SSOT export path')
        return str((parent / value).absolute())

    return {**context, 'repository_roots': {k: bound(v) for k, v in roots.items()},
            'artifact_root': bound(context['artifact_root'])}


def cmd_ssot(args):
    """Analyze declarations, or explicitly export through the native review adapter."""
    from wellman.ssot import analyze_ssot

    try:
        target = getattr(args, 'export_planfile', None)
        context_path = getattr(args, 'export_context', None)
        if (target is None) != (context_path is None):
            raise ValueError('--export-planfile and --export-context must be used together')
        if target is not None and not target.strip():
            raise ValueError('Explicit Planfile project must not be empty')
        observation = _selection_json(args.observation)
        declarations = _selection_json(args.declarations)
        if target:
            from wellman.ssot_backlog import export_ssot_backlog

            receipt = export_ssot_backlog(observation, declarations, target,
                                          context=_ssot_export_context(context_path))
            if not receipt['ok']:
                raise ValueError('SSOT backlog export failed: ' + receipt['error'])
            if args.json:
                print(json.dumps(receipt, indent=2, ensure_ascii=False))
            else:
                print('SSOT local review backlog: current source and saved artifact hashes verified.')
                print(f"{receipt['count']} review tasks; {receipt['created']} created; "
                      f"{receipt['deferred']} findings deferred. No execution authority granted.")
                for ticket in receipt['tickets']:
                    print(f"  {ticket['id']}: {ticket['state']}")
            return 0
        report = analyze_ssot(observation, declarations)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print('SSOT snapshot analysis: declared contracts only; advisory, no changes.')
            print('Current repository freshness and undeclared contracts are not checked.')
            for finding in report['findings']:
                print(f"  {finding['action']}: {finding['code']} "
                      f"{finding['domain']}/{finding['kind']}/{finding['key']}")
            print(f"{len(report['findings'])} findings; "
                  f"{len(report['refactoring_proposals'])} nonexecutable review proposals.")
        return 0
    except (OSError, ValueError) as error:
        print(f'SSOT analysis failed: {error}', file=sys.stderr)
        return 1


def _cmd_evidence_selection(args):
    """Opt-in bridge to the deterministic evidence planner and existing exporter."""
    from wellman.adoption_inspection import inspect_adoption
    from wellman.components import DEFAULT_EXCLUSIONS, inventory_repository
    from wellman.selection_contracts import payload_digest, validate_document
    from wellman.selection_plan import (
        assert_repository_current,
        capture_repository,
        compose_selection_plan,
        render_selection_plan,
    )

    if any(
        (
            args.register,
            args.analyze,
            args.fleet,
            args.plan,
            args.llm,
            args.ast,
            args.evidence,
            args.hint,
        )
    ):
        raise ValueError(
            "Selection-plan mode requires snapshot evidence and cannot combine legacy analysis, registration or fleet options"
        )
    if not args.catalog:
        raise ValueError(
            "Selection-plan mode requires --catalog with explicit immutable targets"
        )
    catalog = _selection_json(args.catalog)
    if catalog.get("schema") != "wellman.applicability-catalog/v1":
        raise ValueError("Expected an applicability catalog")
    validate_document(catalog)
    policy = _selection_json(args.scope_policy) if args.scope_policy else {}
    if set(policy) - {"classification", "exclusions"}:
        raise ValueError("Scope policy accepts only classification and exclusions")
    options = {
        "classification": policy.get("classification"),
        "exclusions": policy.get("exclusions", []),
    }
    if not isinstance(options["exclusions"], list) or any(
        not isinstance(p, str) for p in options["exclusions"]
    ):
        raise ValueError("Exclusions must be a list of patterns")
    root = Path(args.root).absolute()
    artifact_root = None
    if args.observation:
        observation = _selection_json(args.observation)
        if observation.get("schema") != "wellman.observation/v1":
            raise ValueError("Expected a source-bound observation")
        validate_document(observation)
        if not args.scope_policy:
            effective = observation['scope']['exclusions']
            if effective[:len(DEFAULT_EXCLUSIONS)] != list(DEFAULT_EXCLUSIONS):
                raise ValueError('Saved observation requires its explicit --scope-policy')
            options['exclusions'] = effective[len(DEFAULT_EXCLUSIONS):]
            inferred = {'classification':{},'exclusions':options['exclusions']}
            if payload_digest(inferred)!=observation['scope']['policy_digest']:
                raise ValueError('Saved classification requires its explicit --scope-policy')
        inventory = inventory_repository(root, **options)
        adoptions = {
            inventory["repository_id"]: inspect_adoption(root, inventory=inventory)
        }
        artifact_root = Path(args.observation).absolute().parent
    else:
        bundle = capture_repository(root, **options)
        observation, adoptions = bundle["observation"], bundle["adoptions"]
    roots = {r["id"]: root for r in observation["repositories"]}
    # This CLI observes one repository; shared workspace decisions remain deferred.
    if len(roots) != 1:
        raise ValueError("Select one repository observation per invocation")
    assert_repository_current(
        observation,
        adoptions,
        roots,
        inventory_options=options,
        artifact_root=artifact_root,
    )
    plan = compose_selection_plan(observation, catalog, adoptions)
    # Re-read external metadata too; source digests alone cannot bind these files.
    if payload_digest(_selection_json(args.catalog)) != payload_digest(catalog):
        raise ValueError("PLAN_STALE: catalog changed during selection")
    if args.scope_policy and _selection_json(args.scope_policy) != policy:
        raise ValueError("PLAN_STALE: scope policy changed during selection")
    result = plan
    if args.export_planfile:
        exported = feed_to_planfile(
            plan,
            Path(args.export_planfile),
            per_repo=False,
            selection_context={
                "observation": observation,
                "catalog": catalog,
                "adoptions": adoptions,
                "repository_roots": roots,
                "inventory_options": options,
                "artifact_root": artifact_root,
            },
        )
        result = {
            "schema": "wellman.selection-export/v1",
            "plan": plan,
            "export": exported,
        }
        if not exported["ok"]:
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 1
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(render_selection_plan(plan), end="")
        if args.export_planfile:
            print(
                "Local review backlog: "
                + str(result["export"]["count"])
                + " tasks; no remote effect."
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
