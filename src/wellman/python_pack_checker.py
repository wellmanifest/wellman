"""Dependency-free S1 static conformance checker for wellmanifest/python.

Enforces the normative distribution and runtime parity rules without executing
repository code:
- PYTHON-DIST-001: Commit-artifact & version parity (pyproject.toml vs VERSION,
  newest wheel version match, and byte-for-byte source/wheel .py parity).
- PYTHON-DIST-002: CLI entry-point target verification and --version flag contract.
- PYTHON-DIST-003: Wheel archive integrity/bounds and missing source module
  detection (build_file_missing).
- PYTHON-GOAL-001: Governed release/publishing config (goal.yaml) presence and safety.
- PYTHON-GOAL-002: Required goal.yaml contract (governance.delivery.require_goal_a,
  versioning.files tracking, and strategies.python publishing config).
"""

from __future__ import annotations

import ast
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

from wellman.validator import Finding

_MAX_FILE_BYTES = 2 * 1024 * 1024
_MAX_WHEEL_BYTES = 64 * 1024 * 1024
_MAX_WHEEL_MEMBERS = 4096
_MAX_WHEEL_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
_SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox",
    "node_modules", "build", "dist", ".eggs", ".worktrees", ".subactor",
    "tests", "test",
})
_ENTRYPOINT_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*):([A-Za-z_][A-Za-z0-9_.]*)$")
_MAX_CLI_HELPER_MODULES = 16
_SEMVER_PRERELEASE_RE = re.compile(
    r"^(?P<release>\d+(?:\.\d+)*)"
    r"(?:[-._]?(?P<label>dev|alpha|a|beta|b|rc)(?:[-._]?(?P<num>\d+))?)?"
    r"(?:\+(?P<local>[A-Za-z0-9._-]+))?$",
    re.IGNORECASE,
)
_VERSION_TOKEN_RE = re.compile(r"^v?(\d+\.\d+(?:\.\d+)?(?:[-+.]?[A-Za-z0-9.]+)?)$")
_CURRENT_VERSION_HEADING_RE = re.compile(r"^#{1,6}\s+current\s+version\b", re.IGNORECASE)
_VERSION_KV_RE = re.compile(r"^(?:current\s+)?version\s*:\s*`?([^`\s]+)`?$", re.IGNORECASE)


def _parse_version_file(raw_text: str) -> str:
    """Extract the package version from a plain-text or Markdown VERSION file."""
    text = raw_text.strip()
    if not text:
        return ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) == 1:
        return lines[0]

    for idx, line in enumerate(lines):
        if _CURRENT_VERSION_HEADING_RE.match(line):
            for candidate_line in lines[idx + 1:]:
                if candidate_line.startswith("#"):
                    break
                candidate = candidate_line.strip("`").strip()
                if _VERSION_TOKEN_RE.fullmatch(candidate):
                    return candidate

    for line in lines:
        candidate = line.strip("`").strip()
        if _VERSION_TOKEN_RE.fullmatch(candidate):
            return candidate
        kv_match = _VERSION_KV_RE.match(line)
        if kv_match and _VERSION_TOKEN_RE.fullmatch(kv_match.group(1)):
            return kv_match.group(1)

    return lines[0]


def _normalize_version_for_compare(raw: str) -> str:
    """Normalize equivalent SemVer and PEP 440 pre-release strings for parity checks."""
    text = raw.strip()
    match = _SEMVER_PRERELEASE_RE.fullmatch(text)
    if not match:
        return text
    release = match.group("release")
    label = (match.group("label") or "").lower()
    num = match.group("num")
    local = match.group("local")
    suffix = ""
    if label == "dev":
        suffix = f".dev{int(num) if num is not None else 0}"
    elif label in ("alpha", "a"):
        suffix = f"a{int(num) if num is not None else 0}"
    elif label in ("beta", "b"):
        suffix = f"b{int(num) if num is not None else 0}"
    elif label == "rc":
        suffix = f"rc{int(num) if num is not None else 0}"
    if local:
        suffix += f"+{local.lower()}"
    return f"{release}{suffix}"


def _versions_equivalent(left: str, right: str) -> bool:
    """Return True when two version strings match literally or after PEP 440 normalization."""
    return left == right or _normalize_version_for_compare(left) == _normalize_version_for_compare(right)


def _has_symlink_component(root: Path, candidate: Path) -> bool:
    if candidate.is_symlink():
        return True
    try:
        rel = candidate.relative_to(root)
    except ValueError:
        return True
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _read_bounded_bytes(root: Path, path: Path, max_bytes: int = _MAX_FILE_BYTES) -> Tuple[Optional[bytes], Optional[str]]:
    if _has_symlink_component(root, path):
        return None, "refusing symlinked path"
    try:
        st = path.stat()
    except OSError as exc:
        return None, f"cannot stat file: {exc}"
    if st.st_size > max_bytes:
        return None, f"file exceeds {max_bytes} byte limit ({st.st_size} bytes)"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return None, f"cannot read file: {exc}"
    if len(data) > max_bytes:
        return None, f"file exceeds {max_bytes} byte limit"
    return data, None


