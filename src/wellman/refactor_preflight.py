"""Deterministic, dependency-free preflight for splitting and extracting Python modules.

Observation only: nothing here grants a writer lease, merge authority or admission.
The checks mirror failures that otherwise surface only after a push (import cycles,
oversized modules and tests, missing paired tests, fat compatibility facades) and
report what a domain extraction would have to keep as thin shims.
"""
from __future__ import annotations

import ast
import fnmatch
import hashlib
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

SCHEMA = "wellman.refactor-preflight/v1"
FACADE_MARKER = "# wellmanifest: facade"
SKIP_DIRS = {"__pycache__", ".venv", ".worktrees", ".git", "build", "dist", ".subactor", "node_modules"}
LAYER_ORDER = ("foundation", "domain", "application", "interface", "deployment")
LINK_MODES = {"link", "generate", "observe", "invoke"}


def _finding(code: str, severity: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "severity": severity, "path": path, "message": message}


def _python_files(directory: Path) -> Iterable[Path]:
    for path in sorted(directory.rglob("*.py")):
        if not SKIP_DIRS.intersection(path.relative_to(directory).parts) and path.is_file() and not path.is_symlink():
            yield path


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8", errors="replace").splitlines())


def sccs(graph: Dict[str, Set[str]]) -> List[List[str]]:
    """Iterative Tarjan: strongly connected components with a cycle (size > 1 or self loop)."""
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    result: List[List[str]] = []
    counter = 0
    for root in sorted(graph):
        if root in index:
            continue
        work = [(root, iter(sorted(graph.get(root, ()))))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in graph:
                    continue
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(graph.get(child, ())))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1 or node in graph.get(node, ()):
                    result.append(sorted(component))
    return sorted(result)


def _is_type_checking(test: ast.AST) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")


def _imports(tree: ast.AST) -> List[Tuple[ast.AST, str]]:
    """Import nodes tagged module (import time), lazy (function body) or typing (TYPE_CHECKING)."""
    found: List[Tuple[ast.AST, str]] = []

    def visit(nodes: Sequence[ast.AST], kind: str) -> None:
        for node in nodes:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found.append((node, kind))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(node.body, "lazy" if kind == "module" else kind)
            elif isinstance(node, ast.If) and _is_type_checking(node.test):
                visit(node.body, "typing")
                visit(node.orelse, kind)
            else:
                for field in ("body", "orelse", "finalbody", "handlers"):
                    child = getattr(node, field, None)
                    if isinstance(child, list):
                        visit(child, kind)

    visit(getattr(tree, "body", []), "module")
    return found


def _module_name(base: Path, path: Path) -> str:
    parts = list(path.relative_to(base).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def import_graph(base: Path, package_dir: Path) -> Tuple[Dict[str, Path], Dict[str, Dict[str, Set[str]]]]:
    """Return modules and edges per kind: {'module': {src: {dst}}, 'lazy': ..., 'typing': ...}."""
    modules = {_module_name(base, p): p for p in _python_files(package_dir)}
    edges: Dict[str, Dict[str, Set[str]]] = {k: {m: set() for m in modules} for k in ("module", "lazy", "typing")}

    def resolve(name: str) -> Optional[str]:
        parts = name.split(".")
        while parts:
            candidate = ".".join(parts)
            if candidate in modules:
                return candidate
            parts.pop()
        return None

    for name, path in modules.items():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        for node, kind in _imports(tree):
            targets: List[str] = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            else:
                module = node.module or ""
                if node.level:
                    anchor = package.split(".") if package else []
                    anchor = anchor[:len(anchor) - (node.level - 1)] if node.level > 1 else anchor
                    module = ".".join(filter(None, [".".join(anchor), module]))
                targets = [f"{module}.{alias.name}" for alias in node.names if f"{module}.{alias.name}" in modules]
                targets = targets or [module]
            for target in targets:
                hit = resolve(target)
                if hit and hit != name:
                    edges[kind][name].add(hit)
    return modules, edges


def _changed(root: Path, base: str) -> Dict[str, str]:
    output = subprocess.run(["git", "-C", str(root), "diff", "--name-status", f"{base}...HEAD"],
                            capture_output=True, text=True, timeout=30, check=True).stdout
    changed = {}
    for line in output.splitlines():
        status, _, name = line.partition("\t")
        if name:
            changed[name.split("\t")[-1]] = status[:1]
    return changed


def _facade_findings(root: Path, files: Iterable[Path], limit: int) -> List[Dict[str, str]]:
    findings = []
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        if FACADE_MARKER not in "\n".join(text.splitlines()[:30]):
            continue
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(text)
        defines = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        exported = any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "__all__" for t in n.targets) for n in tree.body)
        reasons = []
        if len(text.splitlines()) > limit:
            reasons.append(f"has {len(text.splitlines())} lines (> {limit})")
        if defines:
            reasons.append("defines implementation: " + ", ".join(defines[:5]))
        if not exported:
            reasons.append("declares no __all__")
        if reasons:
            findings.append(_finding("REFACTOR-FACADE-001", "ERROR", rel, "Compatibility facade " + "; ".join(reasons)))
    return findings


