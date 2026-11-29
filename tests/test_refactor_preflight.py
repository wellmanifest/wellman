import json
import subprocess
import sys
from pathlib import Path

import pytest

from wellman.refactor_preflight import run_refactor_preflight, sccs, validate_workspace_v1


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def codes(report):
    return [f["code"] for f in report["findings"]]


def make_package(root: Path) -> None:
    write(root, "pkg/__init__.py", "")
    write(root, "pkg/a.py", "from . import b\n")
    write(root, "pkg/b.py", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from pkg import a\n")
    write(root, "pkg/mesh_x.py", "from pkg import core\nfrom pkg.mesh_y import Y\n")
    write(root, "pkg/mesh_y.py", "Y = 1\n")
    write(root, "pkg/core.py", "def run():\n    from pkg import mesh_x\n    return mesh_x\n")


def test_tarjan_reports_only_real_cycles():
    assert sccs({"a": {"b"}, "b": {"c"}, "c": set()}) == []
    assert sccs({"a": {"b"}, "b": {"a"}, "c": {"c"}}) == [["a", "b"], ["c"]]


def test_type_checking_import_is_not_a_cycle_but_runtime_import_is(tmp_path):
    make_package(tmp_path)
    assert "REFACTOR-CYCLE-001" not in codes(run_refactor_preflight(tmp_path, package="pkg"))
    write(tmp_path, "pkg/b.py", "from pkg import a\n")
    report = run_refactor_preflight(tmp_path, package="pkg")
    assert not report["ok"]
    assert any("pkg.a -> pkg.b -> pkg.a" in f["message"] for f in report["findings"])


def test_size_limits_cover_package_and_tests_with_early_warning(tmp_path):
    make_package(tmp_path)
    write(tmp_path, "pkg/big.py", "x = 1\n" * 501)
    write(tmp_path, "pkg/near.py", "x = 1\n" * 450)
    write(tmp_path, "tests/test_big.py", "x = 1\n" * 502)
    report = run_refactor_preflight(tmp_path, package="pkg")
    by_path = {f["path"]: f["code"] for f in report["findings"]}
    assert by_path["pkg/big.py"] == "REFACTOR-SIZE-001"
    assert by_path["tests/test_big.py"] == "REFACTOR-SIZE-001"
    assert by_path["pkg/near.py"] == "REFACTOR-SIZE-WARN"
    assert report["stats"] == {"modules": 8, "files_sized": 9, "errors": 2, "warnings": 1}


def test_facade_must_stay_thin_and_declare_exports(tmp_path):
    make_package(tmp_path)
    write(tmp_path, "pkg/shim.py", "# wellmanifest: facade\nfrom pkg.mesh_y import Y\n__all__ = ['Y']\n")
    assert "REFACTOR-FACADE-001" not in codes(run_refactor_preflight(tmp_path, package="pkg"))
    write(tmp_path, "pkg/shim.py", "# wellmanifest: facade\nfrom pkg.mesh_y import Y\ndef real():\n    return Y\n")
    report = run_refactor_preflight(tmp_path, package="pkg")
    message = next(f["message"] for f in report["findings"] if f["code"] == "REFACTOR-FACADE-001")
    assert "defines implementation: real" in message and "no __all__" in message


def test_extraction_plan_lists_facades_couplings_and_leaf_first_order(tmp_path):
    make_package(tmp_path)
    write(tmp_path, "pkg/cli.py", "from pkg.mesh_x import run\n")
    plan = run_refactor_preflight(tmp_path, package="pkg", extract_globs=["pkg/mesh_*.py"])["extraction"]
    assert plan["selected_modules"] == ["pkg.mesh_x", "pkg.mesh_y"]
    assert plan["inbound_host_importers"] == {"pkg.core": ["pkg.mesh_x"], "pkg.cli": ["pkg.mesh_x"]} or \
        plan["inbound_host_importers"] == {"pkg.cli": ["pkg.mesh_x"], "pkg.core": ["pkg.mesh_x"]}
    assert plan["outbound_host_couplings"] == {"pkg.mesh_x": ["pkg.core"]}
    assert plan["extraction_order"] == ["pkg.mesh_y", "pkg.mesh_x"] and plan["cyclic_modules"] == []


def git(root, *arguments):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@e.st", "-c", "user.name=t", *arguments],
                   check=True, capture_output=True)