def _parse_pyproject_fallback(text: str) -> Dict[str, Any]:
    """Minimal fallback parser for Python < 3.11 environments without tomllib."""
    section = ""
    project: Dict[str, Any] = {}
    scripts: Dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" not in line:
            continue
        key, val = [p.strip() for p in line.split("=", 1)]
        key = key.strip("\"'")
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            unquoted = val[1:-1]
            if section == "project" and key in ("name", "version"):
                project[key] = unquoted
            elif section == "project.scripts":
                scripts[key] = unquoted
    if scripts:
        project["scripts"] = scripts
    return {"project": project} if project else {}


def _load_pyproject(root: Path, pyproject_path: Path) -> Tuple[Optional[Dict[str, Any]], List[Finding]]:
    raw, err = _read_bounded_bytes(root, pyproject_path)
    if err is not None or raw is None:
        return None, [Finding(
            code="PYTHON-DIST-001",
            message=f"Cannot read pyproject.toml safely: {err}",
            path="pyproject.toml",
            remediation="Ensure pyproject.toml is a bounded regular UTF-8 TOML file.",
        )]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, [Finding(
            code="PYTHON-DIST-001",
            message=f"pyproject.toml is not valid UTF-8: {exc}",
            path="pyproject.toml",
            remediation="Encode pyproject.toml as valid UTF-8.",
        )]
    if tomllib is not None:
        try:
            doc = tomllib.loads(text)
        except Exception as exc:
            return None, [Finding(
                code="PYTHON-DIST-001",
                message=f"Invalid TOML syntax in pyproject.toml: {exc}",
                path="pyproject.toml",
                remediation="Fix TOML syntax errors in pyproject.toml.",
            )]
        if not isinstance(doc, dict):
            return None, [Finding(
                code="PYTHON-DIST-001",
                message="pyproject.toml root must be a TOML table.",
                path="pyproject.toml",
                remediation="Ensure pyproject.toml parses to a top-level mapping.",
            )]
        return doc, []
    return _parse_pyproject_fallback(text), []


def _strip_yaml_comment(line: str) -> str:
    in_quote: Optional[str] = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_quote == '"' and ch == "\\":
            escaped = True
            continue
        if ch in ("'", '"'):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            continue
        if ch == "#" and in_quote is None and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx]
    return line


def _parse_yaml_scalar(value: str) -> Any:
    text = value.strip()
    if not text or text.lower() in {"null", "none", "~"}:
        return None
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    if text == "[]":
        return []
    if text == "{}":
        return {}
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in inner.split(",")]
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        return text[1:-1]
    return text


def _split_yaml_mapping(content: str) -> Optional[Tuple[str, str]]:
    colon_idx = content.find(":")
    if colon_idx <= 0:
        return None
    if colon_idx + 1 < len(content) and not content[colon_idx + 1].isspace():
        return None
    key = content[:colon_idx].strip().strip("\"'")
    rest = content[colon_idx + 1 :].strip()
    if not key:
        return None
    return key, rest


def _parse_goal_yaml_fallback(text: str) -> Dict[str, Any]:
    """Dependency-free indentation-aware subset parser for goal.yaml."""
    entries: List[Tuple[int, str]] = []
    for raw_line in text.splitlines():
        stripped = _strip_yaml_comment(raw_line).rstrip()
        content = stripped.lstrip(" ")
        if not content or content in {"---", "..."}:
            continue
        indent = len(stripped) - len(content)
        entries.append((indent, content))

    root: Dict[str, Any] = {}
    stack: List[Tuple[int, Any]] = [(-1, root)]

    for idx, (indent, content) in enumerate(entries):
        is_list_item = content == "-" or content.startswith("- ")
        if is_list_item:
            while len(stack) > 1 and (
                indent < stack[-1][0]
                or (indent == stack[-1][0] and not isinstance(stack[-1][1], list))
            ):
                stack.pop()
            if isinstance(stack[-1][1], list):
                item_raw = content[2:].strip() if content.startswith("- ") else ""
                item_pair = _split_yaml_mapping(item_raw)
                if item_pair is not None:
                    item_dict: Dict[str, Any] = {}
                    item_key, item_rest = item_pair
                    item_dict[item_key] = _parse_yaml_scalar(item_rest) if item_rest else {}
                    stack[-1][1].append(item_dict)
                else:
                    stack[-1][1].append(_parse_yaml_scalar(item_raw))
            continue

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()

        pair = _split_yaml_mapping(content)
        if pair is None or not isinstance(stack[-1][1], dict):
            continue
        key, rest = pair
        current: Dict[str, Any] = stack[-1][1]
        if rest:
            current[key] = _parse_yaml_scalar(rest)
            continue

        next_entry = entries[idx + 1] if idx + 1 < len(entries) else None
        if next_entry is not None and next_entry[0] >= indent and (
            next_entry[1] == "-" or next_entry[1].startswith("- ")
        ):
            new_list: List[Any] = []
            current[key] = new_list
            stack.append((next_entry[0], new_list))
        elif next_entry is not None and next_entry[0] > indent:
            new_dict: Dict[str, Any] = {}
            current[key] = new_dict
            stack.append((indent, new_dict))
        else:
            current[key] = None

    return root