def _extraction(root: Path, modules: Dict[str, Path], edges: Dict[str, Dict[str, Set[str]]],
                globs: Sequence[str]) -> Dict[str, Any]:
    rel = {name: path.relative_to(root).as_posix() for name, path in modules.items()}
    selected = sorted(n for n, r in rel.items() if any(fnmatch.fnmatch(r, g) for g in globs))
    chosen = set(selected)
    every = {n: set().union(*(edges[k][n] for k in edges)) for n in modules}
    inbound = {n: sorted(every[n] & chosen) for n in modules if n not in chosen and every[n] & chosen}
    outbound = {n: sorted(every[n] - chosen) for n in selected if every[n] - chosen}
    internal = {n: every[n] & chosen for n in selected}
    order: List[str] = []
    pending = dict(internal)
    while pending:
        ready = sorted(n for n, deps in pending.items() if not deps - set(order))
        if not ready:
            break
        order.extend(ready)
        pending = {n: d for n, d in pending.items() if n not in ready}
    return {"selected_modules": selected, "inbound_host_importers": inbound,
            "outbound_host_couplings": outbound, "extraction_order": order,
            "cyclic_modules": sorted(pending), "facade_candidates": sorted(inbound)}


def run_refactor_preflight(root: Path, *, package: Optional[str] = None, base: Optional[str] = None,
                           extract_globs: Sequence[str] = (), max_lines: int = 500, warn_lines: int = 450,
                           max_facade_lines: int = 150, require_paired_tests: bool = False) -> Dict[str, Any]:
    root = Path(root)
    findings: List[Dict[str, str]] = []
    package_dir = root / (package or root.name)
    if not package_dir.is_dir() and package is None and (root / "src" / root.name).is_dir():
        package_dir = root / "src" / root.name
    if not package_dir.is_dir():
        findings.append(_finding("REFACTOR-PACKAGE-001", "ERROR", str(package or root.name),
                                 "Python package directory not found; pass --package"))
        return {"schema": SCHEMA, "root": str(root), "package": package, "ok": False,
                "findings": findings, "extraction": None, "stats": {}}
    modules, edges = import_graph(package_dir.parent, package_dir)
    for cycle in sccs(edges["module"]):
        findings.append(_finding("REFACTOR-CYCLE-001", "ERROR", modules[cycle[0]].relative_to(root).as_posix(),
                                 "Import-time cycle: " + " -> ".join([*cycle, cycle[0]])))
    sized = list(modules.values())
    tests = root / "tests"
    if tests.is_dir():
        sized += [p for p in _python_files(tests)]
    for path in sized:
        lines = _line_count(path)
        rel = path.relative_to(root).as_posix()
        if lines > max_lines:
            findings.append(_finding("REFACTOR-SIZE-001", "ERROR", rel, f"{lines} lines exceed the {max_lines}-line limit"))
        elif lines >= warn_lines:
            findings.append(_finding("REFACTOR-SIZE-WARN", "WARNING", rel,
                                     f"{lines} lines; split before the {max_lines}-line limit blocks the next change"))
    findings += _facade_findings(root, sized, max_facade_lines)
    if require_paired_tests:
        if not base:
            findings.append(_finding("REFACTOR-PAIRED-TEST-001", "ERROR", "", "--require-paired-tests needs --base"))
        else:
            changed = _changed(root, base)
            stems = {Path(n).name[5:-3] for n in changed if Path(n).name.startswith("test_") and n.endswith(".py")}
            prefix = package_dir.relative_to(root).as_posix() + "/"
            for name, status in sorted(changed.items()):
                stem = Path(name).stem
                if (status == "A" and name.startswith(prefix) and name.endswith(".py")
                        and stem not in {"__init__", "__main__"} and stem not in stems):
                    findings.append(_finding("REFACTOR-PAIRED-TEST-001", "ERROR", name,
                                             f"New module needs tests/**/test_{stem}.py in the same change"))
    extraction = _extraction(root, modules, edges, extract_globs) if extract_globs else None
    stats = {"modules": len(modules), "files_sized": len(sized),
             "errors": sum(f["severity"] == "ERROR" for f in findings),
             "warnings": sum(f["severity"] == "WARNING" for f in findings)}
    return {"schema": SCHEMA, "root": str(root), "package": package_dir.relative_to(root).as_posix(),
            "ok": stats["errors"] == 0, "findings": findings, "extraction": extraction, "stats": stats}


