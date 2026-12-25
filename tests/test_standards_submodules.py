"""Unit tests for offline pinned .wellmanifest submodule topology validation (wm-submodule-01)."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from wellman.standards_submodules import (
    SubmodulePin,
    parse_gitmodules_paths,
    read_local_gitlinks,
    validate_standards_submodules,
)

SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40
DIG_A = "sha256:" + "1" * 64
DIG_B = "sha256:" + "2" * 64


def _codes(report: dict) -> set[str]:
    return {item["code"] for item in report["findings"]}


class StandardsSubmodulesTests(unittest.TestCase):
    def test_minimal_and_full_profiles_with_matching_pins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entries = (
                SubmodulePin(
                    standard="wellmanifest/dsl",
                    path=".wellmanifest/dsl",
                    repository="https://github.com/wellmanifest/dsl.git",
                    revision=SHA_A,
                    digest=DIG_A,
                ),
                SubmodulePin(
                    standard="wellmanifest/policy-dsl",
                    path=".wellmanifest/policy-dsl",
                    repository="wellmanifest/policy-dsl",
                    revision=SHA_B,
                    digest=DIG_B,
                    dependencies=("wellmanifest/dsl",),
                ),
            )
            minimal = validate_standards_submodules(
                root,
                repository_id="wellmanifest/example",
                entries=entries,
                required_standards=("wellmanifest/policy-dsl",),
                profile="minimal",
                governance_lock_pins={
                    "wellmanifest/dsl": (SHA_A, DIG_A),
                    "wellmanifest/policy-dsl": (SHA_B, DIG_B),
                },
                gitlinks={
                    ".wellmanifest/dsl": SHA_A,
                    ".wellmanifest/policy-dsl": SHA_B,
                },
            )
            self.assertTrue(minimal["ok"], minimal["findings"])

            extra = SubmodulePin(
                standard="wellmanifest/optional",
                path=".wellmanifest/optional",
                repository="wellmanifest/optional",
                revision=SHA_C,
            )
            min_extra = validate_standards_submodules(
                root,
                repository_id="wellmanifest/example",
                entries=(*entries, extra),
                required_standards=("wellmanifest/policy-dsl",),
                profile="minimal",
            )
            self.assertIn("WM-SUB-002", _codes(min_extra))

            full_extra = validate_standards_submodules(
                root,
                repository_id="wellmanifest/example",
                entries=(*entries, extra),
                required_standards=("wellmanifest/policy-dsl",),
                profile="full",
            )
            self.assertTrue(full_extra["ok"], full_extra["findings"])

    def test_rejects_auto_fetch_self_submodule_bad_path_and_non_sha(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = (
                SubmodulePin(
                    standard="wellmanifest/self",
                    path=".wellmanifest/sub/nested",
                    repository="git@github.com:wellmanifest/example.git",
                    revision="main",
                    digest="md5:1234",
                ),
            )
            report = validate_standards_submodules(
                root,
                repository_id="wellmanifest/example",
                entries=bad,
                profile="full",
                auto_fetch_enabled=True,
            )
            codes = _codes(report)
            self.assertTrue({"WM-SUB-001", "WM-SUB-003", "WM-SUB-004"} <= codes, codes)

    def test_rejects_nested_recursion_and_dependency_cycles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / ".wellmanifest/a"
            nested.mkdir(parents=True)
            (nested / ".gitmodules").write_text('[submodule "x"]\n\tpath = x\n', encoding="utf-8")

            cyclic = (
                SubmodulePin(
                    standard="a",
                    path=".wellmanifest/a",
                    repository="wellmanifest/a",
                    revision=SHA_A,
                    dependencies=("b",),
                ),
                SubmodulePin(
                    standard="b",
                    path=".wellmanifest/b",
                    repository="wellmanifest/b",
                    revision=SHA_B,
                    dependencies=("a", "missing"),
                ),
            )
            report = validate_standards_submodules(
                root,
                repository_id="wellmanifest/example",
                entries=cyclic,
                profile="full",
            )
            codes = _codes(report)
            self.assertTrue({"WM-SUB-005", "WM-SUB-006"} <= codes, codes)

    def test_rejects_governance_and_gitlink_sha_digest_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entries = (
                SubmodulePin(
                    standard="wellmanifest/dsl",
                    path=".wellmanifest/dsl",
                    repository="wellmanifest/dsl",
                    revision=SHA_A,
                    digest=DIG_A,
                ),
            )
            report = validate_standards_submodules(
                root,
                repository_id="wellmanifest/example",
                entries=entries,
                profile="full",
                governance_lock_pins={"wellmanifest/dsl": (SHA_B, DIG_B)},
                gitlinks={".wellmanifest/dsl": SHA_C},
            )
            self.assertIn("WM-SUB-007", _codes(report))
            self.assertGreaterEqual(len(report["findings"]), 3)

    def test_parse_gitmodules_and_read_local_gitlinks_offline(self) -> None:
        parsed = parse_gitmodules_paths(
            '[submodule ".wellmanifest/dsl"]\n'
            '    path = .wellmanifest/dsl\n'
            '    url = https://github.com/wellmanifest/dsl\n'
        )
        self.assertEqual(parsed, [".wellmanifest/dsl"])

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
            subprocess.run(
                [
                    "git", "-C", str(repo), "update-index", "--add",
                    "--cacheinfo", f"160000,{SHA_A},.wellmanifest/dsl",
                ],
                check=True,
            )
            self.assertEqual(read_local_gitlinks(repo), {".wellmanifest/dsl": SHA_A})


if __name__ == "__main__":
    unittest.main()