def _load_goal_yaml(root: Path, goal_path: Path) -> Tuple[Optional[Dict[str, Any]], List[Finding]]:
    raw, err = _read_bounded_bytes(root, goal_path)
    if err is not None or raw is None:
        return None, [Finding(
            code="PYTHON-GOAL-001",
            message=f"Cannot read goal.yaml safely: {err}",
            path="goal.yaml",
            severity="ERROR",
            remediation="Ensure goal.yaml is a bounded regular UTF-8 YAML file.",
        )]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, [Finding(
            code="PYTHON-GOAL-001",
            message=f"goal.yaml is not valid UTF-8: {exc}",
            path="goal.yaml",
            severity="ERROR",
            remediation="Encode goal.yaml as valid UTF-8.",
        )]
    try:
        import yaml  # type: ignore[import-untyped]
    except ModuleNotFoundError:
        doc = _parse_goal_yaml_fallback(text)
        return doc, []
    try:
        parsed = yaml.safe_load(text)
    except Exception as exc:
        return None, [Finding(
            code="PYTHON-GOAL-001",
            message=f"Invalid YAML syntax in goal.yaml: {exc}",
            path="goal.yaml",
            severity="ERROR",
            remediation="Fix YAML syntax errors in goal.yaml.",
        )]
    if not isinstance(parsed, dict):
        return None, [Finding(
            code="PYTHON-GOAL-001",
            message="goal.yaml root must be a YAML mapping.",
            path="goal.yaml",
            severity="ERROR",
            remediation="Ensure goal.yaml parses to a top-level mapping.",
        )]
    return parsed, []


def _is_private_package(doc: Dict[str, Any]) -> bool:
    project = doc.get("project") if isinstance(doc.get("project"), dict) else {}
    poetry = (
        doc.get("tool", {}).get("poetry", {})
        if isinstance(doc.get("tool"), dict) and isinstance(doc.get("tool", {}).get("poetry"), dict)
        else {}
    )
    for meta in (project, poetry):
        classifiers = meta.get("classifiers")
        if isinstance(classifiers, list) and any(
            isinstance(item, str) and item.strip().lower() == "private :: do not upload"
            for item in classifiers
        ):
            return True
    return False


def _is_distributable_python_package(doc: Dict[str, Any]) -> bool:
    project = doc.get("project") if isinstance(doc.get("project"), dict) else {}
    poetry = (
        doc.get("tool", {}).get("poetry", {})
        if isinstance(doc.get("tool"), dict) and isinstance(doc.get("tool", {}).get("poetry"), dict)
        else {}
    )
    name = project.get("name") or poetry.get("name")
    has_name = isinstance(name, str) and bool(name.strip())
    has_build = isinstance(doc.get("build-system"), dict) or isinstance(poetry.get("name"), str)
    return has_name and has_build


