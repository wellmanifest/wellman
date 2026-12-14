"""Unit tests for the S1 static conformance checker of wellmanifest/python."""

from __future__ import annotations

from pathlib import Path
import zipfile

from wellman.python_pack_checker import _parse_goal_yaml_fallback, check_python_pack
from wellman.runner import ConformanceRunner


_VALID_GOAL_YAML = """\
version: '1.0'
project:
  name: demo-pkg
  type:
  - python
versioning:
  strategy: semver
  files:
  - VERSION
  - pyproject.toml:version
strategies:
  python:
    test: pytest -q
    build: python -m build
    publish: twine upload dist/*
    publish_enabled: true
"""


def _make_wheel(
    wheel_path: Path,
    *,
    pkg_name: str = "demo_pkg",
    version: str = "1.2.3",
    files: dict[str, bytes],
) -> None:
    wheel_path.parent.mkdir(parents=True, exist_ok=True)
    dist_info = f"{pkg_name}-{version}.dist-info"
    with zipfile.ZipFile(wheel_path, "w") as zf:
        zf.writestr(f"{dist_info}/METADATA", f"Metadata-Version: 2.1\nName: {pkg_name}\nVersion: {version}\n")
        for rel_path, content in files.items():
            zf.writestr(rel_path, content)


def test_python_pack_passes_clean_package_with_matching_wheel(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.2.3"\n\n'
        '[project.scripts]\ndemo = "demo_pkg.cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
    pkg = tmp_path / "src" / "demo_pkg"
    pkg.mkdir(parents=True)
    init_bytes = b'"""Demo package."""\n__version__ = "1.2.3"\n'
    cli_bytes = (
        b"import argparse\n"
        b"def main():\n"
        b"    p = argparse.ArgumentParser()\n"
        b'    p.add_argument("--version", action="store_true")\n'
    )
    (pkg / "__init__.py").write_bytes(init_bytes)
    (pkg / "cli.py").write_bytes(cli_bytes)

    _make_wheel(
        tmp_path / "dist" / "demo_pkg-1.2.3-py3-none-any.whl",
        pkg_name="demo_pkg",
        version="1.2.3",
        files={
            "demo_pkg/__init__.py": init_bytes,
            "demo_pkg/cli.py": cli_bytes,
        },
    )

    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/python")
    assert findings == []


def test_python_pack_detects_pyproject_and_version_mismatch(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text("1.2.4\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo-pkg"\nversion = "1.2.3"\n', encoding="utf-8")

    findings = check_python_pack(tmp_path)
    assert any(f.code == "PYTHON-DIST-001" and "version_mismatch" in f.message for f in findings)


def test_python_pack_detects_wheel_content_drift_and_missing_module(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo-pkg"\nversion = "1.2.3"\n', encoding="utf-8")
    pkg = tmp_path / "src" / "demo_pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_bytes(b"X = 2\n")
    (pkg / "extra.py").write_bytes(b"Y = 3\n")

    _make_wheel(
        tmp_path / "dist" / "demo_pkg-1.2.3-py3-none-any.whl",
        pkg_name="demo_pkg",
        version="1.2.3",
        files={"demo_pkg/__init__.py": b"X = 1\n"},
    )

    findings = check_python_pack(tmp_path)
    codes_msgs = [(f.code, f.message) for f in findings]
    assert any(code == "PYTHON-DIST-001" and "build_content_differs" in msg for code, msg in codes_msgs)
    assert any(code == "PYTHON-DIST-003" and "build_file_missing" in msg for code, msg in codes_msgs)


def test_python_pack_detects_broken_entrypoint_and_missing_version_flag(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-pkg"\nversion = "0.1.0"\n\n'
        '[project.scripts]\nmissing_mod = "demo_pkg.missing:run"\nno_ver = "demo_pkg.cli:run"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "src" / "demo_pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_bytes(b"")
    (pkg / "cli.py").write_bytes(b"def run():\n    return 0\n")

    findings = check_python_pack(tmp_path)
    errors = [f for f in findings if f.severity == "ERROR"]
    warnings = [f for f in findings if f.severity == "WARNING"]
    assert any(f.code == "PYTHON-DIST-002" and "missing_mod" in f.message for f in errors)
    assert any(f.code == "PYTHON-DIST-002" and "--version" in f.message for f in warnings)


def test_python_pack_rejects_unsafe_wheel_member_paths_and_symlinks(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo-pkg"\nversion = "0.1.0"\n', encoding="utf-8")
    dist = tmp_path / "dist"
    dist.mkdir()
    bad_whl = dist / "demo_pkg-0.1.0-py3-none-any.whl"
    with zipfile.ZipFile(bad_whl, "w") as zf:
        zf.writestr("../escape.py", "Evil = 1\n")

    findings = check_python_pack(tmp_path)
    assert any(f.code == "PYTHON-DIST-003" and "unsafe member path" in f.message for f in findings)

    outside = tmp_path.parent / "outside_pyproject.toml"
    outside.write_text('[project]\nname = "x"\nversion = "0.1.0"\n', encoding="utf-8")
    (tmp_path / "pyproject.toml").unlink()
    (tmp_path / "pyproject.toml").symlink_to(outside)
    sym_findings = check_python_pack(tmp_path)
    assert any(f.code == "PYTHON-DIST-001" and "symlink" in f.message for f in sym_findings)


def test_python_pack_missing_goal_yaml_two_tier_severity(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n',
        encoding="utf-8",
    )

    strict = [f for f in check_python_pack(tmp_path, require_goal_config=True) if f.code == "PYTHON-GOAL-001"]
    assert len(strict) == 1
    assert strict[0].severity == "ERROR"

    advisory = [f for f in check_python_pack(tmp_path, require_goal_config=False) if f.code == "PYTHON-GOAL-001"]
    assert len(advisory) == 1
    assert advisory[0].severity == "WARNING"


def test_python_pack_exempts_private_and_tool_only_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "internal-pkg"\nversion = "0.1.0"\n'
        'classifiers = ["Private :: Do Not Upload"]\n',
        encoding="utf-8",
    )
    assert check_python_pack(tmp_path, require_goal_config=True) == []

    tool_only = tmp_path.parent / "tool_only_repo"
    tool_only.mkdir()
    (tool_only / "pyproject.toml").write_text("[tool.pytest.ini_options]\ntestpaths = ['tests']\n", encoding="utf-8")
    assert check_python_pack(tool_only, require_goal_config=False) == []


def test_python_pack_goal_yaml_delivery_versioning_and_publish_checks(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "goal.yaml").write_text(
        "governance:\n"
        "  delivery:\n"
        "    require_goal_a: false\n"
        "versioning:\n"
        "  files:\n"
        "  - other.txt\n"
        "strategies:\n"
        "  python:\n"
        "    publish_enabled: true\n",
        encoding="utf-8",
    )

    findings = [f for f in check_python_pack(tmp_path, require_goal_config=True) if f.code == "PYTHON-GOAL-002"]
    assert any(f.severity == "ERROR" and "require_goal_a: false" in f.message for f in findings)
    assert any(f.severity == "ERROR" and "pyproject.toml:version" in f.message for f in findings)
    assert any(f.severity == "ERROR" and "VERSION" in f.message for f in findings)
    assert any(f.severity == "ERROR" and "strategies.python.publish" in f.message for f in findings)

    # governance.delivery without require_goal_a emits a WARNING; publish_enabled: false suppresses publish error
    (tmp_path / "goal.yaml").write_text(
        "governance:\n"
        "  delivery:\n"
        "    default_mode: pull-request\n"
        "versioning:\n"
        "  files:\n"
        "  - VERSION\n"
        "  - pyproject.toml:version\n"
        "strategies:\n"
        "  python:\n"
        "    publish_enabled: false\n",
        encoding="utf-8",
    )
    relaxed = check_python_pack(tmp_path, require_goal_config=True)
    assert [f.severity for f in relaxed] == ["WARNING"]
    assert relaxed[0].code == "PYTHON-GOAL-002"


def test_python_pack_rejects_goal_yaml_symlink(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    outside = tmp_path.parent / "outside_goal.yaml"
    outside.write_text(_VALID_GOAL_YAML, encoding="utf-8")
    (tmp_path / "goal.yaml").symlink_to(outside)

    findings = check_python_pack(tmp_path, require_goal_config=False)
    assert any(f.code == "PYTHON-GOAL-001" and f.severity == "ERROR" and "symlink" in f.message for f in findings)


def test_parse_goal_yaml_fallback_nested_dicts_and_lists() -> None:
    parsed = _parse_goal_yaml_fallback(
        "version: '1.0' # header\n"
        "governance:\n"
        "  delivery:\n"
        "    require_goal_a: true\n"
        "versioning:\n"
        "  files:\n"
        "  - VERSION\n"
        "  - pyproject.toml:version\n"
        "strategies:\n"
        "  python:\n"
        "    publish: python -m twine upload --skip-existing dist/*\n"
        "    publish_enabled: true\n"
        "    flags: []\n"
    )
    assert parsed["governance"]["delivery"]["require_goal_a"] is True
    assert parsed["versioning"]["files"] == ["VERSION", "pyproject.toml:version"]
    assert parsed["strategies"]["python"]["publish_enabled"] is True
    assert parsed["strategies"]["python"]["flags"] == []


def test_resolve_module_file_prefers_package_init_over_sibling_shim(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n\n'
        '[project.scripts]\ndemo = "demo_pkg.cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    (tmp_path / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
    pkg = tmp_path / "demo_pkg"
    cli_pkg = pkg / "cli"
    cli_pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (pkg / "cli.py").write_text('"""Compatibility shim without main."""\n', encoding="utf-8")
    (cli_pkg / "__init__.py").write_text(
        'def main():\n    return "--version"\n',
        encoding="utf-8",
    )

    assert check_python_pack(tmp_path) == []


def test_runner_run_all_auto_activates_python_pack(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n',
        encoding="utf-8",
    )

    advisory_codes = [(f.code, f.severity) for f in ConformanceRunner(tmp_path).run_all()]
    assert ("PYTHON-GOAL-001", "WARNING") in advisory_codes

    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "standard-requirements.json").write_text(
        '{"schema": "wellman.standard-requirements/v1", "profiles": ["baseline"], "requirements": [{"id": "wellmanifest/python", "minimumLevel": "S1"}]}\n',
        encoding="utf-8",
    )
    strict_codes = [(f.code, f.severity) for f in ConformanceRunner(tmp_path).run_all()]
    assert ("PYTHON-GOAL-001", "ERROR") in strict_codes


def test_cli_entrypoint_resolves_under_setuptools_find_where_roots(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-pkg"\nversion = "0.1.0"\n\n'
        '[project.scripts]\ndaily = "extra_pkg.daily:main"\nlost = "nowhere_pkg.cli:main"\n\n'
        '[tool.setuptools.packages.find]\nwhere = ["src", "packages/extra", "../outside"]\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "packages" / "extra" / "extra_pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_bytes(b"")
    (pkg / "daily.py").write_text('def main():\n    return "--version"\n', encoding="utf-8")
    outside = tmp_path.parent / "outside" / "nowhere_pkg"
    outside.mkdir(parents=True)
    (outside / "__init__.py").write_bytes(b"")
    (outside / "cli.py").write_text('def main():\n    return "--version"\n', encoding="utf-8")

    errors = [f for f in check_python_pack(tmp_path) if f.code == "PYTHON-DIST-002" and f.severity == "ERROR"]
    assert not any("daily" in f.message for f in errors)
    assert any("'lost' points to missing module 'nowhere_pkg.cli'" in f.message for f in errors)


def test_cli_entrypoint_resolves_under_package_dir_root(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-pkg"\nversion = "0.1.0"\n\n'
        '[project.scripts]\ndemo = "lib_pkg.cli:main"\n\n'
        '[tool.setuptools.package-dir]\n"" = "lib"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "lib" / "lib_pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_bytes(b"")
    (pkg / "cli.py").write_text('def main():\n    return "--version"\n', encoding="utf-8")

    assert not [f for f in check_python_pack(tmp_path) if f.code == "PYTHON-DIST-002" and f.severity == "ERROR"]



def test_python_dist_001_accepts_equivalent_semver_and_pep440_dev_versions(tmp_path: Path) -> None:
    for file_ver, pkg_ver in (
        ("0.1.0-dev", "0.1.0.dev0"),
        ("0.3.0-dev", "0.3.0.dev0"),
        ("1.2.3-rc.1", "1.2.3rc1"),
        ("1.2.3-alpha.2", "1.2.3a2"),
        ("1.2.3-beta-0", "1.2.3b0"),
    ):
        case_dir = tmp_path / file_ver.replace(".", "_")
        case_dir.mkdir()
        (case_dir / "VERSION").write_text(file_ver + "\n", encoding="utf-8")
        (case_dir / "pyproject.toml").write_text(
            f'[project]\nname = "demo-pkg"\nversion = "{pkg_ver}"\n',
            encoding="utf-8",
        )
        (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
        pkg = case_dir / "demo_pkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_bytes(b"")
        _make_wheel(
            case_dir / "dist" / f"demo_pkg-{pkg_ver}-py3-none-any.whl",
            pkg_name="demo_pkg",
            version=pkg_ver,
            files={"demo_pkg/__init__.py": b""},
        )

        assert check_python_pack(case_dir) == []


def test_python_dist_001_rejects_non_equivalent_prerelease_or_numeric_versions(tmp_path: Path) -> None:
    for idx, (file_ver, pkg_ver) in enumerate((
        ("0.8.1", "0.1.0.dev0"),
        ("0.2.0-dev", "0.1.0.dev0"),
        ("0.1.0-dev.1", "0.1.0.dev2"),
    )):
        case_dir = tmp_path / f"mismatch_{idx}"
        case_dir.mkdir()
        (case_dir / "VERSION").write_text(file_ver + "\n", encoding="utf-8")
        (case_dir / "pyproject.toml").write_text(
            f'[project]\nname = "demo-pkg"\nversion = "{pkg_ver}"\n',
            encoding="utf-8",
        )
        (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")

        findings = check_python_pack(case_dir)
        assert [f.code for f in findings] == ["PYTHON-DIST-001"]
        assert "version_mismatch" in findings[0].message


def test_python_dist_001_accepts_markdown_version_file(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text(
        "# Version\n\n## Current Version\n\n`0.12.0`\n\nRelease freeze note.\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-pkg"\nversion = "0.12.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")

    assert check_python_pack(tmp_path) == []


def test_python_dist_001_rejects_mismatched_markdown_version_file(tmp_path: Path) -> None:
    (tmp_path / "VERSION").write_text(
        "# Version\n\n## Current Version\n\n`0.13.0`\n\nRelease note.\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-pkg"\nversion = "0.12.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")

    findings = check_python_pack(tmp_path)
    assert [f.code for f in findings] == ["PYTHON-DIST-001"]
    assert "version_mismatch" in findings[0].message
    assert "'0.13.0'" in findings[0].message


def test_python_dist_002_recognizes_click_version_option(tmp_path: Path) -> None:
    def _build_case(name: str, cli_source: str) -> List[Any]:
        case_dir = tmp_path / name
        case_dir.mkdir()
        (case_dir / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        (case_dir / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
            '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n\n'
            '[project.scripts]\ndemo = "demo_pkg.cli:main"\n',
            encoding="utf-8",
        )
        (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
        pkg = case_dir / "demo_pkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_bytes(b"")
        (pkg / "cli.py").write_text(cli_source, encoding="utf-8")
        return [f for f in check_python_pack(case_dir) if f.code == "PYTHON-DIST-002"]

    assert _build_case(
        "click_attr",
        "import click\n\n@click.group()\n@click.version_option(package_name='demo-pkg')\ndef main():\n    pass\n",
    ) == []
    assert _build_case(
        "click_direct",
        "from click import group, version_option\n\n@group()\n@version_option('1.2.3')\ndef main():\n    pass\n",
    ) == []

    custom_flag = _build_case(
        "click_custom_flag",
        "import click\n\n@click.group()\n@click.version_option(None, '-V')\ndef main():\n    pass\n",
    )
    assert len(custom_flag) == 1 and custom_flag[0].severity == "WARNING"

    comment_only = _build_case(
        "comment_only",
        "# click.version_option()\ndef main():\n    pass\n",
    )
    assert len(comment_only) == 1 and comment_only[0].severity == "WARNING"


def test_python_dist_002_follows_single_hop_reexport(tmp_path: Path) -> None:
    def _build_pkg(name: str, init_src: str, main_src: str) -> List[Any]:
        case_dir = tmp_path / name
        cli_dir = case_dir / "demo_pkg" / "cli"
        cli_dir.mkdir(parents=True)
        (case_dir / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        (case_dir / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
            '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n\n'
            '[project.scripts]\ndemo = "demo_pkg.cli:main"\n',
            encoding="utf-8",
        )
        (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
        (case_dir / "demo_pkg" / "__init__.py").write_bytes(b"")
        (cli_dir / "__init__.py").write_text(init_src, encoding="utf-8")
        (cli_dir / "main.py").write_text(main_src, encoding="utf-8")
        return [f for f in check_python_pack(case_dir) if f.code == "PYTHON-DIST-002"]

    assert _build_pkg(
        "abs_reexport",
        "from demo_pkg.cli.main import main\n",
        "def main():\n    return '--version'\n",
    ) == []
    assert _build_pkg(
        "rel_click_reexport",
        "from .main import cli as main\n",
        "import click\n\n@click.group()\n@click.version_option(package_name='demo-pkg')\ndef cli():\n    pass\n",
    ) == []
    missing = _build_pkg(
        "missing_version",
        "from .main import main\n",
        "def main():\n    return 'no flag here'\n",
    )
    assert len(missing) == 1 and missing[0].severity == "WARNING"


def test_python_dist_002_follows_called_same_package_helper(tmp_path: Path) -> None:
    def _build_pkg(name: str, cli_src: str, helper_src: str) -> List[Any]:
        case_dir = tmp_path / name
        pkg_dir = case_dir / "demo_pkg"
        pkg_dir.mkdir(parents=True)
        (case_dir / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        (case_dir / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
            '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n\n'
            '[project.scripts]\ndemo = "demo_pkg.cli:main"\n',
            encoding="utf-8",
        )
        (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
        (pkg_dir / "__init__.py").write_bytes(b"")
        (pkg_dir / "cli.py").write_text(cli_src, encoding="utf-8")
        (pkg_dir / "cli_flags.py").write_text(helper_src, encoding="utf-8")
        return [f for f in check_python_pack(case_dir) if f.code == "PYTHON-DIST-002"]

    assert _build_pkg(
        "abs_helper_called",
        "from demo_pkg.cli_flags import parse_flags\n\ndef main():\n    return parse_flags()\n",
        "def parse_flags():\n    return '--version'\n",
    ) == []
    assert _build_pkg(
        "rel_helper_called",
        "import argparse\nfrom .cli_flags import build_parser\n\ndef main():\n    return build_parser().parse_args()\n",
        "import argparse\ndef build_parser():\n    p = argparse.ArgumentParser()\n    p.add_argument('--version', action='version', version='1.0.0')\n    return p\n",
    ) == []
    unused_reexport = _build_pkg(
        "unused_helper_reexport",
        "from .cli_flags import parse_flags  # noqa: F401\n\ndef main():\n    return 0\n",
        "def parse_flags():\n    return '--version'\n",
    )
    assert len(unused_reexport) == 1 and unused_reexport[0].severity == "WARNING"
    uncalled_sibling_fn = _build_pkg(
        "uncalled_sibling_fn",
        "from .cli_flags import parse_basic\n\ndef main():\n    return parse_basic()\n",
        "def parse_basic():\n    return []\n\ndef unrelated_version():\n    return '--version'\n",
    )
    assert len(uncalled_sibling_fn) == 1 and uncalled_sibling_fn[0].severity == "WARNING"


def test_python_dist_002_recognizes_module_level_compound_definitions(tmp_path: Path) -> None:
    def _build_pkg(name: str, cli_src: str, extra_files: Optional[Dict[str, str]] = None) -> List[Any]:
        case_dir = tmp_path / name
        pkg_dir = case_dir / "demo_pkg"
        pkg_dir.mkdir(parents=True)
        (case_dir / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        (case_dir / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
            '[project]\nname = "demo-pkg"\nversion = "1.0.0"\n\n'
            '[project.scripts]\ndemo = "demo_pkg.cli:main"\n',
            encoding="utf-8",
        )
        (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
        (pkg_dir / "__init__.py").write_bytes(b"")
        (pkg_dir / "cli.py").write_text(cli_src, encoding="utf-8")
        for rel_name, content in (extra_files or {}).items():
            (pkg_dir / rel_name).write_text(content, encoding="utf-8")
        return [f for f in check_python_pack(case_dir) if f.code == "PYTHON-DIST-002"]

    assert _build_pkg(
        "try_except_with_version",
        "try:\n    import optdep\n    def main():\n        return '--version'\n"
        "except ImportError:\n    def main():\n        return 1\n",
    ) == []
    try_no_version = _build_pkg(
        "try_except_without_version",
        "try:\n    import optdep\n    def main():\n        return 0\n"
        "except ImportError:\n    def main():\n        return 1\n",
    )
    assert len(try_no_version) == 1 and try_no_version[0].severity == "WARNING"
    assert _build_pkg(
        "if_else_module_level",
        "FLAG = True\nif FLAG:\n    def main():\n        return '--version'\n"
        "else:\n    def main():\n        return 1\n",
    ) == []
    assert _build_pkg(
        "try_reexport",
        "try:\n    from demo_pkg.real_cli import main\n"
        "except ImportError:\n    def main():\n        return 1\n",
        extra_files={"real_cli.py": "def main():\n    return '--version'\n"},
    ) == []
    main_guard = _build_pkg(
        "main_guard_only",
        "if __name__ == '__main__':\n    def main():\n        return '--version'\n",
    )
    assert len(main_guard) == 1 and main_guard[0].severity == "ERROR" and "target 'main' is not defined" in main_guard[0].message
    nested_func = _build_pkg(
        "nested_func_only",
        "def outer():\n    def main():\n        return '--version'\n",
    )
    assert len(nested_func) == 1 and nested_func[0].severity == "ERROR" and "target 'main' is not defined" in nested_func[0].message


def test_wheel_compiled_extension_satisfies_source_module_parity(tmp_path: Path) -> None:
    case_dir = tmp_path / "compiled_ext_ok"
    pkg_dir = case_dir / "src" / "demo_pkg"
    pkg_dir.mkdir(parents=True)
    (case_dir / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    (case_dir / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.2.3"\n\n'
        '[tool.setuptools.packages.find]\nwhere = ["src"]\n',
        encoding="utf-8",
    )
    (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
    (pkg_dir / "__init__.py").write_bytes(b"__version__ = '1.2.3'\n")
    (pkg_dir / "_compiled.py").write_bytes(b"def fast():\n    return 1\n")
    _make_wheel(
        case_dir / "dist" / "demo_pkg-1.2.3-cp313-cp313-linux_x86_64.whl",
        pkg_name="demo_pkg",
        version="1.2.3",
        files={
            "demo_pkg/__init__.py": b"__version__ = '1.2.3'\n",
            "demo_pkg/_compiled.cpython-313-x86_64-linux-gnu.so": b"\x7fELF",
        },
    )
    assert check_python_pack(case_dir) == []


def test_wheel_missing_both_py_and_compiled_extension_fails_closed(tmp_path: Path) -> None:
    case_dir = tmp_path / "compiled_ext_missing"
    pkg_dir = case_dir / "src" / "demo_pkg"
    pkg_dir.mkdir(parents=True)
    (case_dir / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    (case_dir / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "demo-pkg"\nversion = "1.2.3"\n\n'
        '[tool.setuptools.packages.find]\nwhere = ["src"]\n',
        encoding="utf-8",
    )
    (case_dir / "goal.yaml").write_text(_VALID_GOAL_YAML, encoding="utf-8")
    (pkg_dir / "__init__.py").write_bytes(b"__version__ = '1.2.3'\n")
    (pkg_dir / "_compiled.py").write_bytes(b"def fast():\n    return 1\n")
    _make_wheel(
        case_dir / "dist" / "demo_pkg-1.2.3-cp313-cp313-linux_x86_64.whl",
        pkg_name="demo_pkg",
        version="1.2.3",
        files={
            "demo_pkg/__init__.py": b"__version__ = '1.2.3'\n",
            "demo_pkg/_other.cpython-313-x86_64-linux-gnu.so": b"\x7fELF",
        },
    )
    findings = [f for f in check_python_pack(case_dir) if f.code == "PYTHON-DIST-003"]
    assert len(findings) == 1
    assert "_compiled.py" in findings[0].message
