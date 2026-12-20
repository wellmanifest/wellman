"""Tests for wellmanifest/cache project .cache enforcement."""

import json
import os

import pytest

from wellman.cache_pack_checker import check_cache
from wellman.runner import ConformanceRunner
from wellman.validator import StandardsValidator


def _valid():
    return {
        "schema": "wellmanifest.cache/v1",
        "project": "example/project",
        "entries": [
            {
                "pattern": "work/mini-pc-lab-*",
                "kind": "directory",
                "disposition": "temporary",
                "cleanup": "after-success",
                "reason": "Temporary build workspace",
            }
        ],
    }


def test_required_cache_missing_is_reported(tmp_path):
    findings = check_cache(tmp_path, required=True)
    assert [item.code for item in findings] == ["GOV-CACHE-001"]


def test_cache_is_validated_when_present(tmp_path):
    (tmp_path / ".cache").write_bytes((json.dumps(_valid()) + "\n").encode("utf-8"))
    assert check_cache(tmp_path, required=False) == []
    assert check_cache(tmp_path, required=True) == []


def test_invalid_cache_entries_are_rejected(tmp_path):
    document = _valid()
    document["entries"].append(dict(document["entries"][0]))
    document["entries"][0]["cleanup"] = "never"
    (tmp_path / ".cache").write_bytes((json.dumps(document) + "\n").encode("utf-8"))
    codes = {item.code for item in check_cache(tmp_path)}
    assert "GOV-CACHE-015" in codes  # duplicate
    assert "GOV-CACHE-019" in codes  # invalid cleanup for temporary


def test_runner_selected_cache_check_requires_file(tmp_path):
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/cache")
    assert [item.code for item in findings] == ["GOV-CACHE-001"]


def test_new_project_required_files_include_cache_contract(tmp_path):
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance/manifest.json").write_text(
        json.dumps({"standard": {"id": "wellmanifest/new-project", "version": "0.20.178"},
                    "requiredFiles": ["README.md", ".cache"]}),
        encoding="utf-8",
    )
    findings = StandardsValidator(tmp_path).validate_adoption_manifest()
    paths = {item.path for item in findings if item.code == "GOV-BOOT-001"}
    assert paths == {"README.md", ".cache"}



@pytest.mark.parametrize(("field", "value"), [
    ("kind", []),
    ("disposition", {}),
    ("cleanup", []),
    ("pattern", "C:/work"),
    ("pattern", "work/./item"),
    ("pattern", "work/\x00item"),
    ("pattern", "work/cache**"),
    ("reason", "first\rsecond"),
    ("reason", "first\nsecond"),
])
def test_malformed_entries_return_findings(tmp_path, field, value):
    document = _valid()
    document["entries"][0][field] = value
    (tmp_path / ".cache").write_bytes((json.dumps(document) + "\n").encode("utf-8"))
    assert check_cache(tmp_path)


@pytest.mark.parametrize("project", ["user@host", "project|owner", "non-ascii-ą", "valid\n"])
def test_noncanonical_project_returns_findings(tmp_path, project):
    document = _valid()
    document["project"] = project
    (tmp_path / ".cache").write_bytes((json.dumps(document) + "\n").encode("utf-8"))
    assert [item.code for item in check_cache(tmp_path)] == ["GOV-CACHE-005"]


def test_invalid_cache_bytes_return_findings(tmp_path):
    raw = (json.dumps(_valid(), indent=2) + "\n").encode("utf-8")
    cases = (
        b'{"schema":"\xff"}\n',
        raw.replace(b"\n", b"\r\n"),
        b'{"schema":"wrong","schema":"wellmanifest.cache/v1","entries":[]}\n',
        b"\xef\xbb\xbf" + raw,
    )
    for body in cases:
        (tmp_path / ".cache").write_bytes(body)
        assert [item.code for item in check_cache(tmp_path)] == ["GOV-CACHE-002"]


def test_dangling_optional_cache_declaration_is_rejected(tmp_path):
    try:
        (tmp_path / ".cache").symlink_to(tmp_path / "missing")
    except (NotImplementedError, OSError):
        pytest.skip("platform does not allow symlinks")
    assert [item.code for item in check_cache(tmp_path, required=False)] == ["GOV-CACHE-001"]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires FIFO support")
def test_cache_replaced_with_fifo_is_rejected_without_reading(tmp_path, monkeypatch):
    path = tmp_path / ".cache"
    path.write_text(json.dumps(_valid()) + "\n", encoding="utf-8")
    original_open = os.open

    def swap(path_to_open, flags, *args, **kwargs):
        if path_to_open == path:
            assert flags & os.O_NONBLOCK
            path.unlink()
            os.mkfifo(path)
        return original_open(path_to_open, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", swap)
    findings = check_cache(tmp_path)
    assert [item.code for item in findings] == ["GOV-CACHE-002"]