def _check_goal_distribution(
    root: Path,
    doc: Dict[str, Any],
    *,
    require_goal_config: bool,
) -> List[Finding]:
    distributable = _is_distributable_python_package(doc)
    private = _is_private_package(doc)
    severity = "ERROR" if require_goal_config else "WARNING"
    goal_path = root / "goal.yaml"

    if not goal_path.exists() and not goal_path.is_symlink():
        if distributable and not private:
            return [Finding(
                code="PYTHON-GOAL-001",
                message="Distributable Python package is missing goal.yaml for governed 'goal -a' release and publishing lifecycle.",
                path="goal.yaml",
                severity=severity,
                remediation=(
                    "Create goal.yaml (e.g. via 'goal init') declaring versioning.files and "
                    "strategies.python.publish_enabled, or add 'Private :: Do Not Upload' to [project].classifiers."
                ),
            )]
        return []

    goal_doc, load_findings = _load_goal_yaml(root, goal_path)
    if load_findings or goal_doc is None:
        return load_findings

    findings: List[Finding] = []
    governance = goal_doc.get("governance") if isinstance(goal_doc.get("governance"), dict) else {}
    delivery = governance.get("delivery") if isinstance(governance.get("delivery"), dict) else None
    if delivery is not None:
        if delivery.get("require_goal_a") is False:
            findings.append(Finding(
                code="PYTHON-GOAL-002",
                message="goal.yaml sets governance.delivery.require_goal_a: false, disabling governed 'goal -a' delivery.",
                path="goal.yaml",
                severity="ERROR",
                remediation="Set governance.delivery.require_goal_a: true in goal.yaml.",
            ))
        elif delivery.get("require_goal_a") is not True:
            findings.append(Finding(
                code="PYTHON-GOAL-002",
                message="goal.yaml defines governance.delivery without require_goal_a: true.",
                path="goal.yaml",
                severity="WARNING",
                remediation="Set governance.delivery.require_goal_a: true in goal.yaml.",
            ))

    project = doc.get("project") if isinstance(doc.get("project"), dict) else {}
    poetry = (
        doc.get("tool", {}).get("poetry", {})
        if isinstance(doc.get("tool"), dict) and isinstance(doc.get("tool", {}).get("poetry"), dict)
        else {}
    )
    has_static_version = isinstance(project.get("version") or poetry.get("version"), str)
    versioning = goal_doc.get("versioning") if isinstance(goal_doc.get("versioning"), dict) else {}
    raw_ver_files = versioning.get("files") if isinstance(versioning.get("files"), list) else []
    ver_files = [str(item).strip() for item in raw_ver_files if isinstance(item, str) and item.strip()]

    if has_static_version and not any(
        entry == "pyproject.toml" or entry.startswith("pyproject.toml:")
        for entry in ver_files
    ):
        findings.append(Finding(
            code="PYTHON-GOAL-002",
            message="goal.yaml versioning.files does not track 'pyproject.toml:version' for static package version synchronization.",
            path="goal.yaml",
            severity=severity,
            remediation="Add 'pyproject.toml:version' to versioning.files in goal.yaml.",
        ))

    version_path = root / "VERSION"
    if version_path.is_file() and not any(
        entry == "VERSION" or entry.startswith("VERSION:")
        for entry in ver_files
    ):
        findings.append(Finding(
            code="PYTHON-GOAL-002",
            message="goal.yaml versioning.files does not track 'VERSION'.",
            path="goal.yaml",
            severity=severity,
            remediation="Add 'VERSION' to versioning.files in goal.yaml.",
        ))

    publishing = goal_doc.get("publishing") if isinstance(goal_doc.get("publishing"), dict) else {}
    strategies = goal_doc.get("strategies") if isinstance(goal_doc.get("strategies"), dict) else {}
    py_strategy = strategies.get("python") if isinstance(strategies.get("python"), dict) else {}
    publishing_disabled = (publishing.get("enabled") is False) or (py_strategy.get("publish_enabled") is False)

    if distributable and not private and not publishing_disabled:
        publish_cmd = py_strategy.get("publish")
        publish_enabled = (py_strategy.get("publish_enabled") is True) or (publishing.get("enabled") is True)
        if not (isinstance(publish_cmd, str) and publish_cmd.strip() and publish_enabled):
            findings.append(Finding(
                code="PYTHON-GOAL-002",
                message="goal.yaml does not enable Python publishing (strategies.python.publish and publish_enabled: true).",
                path="goal.yaml",
                severity=severity,
                remediation=(
                    "Configure strategies.python.publish and strategies.python.publish_enabled: true in goal.yaml, "
                    "or explicitly disable publishing / mark the package private."
                ),
            ))

    return findings


def _discover_source_packages(root: Path, doc: Dict[str, Any]) -> List[Tuple[str, Path]]:
    """Return (package_rel_prefix, fs_package_dir) pairs for importable Python packages."""
    candidates: List[Path] = []
    src_dir = root / "src"
    if src_dir.is_dir() and not _has_symlink_component(root, src_dir):
        candidates.append(src_dir)
    else:
        candidates.append(root)

    packages: List[Tuple[str, Path]] = []
    seen = set()
    for base in candidates:
        try:
            entries = sorted(base.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            if entry.name in _SKIP_DIRS or entry.name.startswith(".") or entry.name.endswith(".egg-info"):
                continue
            if _has_symlink_component(root, entry) or not entry.is_dir():
                continue
            init_py = entry / "__init__.py"
            if init_py.is_file() and not _has_symlink_component(root, init_py):
                if entry.name not in seen:
                    seen.add(entry.name)
                    packages.append((entry.name, entry))
    return packages


def _source_roots(root: Path, doc: Optional[Dict[str, Any]]) -> List[Path]:
    """Directories that hold top-level packages: setuptools ``packages.find.where`` and the ``""`` entry of
    ``package-dir`` (both relative to the project root and never escaping it), then ``src/`` and the root."""
    declared: List[str] = []
    tool = doc.get("tool") if isinstance(doc, dict) else None
    setuptools_cfg = tool.get("setuptools") if isinstance(tool, dict) else None
    if isinstance(setuptools_cfg, dict):
        packages = setuptools_cfg.get("packages")
        find = packages.get("find") if isinstance(packages, dict) else None
        where = find.get("where") if isinstance(find, dict) else None
        if isinstance(where, str):
            declared.append(where)
        elif isinstance(where, list):
            declared.extend(w for w in where if isinstance(w, str))
        package_dir = setuptools_cfg.get("package-dir")
        if isinstance(package_dir, dict) and isinstance(package_dir.get(""), str):
            declared.append(package_dir[""])
    roots: List[Path] = []
    for rel in declared:
        parts = Path(rel).parts
        if Path(rel).is_absolute() or ".." in parts:
            continue
        candidate = root.joinpath(*parts) if parts else root
        if candidate not in roots:
            roots.append(candidate)
    for default in (root / "src", root):
        if default not in roots:
            roots.append(default)
    return roots


def _resolve_module_file(root: Path, module_path: str, doc: Optional[Dict[str, Any]] = None) -> Optional[Path]:
    parts = module_path.split(".")
    if any(not p or p in {".", ".."} for p in parts):
        return None
    for prefix in _source_roots(root, doc):
        pkg_init = prefix.joinpath(*parts, "__init__.py")
        if pkg_init.is_file() and not _has_symlink_component(root, pkg_init):
            return pkg_init
        mod_file = prefix.joinpath(*parts).with_suffix(".py")
        if mod_file.is_file() and not _has_symlink_component(root, mod_file):
            return mod_file
    return None


def _is_main_guard(test: ast.expr) -> bool:
    """Return True when ``test`` checks ``__name__ == '__main__'``."""
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
        return False
    if len(test.comparators) != 1:
        return False
    left, right = test.left, test.comparators[0]
    return (
        isinstance(left, ast.Name)
        and left.id == "__name__"
        and isinstance(right, ast.Constant)
        and right.value == "__main__"
    ) or (
        isinstance(right, ast.Name)
        and right.id == "__name__"
        and isinstance(left, ast.Constant)
        and left.value == "__main__"
    )


def _iter_module_level_statements(stmts: Sequence[ast.stmt]) -> Iterator[ast.stmt]:
    """Yield statements evaluated in module global scope (try/if/with), skipping functions/classes/__main__."""
    try_types = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)
    for node in stmts:
        yield node
        if isinstance(node, try_types):
            for branch in (node.body, *(handler.body for handler in node.handlers), node.orelse, node.finalbody):
                yield from _iter_module_level_statements(branch)
        elif isinstance(node, ast.If):
            if not _is_main_guard(node.test):
                yield from _iter_module_level_statements(node.body)
            yield from _iter_module_level_statements(node.orelse)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            yield from _iter_module_level_statements(node.body)


