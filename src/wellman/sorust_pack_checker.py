"""Deterministic S1 static conformance checkers for sorust, scope, webpage, and usermanual."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

from wellman.validator import Finding

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_REL_RE = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.(?:/|$)).+$")
_SORUST_SCHEMAS = frozenset({
    "sorust.artifacts/v1",
    "sorust.artifacts/v2",
    "sorust.rust-component/v1",
    "sorust.php-component/v1",
})
_PHP_MODES = {
    "ffi": ("php-ffi-cdylib", "_native/", {".so", ".dylib", ".dll"}),
    "extension": ("php-extension", "_native/", {".so", ".dylib", ".dll"}),
    "worker": ("php-worker", "_bin/", set()),
}
_PHP_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+$")
_PACKAGE_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*$")


def _err(code: str, message: str, path: str, remediation: str) -> Finding:
    return Finding(code=code, message=message, severity="ERROR", path=path, remediation=remediation)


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


def _load_pyproject(root: Path) -> Optional[Dict[str, Any]]:
    path = root / "pyproject.toml"
    if not path.is_file() or _has_symlink_component(root, path) or tomllib is None:
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _php_findings(doc: Dict[str, Any], rel: str) -> List[Finding]:
    def err(message: str, remediation: str) -> Finding:
        return _err("SORUST-MANIFEST-001", message, rel, remediation)

    fields = {"schema", "abi_version", "package", "platform", "rustc", "source_sha256", "php", "headers", "artifacts"}
    if set(doc) != fields:
        return [err("PHP component manifest fields are not closed.", "Use the sorust.php-component/v1 schema.")]
    if doc.get("abi_version") != 1 or type(doc.get("abi_version")) is bool:
        return [err("PHP component ABI must be integer 1.", "Set abi_version = 1.")]
    package = doc.get("package")
    if not isinstance(package, str) or not _PACKAGE_RE.fullmatch(package):
        return [err("Invalid PHP component package name.", "Use a dotted identifier.")]
    for key in ("platform", "rustc"):
        if not isinstance(doc.get(key), str) or not doc[key].strip():
            return [err(f"PHP component requires {key}.", f"Set {key}.")]
    if not isinstance(doc.get("source_sha256"), str) or not _HEX64_RE.fullmatch(doc["source_sha256"]):
        return [err("Invalid PHP component source_sha256.", "Use a lowercase 64-hex SHA-256 digest.")]
    php = doc.get("php")
    if not isinstance(php, dict) or set(php) - {"mode", "min_version", "max_version", "api", "zts"}:
        return [err("Invalid PHP component php block.", "Use mode/min_version/max_version and optional api/zts.")]
    mode = php.get("mode")
    if mode not in _PHP_MODES:
        return [err("Invalid PHP component mode.", "Use ffi, extension or worker.")]
    for key in ("min_version", "max_version"):
        if not isinstance(php.get(key), str) or not _PHP_VERSION_RE.fullmatch(php[key]):
            return [err(f"Invalid PHP {key}.", "Use MAJOR.MINOR.")]
    if tuple(map(int, php["min_version"].split("."))) > tuple(map(int, php["max_version"].split("."))):
        return [err("PHP min_version is newer than max_version.", "Fix the supported PHP range.")]
    if mode == "extension" and (
        not isinstance(php.get("api"), str) or not php["api"].isdigit() or type(php.get("zts")) is not bool
    ):
        return [err("PHP extension requires numeric api and boolean zts.", "Add api and zts.")]
    expected_kind, prefix, suffixes = _PHP_MODES[mode]
    artifacts = doc.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) != 1 or not isinstance(artifacts[0], dict):
        return [err("PHP component requires exactly one artifact.", "Declare one artifact.")]
    artifact = artifacts[0]
    if set(artifact) != {"kind", "path", "sha256"} or artifact.get("kind") != expected_kind:
        return [err("PHP artifact kind does not match mode.", "Use the kind assigned to the selected mode.")]
    path = artifact.get("path")
    if not isinstance(path, str) or not path.startswith(prefix) or "/" in path[len(prefix):] or ".." in path:
        return [err("Invalid PHP artifact path.", f"Use a direct child of {prefix}.")]
    if suffixes and Path(path).suffix not in suffixes:
        return [err("Invalid PHP artifact suffix.", "Use a native shared-library suffix.")]
    headers = doc.get("headers")
    if not isinstance(headers, list):
        return [err("PHP headers must be a list.", "Use [] for extension/worker or C headers for ffi.")]
    if mode == "ffi" and not headers:
        return [err("PHP ffi requires a C header.", "Declare at least one _native/*.h header.")]
    if mode != "ffi" and headers:
        return [err("Only PHP ffi accepts headers.", "Remove headers for extension/worker.")]
    for header in headers:
        if not isinstance(header, dict) or set(header) != {"path", "sha256"}:
            return [err("Invalid PHP header entry.", "Use path and sha256.")]
        hpath = header.get("path")
        if not isinstance(hpath, str) or not hpath.startswith("_native/") or not hpath.endswith(".h") or "/" in hpath[len("_native/"):]:
            return [err("Invalid PHP header path.", "Use a direct _native/*.h path.")]
    return []


def _verify_sorust_manifest(root: Path, manifest_path: Path) -> List[Finding]:
    findings: List[Finding] = []
    rel = manifest_path.relative_to(root).as_posix()
    if _has_symlink_component(root, manifest_path):
        return [_err(
            "SORUST-MANIFEST-001",
            f"Sorust artifact manifest '{rel}' must not be symlinked.",
            rel,
            "Replace symlinked manifest with a regular file.",
        )]
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [_err(
            "SORUST-MANIFEST-001",
            f"Invalid JSON in '{rel}': {exc}",
            rel,
            "Regenerate sorust-artifacts.json with sorust.backend.",
        )]
    if not isinstance(doc, dict) or doc.get("schema") not in _SORUST_SCHEMAS or doc.get("abi_version") != 1:
        return [_err(
            "SORUST-MANIFEST-001",
            f"'{rel}' must use schema sorust.artifacts/v1|v2, sorust.rust-component/v1 or sorust.php-component/v1 with abi_version=1.",
            rel,
            "Rebuild artifacts with sorust ABI v1.",
        )]
    if doc.get("schema") == "sorust.php-component/v1":
        findings = _php_findings(doc, rel)
        if findings:
            return findings

    pkg_dir = manifest_path.parent
    entries: List[Dict[str, Any]] = []
    for key in ("artifacts", "headers", "resources"):
        val = doc.get(key)
        if isinstance(val, list):
            entries.extend(item for item in val if isinstance(item, dict))
    for item in entries:
        item_path = item.get("path")
        expected_sha = item.get("sha256")
        if not isinstance(item_path, str) or not _SAFE_REL_RE.fullmatch(item_path):
            findings.append(_err("SORUST-MANIFEST-001", f"Invalid artifact path '{item_path}' in '{rel}'.", rel, "Use canonical relative POSIX paths."))
            continue
        if not isinstance(expected_sha, str) or not _HEX64_RE.fullmatch(expected_sha):
            findings.append(_err("SORUST-MANIFEST-001", f"Invalid SHA-256 digest for '{item_path}' in '{rel}'.", rel, "Store lowercase 64-hex SHA-256 digests."))
            continue
        target = pkg_dir / item_path
        if _has_symlink_component(root, target) or not target.is_file():
            findings.append(_err("SORUST-MANIFEST-001", f"Declared native artifact '{item_path}' is missing next to '{rel}'.", rel, "Rebuild or export complete sorust artifacts."))
            continue
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != expected_sha:
            findings.append(_err("SORUST-MANIFEST-001", f"Checksum mismatch for '{item_path}' in '{rel}'.", rel, "Rebuild sorust wheel so artifact hashes match."))
    return findings


def check_sorust_pack(root: Path, *, require_present: bool = False) -> List[Finding]:
    """Run S1 static conformance checks for wellmanifest/sorust."""
    root = root.resolve()
    php_manifest = root / "sorust-artifacts.json"
    php_present = php_manifest.exists() or php_manifest.is_symlink()
    php_findings = _verify_sorust_manifest(root, php_manifest) if php_present else []
    doc = _load_pyproject(root)
    if doc is None:
        if php_present:
            return php_findings
        if require_present:
            return [_err(
                "SORUST-CFG-001",
                "wellmanifest/sorust requires a valid pyproject.toml with [tool.sorust] or a sorust-artifacts.json PHP component.",
                "pyproject.toml",
                "Add [build-system] (sorust.backend) and [tool.sorust], or a valid PHP component manifest.",
            )]
        return []

    build_sys = doc.get("build-system") if isinstance(doc.get("build-system"), dict) else {}
    backend = build_sys.get("build-backend")
    tool = doc.get("tool") if isinstance(doc.get("tool"), dict) else {}
    sorust_cfg = tool.get("sorust")

    if sorust_cfg is None and backend not in {"sorust.backend", "sorust.rust_backend"}:
        if php_present:
            return php_findings
        if require_present:
            return [_err(
                "SORUST-CFG-001",
                "wellmanifest/sorust requires [tool.sorust] and build-backend='sorust.backend'|'sorust.rust_backend'.",
                "pyproject.toml",
                "Configure [build-system].build-backend and [tool.sorust] per wellmanifest/sorust.",
            )]
        return []

    findings: List[Finding] = list(php_findings)
    if backend not in {"sorust.backend", "sorust.rust_backend"}:
        findings.append(_err(
            "SORUST-CFG-001",
            f"pyproject.toml build-backend must be 'sorust.backend' or 'sorust.rust_backend' (got {backend!r}).",
            "pyproject.toml",
            "Set [build-system].build-backend = 'sorust.backend' (or 'sorust.rust_backend').",
        ))
    if not isinstance(sorust_cfg, dict):
        findings.append(_err(
            "SORUST-CFG-001",
            "[tool.sorust] table is required in pyproject.toml.",
            "pyproject.toml",
            "Add [tool.sorust] configuration.",
        ))
        return findings

    if sorust_cfg.get("abi-version") != 1 or type(sorust_cfg.get("abi-version")) is bool:
        findings.append(_err("SORUST-CFG-001", "[tool.sorust].abi-version must be integer 1.", "pyproject.toml", "Set abi-version = 1."))
    for field in ("rust-library", "artifact-package"):
        val = sorust_cfg.get(field)
        if not isinstance(val, str) or not val.strip():
            findings.append(_err("SORUST-CFG-001", f"[tool.sorust].{field} must be a non-empty string.", "pyproject.toml", f"Set {field} under [tool.sorust]."))

    has_manifest = "rust-manifest" in sorust_cfg
    has_component = "rust-component" in sorust_cfg
    if has_manifest == has_component:
        findings.append(_err(
            "SORUST-CFG-001",
            "[tool.sorust] must configure exactly one of 'rust-manifest' or 'rust-component'.",
            "pyproject.toml",
            "Specify either rust-manifest or [tool.sorust.rust-component].",
        ))
    elif has_manifest:
        rel_cargo = sorust_cfg.get("rust-manifest")
        if not isinstance(rel_cargo, str) or not _SAFE_REL_RE.fullmatch(rel_cargo):
            findings.append(_err("SORUST-RUST-001", "Invalid [tool.sorust].rust-manifest path.", "pyproject.toml", "Use a relative Cargo.toml path inside the repository."))
        else:
            cargo_path = root / rel_cargo
            if _has_symlink_component(root, cargo_path) or not cargo_path.is_file():
                findings.append(_err("SORUST-RUST-001", f"Rust manifest '{rel_cargo}' is missing or symlinked.", rel_cargo, "Create regular Cargo.toml at the declared path."))
            else:
                cargo_doc = tomllib.loads(cargo_path.read_text(encoding="utf-8")) if tomllib else {}
                crate_types = (cargo_doc.get("lib") or {}).get("crate-type") if isinstance(cargo_doc.get("lib"), dict) else []
                if not isinstance(crate_types, list) or "cdylib" not in crate_types:
                    findings.append(_err("SORUST-RUST-001", f"'{rel_cargo}' [lib].crate-type must include 'cdylib'.", rel_cargo, "Set crate-type = ['cdylib', 'rlib'] in Cargo.toml."))
                lock_path = cargo_path.parent / "Cargo.lock"
                if _has_symlink_component(root, lock_path) or not lock_path.is_file():
                    findings.append(_err("SORUST-RUST-001", f"Non-symlink Cargo.lock is required alongside '{rel_cargo}'.", lock_path.relative_to(root).as_posix(), "Generate a regular Cargo.lock with cargo generate-lockfile."))
                include_dir = root / "include"
                if not include_dir.is_dir() or not any(p.is_file() and p.suffix == ".h" for p in include_dir.iterdir()):
                    findings.append(_err("SORUST-RUST-001", "C ABI header include/*.h is missing for sorust Rust kernel.", "include", "Add C ABI header file(s) under include/*.h."))

    pkg = sorust_cfg.get("artifact-package")
    if isinstance(pkg, str) and pkg.strip():
        pkg_rel = pkg.replace(".", "/")
        for base in (root / "src" / pkg_rel, root / pkg_rel):
            manifest_path = base / "sorust-artifacts.json"
            if manifest_path.exists() or manifest_path.is_symlink():
                findings.extend(_verify_sorust_manifest(root, manifest_path))
                break

    return findings


def check_scope_pack(root: Path, *, require_present: bool = False) -> List[Finding]:
    """Run S1 static checks for wellmanifest/scope bindings and project-tree contracts."""
    root = root.resolve()
    candidates = [
        p for p in sorted(root.glob("contracts/*.json")) + [root / ".governance" / "scope.json"]
        if p.is_file() and ("scope" in p.name or "binding" in p.name)
    ]
    if not candidates:
        if require_present:
            return [_err(
                "GOV-SCOPE-MISSING",
                "wellmanifest/scope requires a scope binding or project-tree JSON contract.",
                "contracts",
                "Add contracts/*scope*.json or .governance/scope.json following wellmanifest/scope.",
            )]
        return []
    findings: List[Finding] = []
    for path in candidates:
        rel = path.relative_to(root).as_posix()
        if _has_symlink_component(root, path):
            findings.append(_err("GOV-SCOPE-INVALID", f"Scope contract '{rel}' must not be symlinked.", rel, "Replace symlink with regular file."))
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            findings.append(_err("GOV-SCOPE-INVALID", f"Invalid JSON in '{rel}': {exc}", rel, "Fix JSON syntax."))
            continue
        if not isinstance(doc, dict) or not str(doc.get("schema", "")).startswith("wellmanifest.scope/"):
            findings.append(_err("GOV-SCOPE-SCHEMA", f"'{rel}' must declare schema 'wellmanifest.scope/*'.", rel, "Set schema to wellmanifest.scope/binding/v1 or wellmanifest.scope/project-tree/v1."))
    return findings


def check_webpage_pack(root: Path, *, require_present: bool = False) -> List[Finding]:
    """Run S1 static checks for wellmanifest/webpage contract."""
    root = root.resolve()
    wp = root / "webpage.yaml"
    if not wp.exists() and not wp.is_symlink():
        if require_present:
            return [_err(
                "GOV-WEBPAGE-MISSING",
                "wellmanifest/webpage requires webpage.yaml at repository root.",
                "webpage.yaml",
                "Create webpage.yaml describing the site's public pages and metadata.",
            )]
        return []
    if _has_symlink_component(root, wp) or not wp.is_file():
        return [_err("GOV-WEBPAGE-INVALID", "webpage.yaml must be a regular non-symlink file.", "webpage.yaml", "Replace symlink with regular file.")]
    text = wp.read_text(encoding="utf-8", errors="replace").strip()
    if not text or ("site" not in text and "pages" not in text):
        return [_err("GOV-WEBPAGE-INVALID", "webpage.yaml must declare site/pages structure.", "webpage.yaml", "Populate webpage.yaml with site and pages fields.")]
    return []


def check_usermanual_pack(root: Path, *, require_present: bool = False) -> List[Finding]:
    """Run S1 static checks for wellmanifest/usermanual."""
    root = root.resolve()
    candidates = [root / "docs" / "README.md", root / ".governance" / "usermanual.json", root / "usermanual.json"]
    if not any(p.is_file() and not _has_symlink_component(root, p) for p in candidates):
        if require_present:
            return [_err(
                "GOV-USERMANUAL-MISSING",
                "wellmanifest/usermanual requires docs/README.md or usermanual.json.",
                "docs/README.md",
                "Create docs/README.md or .governance/usermanual.json.",
            )]
        return []
    return []