def render_text(report: Dict[str, Any]) -> str:
    lines = [f"refactor-check {report['package']}: {report['stats'].get('modules', 0)} modules, "
             f"{report['stats'].get('errors', 0)} error(s), {report['stats'].get('warnings', 0)} warning(s)"]
    lines += [f"  {f['severity']:<7} {f['code']} {f['path']}: {f['message']}" for f in report["findings"]]
    plan = report.get("extraction")
    if plan:
        lines.append(f"extraction: {len(plan['selected_modules'])} modules, "
                     f"{len(plan['inbound_host_importers'])} host importers need facades, "
                     f"{len(plan['outbound_host_couplings'])} modules still import the host")
        lines.append("  order: " + ", ".join(plan["extraction_order"]))
    return "\n".join(lines)


def validate_workspace_v1(document: Any, root: Path) -> List[Tuple[str, str, str]]:
    """Return (code, message, path) findings for a subactor.modularity/workspace/v1 document."""
    out: List[Tuple[str, str, str]] = []
    if not isinstance(document, dict) or document.get("schema") != "subactor.modularity/workspace/v1":
        return [("GOV-MODULARITY-INVALID", "Expected schema subactor.modularity/workspace/v1", "")]
    for key in ("id", "version", "owners", "standards", "modules", "links", "policies", "conformance"):
        if key not in document:
            out.append(("GOV-MODULARITY-INVALID", f"Missing required field '{key}'", key))
    modules = [m for m in document.get("modules") or [] if isinstance(m, dict)]
    seen: Dict[str, str] = {}
    exports: Dict[str, str] = {}
    state: Dict[str, str] = {}
    for module in modules:
        name = str(module.get("id"))
        if name in seen:
            out.append(("GOV-MODULARITY-INVALID", f"Duplicate module id '{name}'", name))
        seen[name] = str(module.get("layer"))
        if module.get("layer") not in LAYER_ORDER:
            out.append(("GOV-MODULARITY-LAYER", f"Module '{name}' has unknown layer {module.get('layer')!r}", name))
        for contract in module.get("contracts") or []:
            uri = str(contract.get("uri"))
            if uri in exports and exports[uri] != name:
                out.append(("GOV-MODULARITY-CONTRACT", f"Contract {uri} exported by '{exports[uri]}' and '{name}'", uri))
            exports[uri] = name
            relative, digest = contract.get("path"), str(contract.get("digest") or "")
            candidate = (root / relative) if isinstance(relative, str) and ".." not in Path(relative).parts else None
            if candidate and candidate.is_file() and not candidate.is_symlink() and digest.startswith("sha256:"):
                if hashlib.sha256(candidate.read_bytes()).hexdigest() != digest[7:]:
                    out.append(("GOV-MODULARITY-CONTRACT", f"Digest mismatch for {relative}", uri))
        owner = module.get("state") or {}
        if owner.get("role") == "owner":
            domain = str(owner.get("domain"))
            if domain in state and state[domain] != name:
                out.append(("GOV-MODULARITY-STATE", f"State domain '{domain}' has writers '{state[domain]}' and '{name}'", domain))
            state[domain] = name
    graph: Dict[str, Set[str]] = {n: set() for n in seen}
    for link in document.get("links") or []:
        if not isinstance(link, dict):
            continue
        source, target = str(link.get("from")), str(link.get("to"))
        label = str(link.get("id") or f"{source}->{target}")
        if source not in seen or target not in seen:
            out.append(("GOV-MODULARITY-INVALID", f"Link '{label}' references an unknown module", label))
            continue
        graph[source].add(target)
        if link.get("mode") not in LINK_MODES:
            out.append(("GOV-MODULARITY-INVALID", f"Link '{label}' has unknown mode {link.get('mode')!r}", label))
        if link.get("mode") == "invoke" and not link.get("authorityRef"):
            out.append(("GOV-MODULARITY-CONTRACT", f"Invoke link '{label}' needs authorityRef", label))
        if seen[source] in LAYER_ORDER and seen[target] in LAYER_ORDER and \
                LAYER_ORDER.index(seen[source]) < LAYER_ORDER.index(seen[target]):
            out.append(("GOV-MODULARITY-LAYER", f"Link '{label}' points from {seen[source]} up to {seen[target]}", label))
        if link.get("contract") is not None and exports.get(str(link["contract"])) != target:
            out.append(("GOV-MODULARITY-CONTRACT", f"Link '{label}' contract is not exported by '{target}'", label))
    for cycle in sccs(graph):
        out.append(("GOV-MODULARITY-CYCLE", "Module link cycle: " + " -> ".join([*cycle, cycle[0]]), cycle[0]))
    return out