def _module_defines_symbol(source_text: str, attr_chain: str) -> bool:
    top_attr = attr_chain.split(".", 1)[0]
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return False
    for node in _iter_module_level_statements(tree.body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == top_attr:
            return True
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == top_attr:
                    return True
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == top_attr:
            return True
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if bound == top_attr or alias.name == "*":
                    return True
    return False


def _module_exposes_version_flag(source_text: str) -> bool:
    """Return True when CLI source exposes ``--version`` explicitly or via Click's default decorator."""
    if "--version" in source_text or "version_probe" in source_text:
        return True
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_version_option = (isinstance(func, ast.Name) and func.id == "version_option") or (
            isinstance(func, ast.Attribute) and func.attr == "version_option"
        )
        if not is_version_option:
            continue
        if any(isinstance(arg, ast.Starred) for arg in node.args):
            continue
        # click.version_option(version=None, *param_decls, ...): omitting param_decls registers '--version'.
        if len(node.args) <= 1:
            return True
        if any(isinstance(arg, ast.Constant) and arg.value == "--version" for arg in node.args[1:]):
            return True
    return False


def _resolve_import_from_module(
    mod_name: str,
    mod_file: Path,
    node: ast.ImportFrom,
) -> Optional[str]:
    """Resolve the absolute module path for an absolute or relative ``from ... import ...`` node."""
    if node.level == 0:
        return node.module or None
    pkg_parts = mod_name.split(".") if mod_file.name == "__init__.py" else mod_name.split(".")[:-1]
    up = node.level - 1
    if up > len(pkg_parts):
        return None
    base_parts = pkg_parts[: len(pkg_parts) - up]
    rel_parts = node.module.split(".") if node.module else []
    target_parts = base_parts + rel_parts
    return ".".join(target_parts) if target_parts else None


def _resolve_reexported_module_source(
    root: Path,
    mod_name: str,
    mod_file: Path,
    source_text: str,
    attr_name: str,
    doc: Dict[str, Any],
) -> Optional[str]:
    """Resolve one-hop `from <mod> import <symbol>` source when a wrapper module re-exports the CLI."""
    top_attr = attr_name.split(".", 1)[0]
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return None
    for node in _iter_module_level_statements(tree.body):
        if not isinstance(node, ast.ImportFrom):
            continue
        if not any((alias.asname or alias.name) == top_attr for alias in node.names):
            continue
        target_mod = _resolve_import_from_module(mod_name, mod_file, node)
        if not target_mod:
            continue
        target_file = _resolve_module_file(root, target_mod, doc)
        if target_file is None or target_file == mod_file:
            continue
        raw, err = _read_bounded_bytes(root, target_file)
        if err is not None or raw is None:
            continue
        return raw.decode("utf-8", errors="replace")
    return None


def _called_helper_exposes_version_flag(
    root: Path,
    mod_name: str,
    mod_file: Path,
    source_text: str,
    doc: Dict[str, Any],
) -> bool:
    """Return True when a called 1-hop same-package helper function/class handles ``--version``."""
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return False
    called_names = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    if not called_names:
        return False
    top_pkg = mod_name.split(".", 1)[0]
    imported_targets: Dict[str, Set[str]] = {}
    for node in _iter_module_level_statements(tree.body):
        if not isinstance(node, ast.ImportFrom):
            continue
        target_mod = _resolve_import_from_module(mod_name, mod_file, node)
        if not target_mod or target_mod.split(".", 1)[0] != top_pkg:
            continue
        for alias in node.names:
            if alias.name == "*":
                continue
            bound = alias.asname or alias.name
            if bound in called_names:
                imported_targets.setdefault(target_mod, set()).add(alias.name.split(".", 1)[0])

    seen_files: Set[Path] = set()
    for target_mod in sorted(imported_targets):
        if len(seen_files) >= _MAX_CLI_HELPER_MODULES:
            break
        target_file = _resolve_module_file(root, target_mod, doc)
        if target_file is None or target_file == mod_file or target_file in seen_files:
            continue
        seen_files.add(target_file)
        raw, err = _read_bounded_bytes(root, target_file)
        if err is not None or raw is None:
            continue
        helper_src = raw.decode("utf-8", errors="replace")
        try:
            helper_tree = ast.parse(helper_src)
        except SyntaxError:
            continue
        helper_lines = helper_src.splitlines(keepends=True)
        wanted = imported_targets[target_mod]
        for def_node in helper_tree.body:
            if not isinstance(def_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if def_node.name not in wanted or def_node.end_lineno is None:
                continue
            segment = "".join(helper_lines[def_node.lineno - 1 : def_node.end_lineno])
            if _module_exposes_version_flag(segment):
                return True
    return False


def _check_cli_scripts(root: Path, doc: Dict[str, Any]) -> List[Finding]:
    findings: List[Finding] = []
    project = doc.get("project")
    if not isinstance(project, dict):
        return findings
    scripts = project.get("scripts")
    if scripts is None:
        return findings
    if not isinstance(scripts, dict):
        return [Finding(
            code="PYTHON-DIST-002",
            message="[project.scripts] in pyproject.toml must be a table mapping CLI names to module:callable targets.",
            path="pyproject.toml",
            remediation="Declare valid CLI entry points under [project.scripts].",
        )]
    for cli_name, target in sorted(scripts.items()):
        if not isinstance(target, str) or not _ENTRYPOINT_RE.fullmatch(target.strip()):
            findings.append(Finding(
                code="PYTHON-DIST-002",
                message=f"CLI script '{cli_name}' has invalid entry-point target '{target}'.",
                path="pyproject.toml",
                remediation="Use 'package.module:callable' syntax in [project.scripts].",
            ))
            continue
        mod_name, attr_name = target.strip().split(":", 1)
        mod_file = _resolve_module_file(root, mod_name, doc)
        if mod_file is None:
            findings.append(Finding(
                code="PYTHON-DIST-002",
                message=f"CLI script '{cli_name}' points to missing module '{mod_name}'.",
                path="pyproject.toml",
                remediation=f"Create '{mod_name}' or update [project.scripts] in pyproject.toml.",
            ))
            continue
        raw, err = _read_bounded_bytes(root, mod_file)
        rel_mod = str(mod_file.relative_to(root))
        if err is not None or raw is None:
            findings.append(Finding(
                code="PYTHON-DIST-002",
                message=f"Cannot inspect CLI module '{rel_mod}': {err}",
                path=rel_mod,
                remediation="Ensure the CLI entry-point module is a readable regular Python file.",
            ))
            continue
        source_text = raw.decode("utf-8", errors="replace")
        if not _module_defines_symbol(source_text, attr_name):
            findings.append(Finding(
                code="PYTHON-DIST-002",
                message=f"CLI script '{cli_name}' target '{attr_name}' is not defined in '{rel_mod}'.",
                path=rel_mod,
                remediation=f"Define '{attr_name}' in '{rel_mod}' or fix [project.scripts].",
            ))
            continue
        has_version = _module_exposes_version_flag(source_text)
        if not has_version:
            reexport_src = _resolve_reexported_module_source(
                root, mod_name, mod_file, source_text, attr_name, doc,
            )
            if reexport_src is not None:
                has_version = _module_exposes_version_flag(reexport_src)
        if not has_version:
            has_version = _called_helper_exposes_version_flag(
                root, mod_name, mod_file, source_text, doc,
            )
        if not has_version:
            findings.append(Finding(
                code="PYTHON-DIST-002",
                message=f"CLI entry-point '{cli_name}' ({rel_mod}) does not expose '--version' introspection.",
                severity="WARNING",
                path=rel_mod,
                remediation="Support '--version' reporting source version, installed metadata, and dist artifact parity (PYTHON-DIST-002).",
            ))
    return findings


def _extract_wheel_version(wheel_name: str, zf: zipfile.ZipFile) -> Optional[str]:
    for name in zf.namelist():
        if name.endswith(".dist-info/METADATA") and name.count("/") == 1:
            meta_text = zf.read(name).decode("utf-8", errors="replace")
            for line in meta_text.splitlines():
                if line.startswith("Version:"):
                    return line.split(":", 1)[1].strip()
    parts = wheel_name[:-4].split("-") if wheel_name.endswith(".whl") else []
    return parts[1] if len(parts) >= 2 else None


def _check_dist_wheels(
    root: Path,
    declared_version: Optional[str],
    packages: List[Tuple[str, Path]],
) -> List[Finding]:
    findings: List[Finding] = []
    dist_dir = root / "dist"
    if not dist_dir.exists():
        return findings
    if _has_symlink_component(root, dist_dir) or not dist_dir.is_dir():
        return [Finding(
            code="PYTHON-DIST-003",
            message="dist/ must be a regular directory inside the repository.",
            path="dist",
            remediation="Replace symlinked or non-directory dist path with a regular directory.",
        )]

    wheels: List[Tuple[Tuple[int, str], Path]] = []
    try:
        entries = list(dist_dir.iterdir())
    except OSError as exc:
        return [Finding(
            code="PYTHON-DIST-003",
            message=f"Cannot list dist/ directory: {exc}",
            path="dist",
            remediation="Restore read permissions on dist/.",
        )]

    for entry in entries:
        if not entry.name.endswith(".whl"):
            continue
        rel_whl = f"dist/{entry.name}"
        if _has_symlink_component(root, entry) or not entry.is_file():
            findings.append(Finding(
                code="PYTHON-DIST-003",
                message=f"Wheel artifact '{rel_whl}' must be a regular non-symlink file.",
                path=rel_whl,
                remediation="Rebuild wheel artifacts as regular files in dist/.",
            ))
            continue
        st = entry.stat()
        if st.st_size > _MAX_WHEEL_BYTES:
            findings.append(Finding(
                code="PYTHON-DIST-003",
                message=f"Wheel artifact '{rel_whl}' exceeds {_MAX_WHEEL_BYTES} byte safety bound.",
                path=rel_whl,
                remediation="Inspect oversized wheel artifact in dist/.",
            ))
            continue
        wheels.append(((st.st_mtime_ns, entry.name), entry))

    if not wheels:
        return findings

    wheels.sort(key=lambda item: item[0])
    newest_wheel = wheels[-1][1]
    rel_newest = f"dist/{newest_wheel.name}"

    try:
        with zipfile.ZipFile(newest_wheel, "r") as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_WHEEL_MEMBERS:
                return findings + [Finding(
                    code="PYTHON-DIST-003",
                    message=f"Wheel '{rel_newest}' has {len(infos)} entries (limit {_MAX_WHEEL_MEMBERS}).",
                    path=rel_newest,
                    remediation="Rebuild clean wheel artifact without excessive entries.",
                )]
            total_uncompressed = 0
            wheel_py_files: Dict[str, bytes] = {}
            wheel_compiled_stems: Set[str] = set()
            for info in infos:
                norm_name = info.filename.replace("\\", "/")
                parts = [p for p in norm_name.split("/") if p]
                if norm_name.startswith("/") or ".." in parts:
                    return findings + [Finding(
                        code="PYTHON-DIST-003",
                        message=f"Wheel '{rel_newest}' contains unsafe member path '{info.filename}'.",
                        path=rel_newest,
                        remediation="Rebuild wheel with canonical relative member paths.",
                    )]
                total_uncompressed += max(0, info.file_size)
                if total_uncompressed > _MAX_WHEEL_UNCOMPRESSED_BYTES:
                    return findings + [Finding(
                        code="PYTHON-DIST-003",
                        message=f"Wheel '{rel_newest}' uncompressed payload exceeds {_MAX_WHEEL_UNCOMPRESSED_BYTES} bytes.",
                        path=rel_newest,
                        remediation="Rebuild clean wheel within size bounds.",
                    )]
                if parts and not parts[0].endswith((".dist-info", ".data")):
                    if norm_name.endswith(".py"):
                        wheel_py_files["/".join(parts)] = zf.read(info.filename)
                    elif norm_name.endswith((".so", ".pyd")):
                        # Cython/sorust compiles `pkg/mod.py` into `pkg/mod.<abi>.so|.pyd` inside the wheel.
                        stem_name = parts[-1].split(".", 1)[0]
                        wheel_compiled_stems.add("/".join([*parts[:-1], stem_name]))

            wheel_ver = _extract_wheel_version(newest_wheel.name, zf)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        return findings + [Finding(
            code="PYTHON-DIST-003",
            message=f"Corrupt or unreadable wheel '{rel_newest}': {exc}",
            path=rel_newest,
            remediation="Rebuild wheel with `python -m build --wheel`.",
        )]

    if declared_version and wheel_ver and not _versions_equivalent(wheel_ver, declared_version):
        findings.append(Finding(
            code="PYTHON-DIST-001",
            message=(
                f"version_mismatch: newest wheel '{rel_newest}' has version '{wheel_ver}', "
                f"expected source version '{declared_version}'."
            ),
            path=rel_newest,
            remediation="Rebuild dist/ wheel (`python -m build --wheel`) or remove stale artifacts before release.",
        ))

    for pkg_name, pkg_dir in packages:
        for src_py in sorted(pkg_dir.rglob("*.py")):
            rel_inside_pkg = src_py.relative_to(pkg_dir)
            if any(part in _SKIP_DIRS or part.startswith(".") for part in rel_inside_pkg.parts):
                continue
            rel_src = str(src_py.relative_to(root))
            src_bytes, err = _read_bounded_bytes(root, src_py)
            if err is not None or src_bytes is None:
                findings.append(Finding(
                    code="PYTHON-DIST-003",
                    message=f"Cannot read source module '{rel_src}' for wheel parity check: {err}",
                    path=rel_src,
                    remediation="Ensure all package source modules are regular bounded files.",
                ))
                continue
            wheel_key = f"{pkg_name}/{rel_inside_pkg.as_posix()}"
            module_stem = wheel_key[:-3] if wheel_key.endswith(".py") else wheel_key
            if wheel_key not in wheel_py_files and module_stem not in wheel_compiled_stems:
                findings.append(Finding(
                    code="PYTHON-DIST-003",
                    message=f"build_file_missing: source module '{rel_src}' is absent from '{rel_newest}'.",
                    path=rel_src,
                    remediation="Rebuild wheel (`python -m build --wheel`) so all source modules are packaged.",
                ))
            elif wheel_key in wheel_py_files and wheel_py_files[wheel_key] != src_bytes:
                findings.append(Finding(
                    code="PYTHON-DIST-001",
                    message=f"build_content_differs: '{rel_src}' differs byte-for-byte from packaged '{wheel_key}' in '{rel_newest}'.",
                    path=rel_src,
                    remediation="Rebuild wheel (`python -m build --wheel`) so dist/ matches the source commit byte-for-byte.",
                ))
    return findings


def check_python_pack(root: Path, *, require_goal_config: bool = True) -> List[Finding]:
    """Run S1 static conformance checks for wellmanifest/python."""
    root = root.resolve()
    pyproject_path = root / "pyproject.toml"
    if not pyproject_path.exists() and not pyproject_path.is_symlink():
        if require_goal_config:
            return [Finding(
                code="PYTHON-DIST-001",
                message="Repository adopting 'wellmanifest/python' is missing pyproject.toml.",
                path="pyproject.toml",
                remediation="Create pyproject.toml declaring [project] metadata and build-system.",
            )]
        goal_path = root / "goal.yaml"
        if goal_path.exists() or goal_path.is_symlink():
            _, goal_findings = _load_goal_yaml(root, goal_path)
            return goal_findings
        return []

    doc, load_findings = _load_pyproject(root, pyproject_path)
    if load_findings or doc is None:
        return load_findings

    findings: List[Finding] = []
    project = doc.get("project") if isinstance(doc.get("project"), dict) else {}
    poetry = (
        doc.get("tool", {}).get("poetry", {})
        if isinstance(doc.get("tool"), dict) and isinstance(doc.get("tool", {}).get("poetry"), dict)
        else {}
    )
    if not project and not poetry and not require_goal_config:
        return _check_goal_distribution(root, doc, require_goal_config=False)

    pyproject_version = project.get("version") or poetry.get("version")
    declared_version = pyproject_version.strip() if isinstance(pyproject_version, str) and pyproject_version.strip() else None

    version_path = root / "VERSION"
    if version_path.exists():
        ver_raw, ver_err = _read_bounded_bytes(root, version_path)
        if ver_err is not None or ver_raw is None:
            findings.append(Finding(
                code="PYTHON-DIST-001",
                message=f"Cannot read VERSION safely: {ver_err}",
                path="VERSION",
                remediation="Ensure VERSION is a regular UTF-8 file.",
            ))
        else:
            file_version = _parse_version_file(ver_raw.decode("utf-8", errors="replace"))
            if declared_version and file_version and not _versions_equivalent(declared_version, file_version):
                findings.append(Finding(
                    code="PYTHON-DIST-001",
                    message=(
                        f"version_mismatch: pyproject.toml version '{declared_version}' "
                        f"differs from VERSION '{file_version}'."
                    ),
                    path="pyproject.toml",
                    remediation="Synchronize pyproject.toml and VERSION before building or releasing.",
                ))
            declared_version = file_version or declared_version

    if not declared_version and "version" not in (project.get("dynamic") or []):
        findings.append(Finding(
            code="PYTHON-DIST-001",
            message="pyproject.toml does not declare a package version.",
            path="pyproject.toml",
            remediation="Declare [project].version in pyproject.toml (and keep it synchronized with VERSION).",
        ))

    findings.extend(_check_cli_scripts(root, doc))
    packages = _discover_source_packages(root, doc)
    findings.extend(_check_dist_wheels(root, declared_version, packages))
    findings.extend(_check_goal_distribution(root, doc, require_goal_config=require_goal_config))
    return findings
