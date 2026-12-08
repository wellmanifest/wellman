"""Unit tests for wellmanifest/sorust, scope, webpage, and usermanual conformance checkers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from wellman.runner import ConformanceRunner


def test_sorust_checker_validates_config_rust_and_manifest(tmp_path: Path) -> None:
    (tmp_path / "crates" / "demo-kernel" / "src").mkdir(parents=True)
    (tmp_path / "include").mkdir()
    (tmp_path / "src" / "demo_pkg" / "_native").mkdir(parents=True)

    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["sorust[build]==0.1.0"]\nbuild-backend = "sorust.backend"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "0.1.0"\n\n'
        '[tool.sorust]\npython-modules = ["demo_pkg._fast"]\n'
        'rust-manifest = "crates/demo-kernel/Cargo.toml"\n'
        'rust-library = "demo_kernel"\nartifact-package = "demo_pkg"\nabi-version = 1\n',
        encoding="utf-8",
    )
    (tmp_path / "crates" / "demo-kernel" / "Cargo.toml").write_text(
        '[package]\nname = "demo-kernel"\nversion = "0.1.0"\nedition = "2021"\n\n'
        '[lib]\nname = "demo_kernel"\ncrate-type = ["cdylib", "rlib"]\n',
        encoding="utf-8",
    )
    (tmp_path / "crates" / "demo-kernel" / "Cargo.lock").write_text("# lock\n", encoding="utf-8")
    (tmp_path / "include" / "demo.h").write_text("int demo_abi(void);\n", encoding="utf-8")

    so_bytes = b"\x7fELFdemo"
    hdr_bytes = b"int demo_abi(void);\n"
    so_path = tmp_path / "src" / "demo_pkg" / "_native" / "libdemo_kernel.so"
    hdr_path = tmp_path / "src" / "demo_pkg" / "_native" / "demo.h"
    so_path.write_bytes(so_bytes)
    hdr_path.write_bytes(hdr_bytes)

    manifest = {
        "schema": "sorust.artifacts/v2",
        "abi_version": 1,
        "artifacts": [
            {"kind": "rust-cdylib", "path": "_native/libdemo_kernel.so", "sha256": hashlib.sha256(so_bytes).hexdigest()},
        ],
        "headers": [
            {"path": "_native/demo.h", "sha256": hashlib.sha256(hdr_bytes).hexdigest()},
        ],
        "resources": [],
    }
    (tmp_path / "src" / "demo_pkg" / "sorust-artifacts.json").write_text(json.dumps(manifest), encoding="utf-8")

    runner = ConformanceRunner(tmp_path)
    assert runner.check_sorust(require_present=True) == []

    # Corrupt artifact -> SORUST-MANIFEST-001
    so_path.write_bytes(b"corrupted")
    codes = {f.code for f in runner.check_sorust(require_present=True)}
    assert "SORUST-MANIFEST-001" in codes


def test_sorust_checker_rejects_missing_cdylib_and_lock(tmp_path: Path) -> None:
    (tmp_path / "crates" / "demo-kernel").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nbuild-backend = "setuptools.build_meta"\n'
        '[tool.sorust]\nrust-manifest = "crates/demo-kernel/Cargo.toml"\n'
        'rust-library = "demo_kernel"\nartifact-package = "demo_pkg"\nabi-version = 1\n',
        encoding="utf-8",
    )
    (tmp_path / "crates" / "demo-kernel" / "Cargo.toml").write_text(
        '[package]\nname = "demo-kernel"\nversion = "0.1.0"\n[lib]\ncrate-type = ["rlib"]\n',
        encoding="utf-8",
    )
    codes = {f.code for f in ConformanceRunner(tmp_path).check_sorust(require_present=True)}
    assert "SORUST-CFG-001" in codes
    assert "SORUST-RUST-001" in codes


def test_scope_webpage_usermanual_checkers(tmp_path: Path) -> None:
    runner = ConformanceRunner(tmp_path)
    assert [f.code for f in runner.check_scope(require_present=True)] == ["GOV-SCOPE-MISSING"]
    assert [f.code for f in runner.check_webpage(require_present=True)] == ["GOV-WEBPAGE-MISSING"]
    assert [f.code for f in runner.check_usermanual(require_present=True)] == ["GOV-USERMANUAL-MISSING"]

    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "demo.scope.json").write_text('{"schema":"wellmanifest.scope/binding/v1"}', encoding="utf-8")
    (tmp_path / "webpage.yaml").write_text("site:\n  name: demo\npages: []\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "README.md").write_text("# Docs\n", encoding="utf-8")

    assert runner.check_scope(require_present=True) == []
    assert runner.check_webpage(require_present=True) == []
    assert runner.check_usermanual(require_present=True) == []