def test_paired_test_admission_uses_the_diff_against_base(tmp_path):
    make_package(tmp_path)
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    base = subprocess.check_output(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], text=True).strip()
    write(tmp_path, "pkg/new_one.py", "A = 1\n")
    write(tmp_path, "pkg/new_two.py", "B = 1\n")
    write(tmp_path, "tests/test_new_two.py", "def test_b():\n    pass\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "split")
    report = run_refactor_preflight(tmp_path, package="pkg", base=base, require_paired_tests=True)
    assert [f["path"] for f in report["findings"] if f["code"] == "REFACTOR-PAIRED-TEST-001"] == ["pkg/new_one.py"]
    assert "REFACTOR-PAIRED-TEST-001" in codes(run_refactor_preflight(tmp_path, package="pkg", require_paired_tests=True))


def test_missing_package_is_reported(tmp_path):
    assert codes(run_refactor_preflight(tmp_path, package="nope")) == ["REFACTOR-PACKAGE-001"]


def workspace(**overrides):
    document = {
        "schema": "subactor.modularity/workspace/v1", "id": "w", "version": "0.1.0", "owners": [], "standards": [],
        "policies": {}, "conformance": {},
        "modules": [
            {"id": "low", "layer": "foundation", "state": {"role": "none"},
             "contracts": [{"id": "c", "uri": "https://x/low/v1"}]},
            {"id": "high", "layer": "application", "state": {"role": "owner", "domain": "d"}, "contracts": []},
        ],
        "links": [{"id": "ok", "from": "high", "to": "low", "contract": "https://x/low/v1", "mode": "link"}],
    }
    document.update(overrides)
    return document


def test_workspace_v1_accepts_a_consistent_document(tmp_path):
    assert validate_workspace_v1(workspace(), tmp_path) == []


@pytest.mark.parametrize("mutation,code", [
    ({"links": [{"id": "up", "from": "low", "to": "high", "mode": "link"}]}, "GOV-MODULARITY-LAYER"),
    ({"links": [{"id": "x", "from": "high", "to": "low", "contract": "https://other", "mode": "link"}]}, "GOV-MODULARITY-CONTRACT"),
    ({"links": [{"id": "x", "from": "high", "to": "low", "mode": "invoke"}]}, "GOV-MODULARITY-CONTRACT"),
    ({"links": [{"id": "x", "from": "high", "to": "ghost", "mode": "link"}]}, "GOV-MODULARITY-INVALID"),
    ({"schema": "other"}, "GOV-MODULARITY-INVALID"),
])
def test_workspace_v1_rejects_broken_boundaries(tmp_path, mutation, code):
    assert code in [c for c, _, _ in validate_workspace_v1(workspace(**mutation), tmp_path)]


def test_workspace_v1_rejects_duplicate_exporters_state_writers_and_digest_drift(tmp_path):
    write(tmp_path, "schema.json", "{}")
    modules = workspace()["modules"] + [
        {"id": "twin", "layer": "domain", "state": {"role": "owner", "domain": "d"},
         "contracts": [{"id": "c", "uri": "https://x/low/v1", "path": "schema.json", "digest": "sha256:" + "0" * 64}]}]
    found = {c for c, _, _ in validate_workspace_v1(workspace(modules=modules), tmp_path)}
    assert {"GOV-MODULARITY-CONTRACT", "GOV-MODULARITY-STATE"} <= found


def test_workspace_v1_rejects_link_cycles(tmp_path):
    modules = [{"id": n, "layer": "domain", "state": {"role": "none"}, "contracts": []} for n in ("a", "b")]
    links = [{"id": "ab", "from": "a", "to": "b", "mode": "link"}, {"id": "ba", "from": "b", "to": "a", "mode": "link"}]
    assert "GOV-MODULARITY-CYCLE" in [c for c, _, _ in validate_workspace_v1(workspace(modules=modules, links=links), tmp_path)]


def test_runner_checks_workspace_json_and_keeps_legacy_dsl(tmp_path):
    from wellman.runner import ConformanceRunner
    write(tmp_path, ".governance/modularity.json", json.dumps(workspace(links=[{"id": "up", "from": "low", "to": "high", "mode": "link"}])))
    found = ConformanceRunner(tmp_path).check_modularity()
    assert [f.code for f in found] == ["GOV-MODULARITY-LAYER"] and found[0].path == ".governance/modularity.json"
    (tmp_path / ".governance/modularity.json").write_text(json.dumps(workspace()), encoding="utf-8")
    assert ConformanceRunner(tmp_path).check_modularity() == []
    write(tmp_path, "modularity.dsl", "nothing here")
    assert [f.code for f in ConformanceRunner(tmp_path).check_modularity()] == ["GOV-MODULARITY-INVALID"]


def test_cli_refactor_check_exit_codes_and_json(tmp_path):
    make_package(tmp_path)
    environment = {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "PATH": "/usr/bin:/bin"}
    ok = subprocess.run([sys.executable, "-m", "wellman.cli", "refactor-check", "--root", str(tmp_path),
                         "--package", "pkg", "--json"], capture_output=True, text=True, env=environment)
    assert ok.returncode == 0 and json.loads(ok.stdout)["ok"] is True
    write(tmp_path, "pkg/big.py", "x = 1\n" * 501)
    bad = subprocess.run([sys.executable, "-m", "wellman.cli", "refactor-check", "--root", str(tmp_path),
                          "--package", "pkg"], capture_output=True, text=True, env=environment)
    assert bad.returncode == 1 and "REFACTOR-SIZE-001" in bad.stdout
