"""Unit tests for offline pinned .wellmanifest submodule topology validation (wm-submodule-01)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from wellman.runner import ConformanceRunner
from wellman.standards_submodules import (
    SubmodulePin,
    check_standards_submodules,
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

    def test_missing_digest_is_refused_when_governance_names_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = validate_standards_submodules(
                Path(tmp),
                repository_id="wellmanifest/example",
                entries=(SubmodulePin("wellmanifest/dsl", ".wellmanifest/dsl", "wellmanifest/dsl", SHA_A),),
                profile="full",
                governance_lock_pins={"wellmanifest/dsl": (SHA_A, DIG_A)},
            )
            self.assertEqual({"WM-SUB-007"}, _codes(report))


class RepositoryCheckTests(unittest.TestCase):
    """The check reads the real Git index, .gitmodules, locks and workflows."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self._git("init", "-q")
        self._git("remote", "add", "origin", "https://github.com/wellmanifest/example.git")

    def _git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *args], check=True)

    def _write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self._git("add", name)

    def _pin(self, name: str = "dsl", url: str = "https://github.com/wellmanifest/dsl.git", sha: str = SHA_A) -> None:
        self._write(".gitmodules", f'[submodule "{name}"]\n\tpath = .wellmanifest/{name}\n\turl = {url}\n')
        self._git("update-index", "--add", "--cacheinfo", f"160000,{sha},.wellmanifest/{name}")

    def _found(self) -> set[str]:
        return {finding.code for finding in check_standards_submodules(self.root)}

    def test_repository_without_pinned_standards_has_no_findings(self) -> None:
        self._write(".github/workflows/ci.yml", "on: pull_request\nsubmodules: recursive\n")
        self.assertEqual(set(), self._found())

    def test_pin_that_matches_the_lock_passes(self) -> None:
        lock = {"dependency": {"sourceRepository": "wellmanifest/dsl", "sourceRevision": SHA_A}}
        self._write(".governance/dsl.lock.json", json.dumps(lock))
        for url in ("https://github.com/wellmanifest/dsl.git", "git@github.com:wellmanifest/dsl.git", "../dsl.git"):
            with self.subTest(url=url):
                self._pin(url=url)
                self.assertEqual(set(), self._found())

    def test_wellman_check_refuses_a_pin_that_differs_from_the_lock(self) -> None:
        lock = {"dependency": {"sourceRepository": "wellmanifest/dsl", "sourceRevision": SHA_B}}
        self._write(".governance/dsl.lock.json", json.dumps(lock))
        self._pin()
        self.assertIn("WM-SUB-007", {finding.code for finding in ConformanceRunner(self.root).run_all()})

    def test_other_owner_or_name_is_refused(self) -> None:
        for url in ("https://github.com/someone/dsl", "https://github.com/wellmanifest/scope", "file:///tmp/dsl"):
            with self.subTest(url=url):
                self._pin(url=url)
                self.assertEqual({"WM-SUB-003"}, self._found())

    def test_self_submodule_and_deeper_path_are_refused(self) -> None:
        self._pin(name="example", url="https://github.com/wellmanifest/example")
        self.assertEqual({"WM-SUB-004"}, self._found())
        self._pin(name="deep/dsl")
        self.assertIn("WM-SUB-003", self._found())

    def test_gitlink_and_gitmodules_must_agree(self) -> None:
        self._git("update-index", "--add", "--cacheinfo", f"160000,{SHA_A},.wellmanifest/dsl")
        self.assertEqual({"WM-SUB-003"}, self._found())
        self._pin()
        self._git("update-index", "--force-remove", ".wellmanifest/dsl")
        self.assertEqual({"WM-SUB-007"}, self._found())

    def test_nested_submodules_are_refused(self) -> None:
        self._pin()
        nested = self.root / ".wellmanifest" / "dsl"
        nested.mkdir(parents=True)
        (nested / ".gitmodules").write_text("", encoding="utf-8")
        self.assertEqual({"WM-SUB-005"}, self._found())

    def test_pull_request_workflow_must_not_fetch_submodules(self) -> None:
        self._pin()
        for body in ("submodules: true", "submodules: 'recursive'", "run: git submodule update --init"):
            with self.subTest(body=body):
                self._write(".github/workflows/ci.yml", f"on: [pull_request]\n{body}\n")
                self.assertEqual({"WM-SUB-001"}, self._found())
        self._write(".github/workflows/ci.yml", "on: [pull_request]\nsubmodules: false\n")
        self.assertEqual(set(), self._found())

    def test_unreadable_lock_is_an_error(self) -> None:
        self._pin()
        self._write(".governance/dsl.lock.json", "{")
        self.assertEqual({"WM-SUB-000"}, self._found())


if __name__ == "__main__":
    unittest.main()
