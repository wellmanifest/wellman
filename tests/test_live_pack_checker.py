"""Offline Live routing, public data boundaries and four feedback outcomes."""

from __future__ import annotations

import hashlib
from importlib.resources import files
import json
from pathlib import Path

import pytest

from wellman.registry import get_standard
from wellman.runner import ConformanceRunner


def _write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _live_codes(root):
    return [f.code for f in ConformanceRunner(root).run_standard("wellmanifest/live")]


def test_live_registration_and_explicit_requirement(tmp_path):
    from wellman.applicability import CAPABILITIES

    pack = get_standard("live")
    assert pack is not None and pack.id == "wellmanifest/live"
    assert pack.minimum_level == "S1" and pack.execution_model == "local-conformance"
    assert pack.requires == ["wellmanifest/logs", "wellmanifest/docs"]
    assert "public diagnostic challenge" in pack.owns
    assert pack.schemas == ["models/live.schema.json", "models/challenge.schema.json"]
    assert CAPABILITIES["live"] == "quality:diagnostic-catalog"
    catalog = json.loads(files("wellman.schemas").joinpath("standard-packs.json").read_text())
    row, = (r for r in catalog["packs"] if r["id"] == pack.id)
    assert row["owns"] == pack.owns and row["excludes"] == pack.excludes
    assert _live_codes(tmp_path) == ["GOV-LIVE-MISSING"]


def test_unrelated_cases_and_consumers_do_not_require_a_catalog(tmp_path):
    _write(tmp_path / "models/cases.json", [])
    _write(tmp_path / "models/challenge.v1.json", [])
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["wellmanifest-live"]\n')
    assert not [f for f in ConformanceRunner(tmp_path).run_all() if f.code.startswith("GOV-LIVE")]


def test_live_rejects_untrusted_schema_without_loading_target(tmp_path):
    _write(tmp_path / "models/live.schema.json", {"$ref": "https://private.invalid/should_not_fetch"})
    script = tmp_path / "operations/check.py"
    script.parent.mkdir()
    script.write_text('raise RuntimeError("untrusted target executed")')
    findings = ConformanceRunner(tmp_path).run_all()
    assert [f.code for f in findings if f.code.startswith("GOV-LIVE")] == ["GOV-LIVE-SCHEMA-PIN"]
    assert "private.invalid" not in repr(findings)


def test_live_checker_matches_pinned_upstream():
    path = files("wellman._bundled").joinpath("live_check.py")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "ef5b4b78d906312ef6aed9a15ab0c92f59c0c9b516d876b492dcaa4dd5905e5a"
    )


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    # Exercise the real protocol with a tiny test-only vocabulary. Pin these
    # bytes in this process only. No dependency on a sibling Live checkout.
    from wellman import live_pack_checker
    from wellman._bundled import live_check as live

    code = "LIVE-CONTRACT-001"
    schema = tmp_path / "models/live.schema.json"
    _write(schema, {
        "$id": "https://wellmanifest.dev/schemas/live/record/v1",
        "$defs": {"signal": {"enum": ["drift", "timeout"]}},
        "type": "object",
        "x-live-taxonomy": {signal: {
            "code": code, "category": "contract", "severity": "error",
            "summary": "Check the declared contract.", "action": "Compare the two revisions.",
            "cause": "policy", "check": "verify",
        } for signal in ("drift", "timeout")},
    })
    monkeypatch.setattr(live_pack_checker, "SCHEMA_SHA256", hashlib.sha256(schema.read_bytes()).hexdigest())
    question_schema = tmp_path / "models/challenge.schema.json"
    _write(question_schema, {"type": "object"})
    questions = {"cases": [{"id": "sample", "expected": "drift"}], "version": 1}
    _write(tmp_path / "models/challenge.v1.json", questions)
    monkeypatch.setattr(live_pack_checker, "CHALLENGE_SCHEMA_SHA256",
                        hashlib.sha256(question_schema.read_bytes()).hexdigest(), raising=False)
    monkeypatch.setattr(live_pack_checker, "CHALLENGE_SUITE_SHA256", live.digest(questions), raising=False)
    errors = tmp_path / "errors"
    _write(errors / "catalog.v1.json", {
        "schema": "wellmanifest.logs/adopter-error-catalog/v1",
        "namespace": "LIVE", "contractSha256": live.LOGS_SHA256,
        "errorsDirectory": "runbooks", "diagnosticCodes": [code],
    })
    (errors / "README.md").write_text(f"[Record](runbooks/{code}.md)\n")
    (errors / "runbooks").mkdir()
    rule = {"code": code, "schema": "wellmanifest.logs/error/v1", "title": "Invalid contract"}
    for field in ("causes", "remediation", "verification", "doNot", "relatedEventTypes"):
        rule[field] = ["Check the published schema."]
    fence = chr(96) * 3
    book = f"# {code}: Invalid contract\n\n## Error DSL\n\n{fence}log-error-dsl\n{json.dumps(rule)}\n{fence}\n"
    for section in ("Situation", "Meaning", "Safe resolution", "Verification", "Do not", "Related events"):
        book += f"\n## {section}\n\nCheck the published schema.\n"
    (errors / "runbooks" / (code + ".md")).write_text(book)
    checker = live.Catalog(tmp_path)
    rows = []
    for i, (verdict, reason) in enumerate(live.REASONS.items(), start=1):
        row = checker.initial(
            origin="synthetic", source="welllint", signal="drift", observed_at_us=1234,
            evidence_sha256="1" * 64, signature=str(i) * 64,
        )
        tid = f"PLF-{i:03}"
        ticket = {"id": tid, "link": "planfile://ticket/" + tid, "state": "done"}
        review = {"verdict": verdict, "reason": reason, "reviewer": "pilot",
                  "corrected_signal": "timeout" if verdict == "corrected" else None,
                  "evidence_sha256": "2" * 64}
        rows.extend([row, checker.revise(row, ticket=ticket, review=review)])
    _write(tmp_path / "models/cases.json", rows)
    return rows


def test_catalog_is_accepted_offline_and_runbook_is_bound(tmp_path, catalog):
    assert _live_codes(tmp_path) == []
    book = tmp_path / "errors/runbooks/LIVE-CONTRACT-001.md"
    book.write_text(book.read_text() + "\n")
    assert _live_codes(tmp_path) == ["GOV-LIVE-RUNBOOK"]


@pytest.mark.parametrize(("key", "invalid", "expected"), [
    ("origin", "private", "GOV-LIVE-PRIVATE"),
    ("previous_sha256", "9" * 64, "GOV-LIVE-CHAIN"),
    ("card", "live://case/untrusted", "GOV-LIVE-CARD"),
    ("ticket", {"id": "PLF-001", "link": "planfile://ticket/PLF-002"}, "GOV-LIVE-TICKET"),
])
def test_bad_public_record(tmp_path, catalog, key, invalid, expected):
    catalog[1][key] = invalid
    _write(tmp_path / "models/cases.json", catalog)
    assert _live_codes(tmp_path) == [expected]


def test_catalog_requires_all_links_and_review_outcomes(tmp_path, catalog):
    path = tmp_path / "models/cases.json"
    _write(path, catalog[:-2])
    assert _live_codes(tmp_path) == ["GOV-LIVE-REVIEW-001"]
    _write(path, catalog[:-1])
    assert "GOV-LIVE-LINKS-001" in _live_codes(tmp_path)


@pytest.mark.parametrize("relative", [
    "models", "models/live.schema.json", "models/cases.json",
    "models/challenge.schema.json", "models/challenge.v1.json",
    "errors", "errors/runbooks", "errors/runbooks/LIVE-CONTRACT-001.md",
])
def test_live_paths_must_be_local(tmp_path, catalog, relative):
    path = tmp_path / relative
    other = tmp_path / "outside"
    path.rename(other)
    path.symlink_to(other, target_is_directory=other.is_dir())
    assert _live_codes(tmp_path) == ["GOV-LIVE-PATH"]


def test_malformed_data_never_echoes_a_value(tmp_path, catalog):
    path = tmp_path / "models/cases.json"
    for raw in (b'{"private_example":1,"private_example":2}', b'["private_example"]',
                b'["private_example",', b"x" * (8 * 1024 * 1024 + 1)):
        path.write_bytes(raw)
        findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/live")
        assert findings and all(f.code.startswith("GOV-LIVE-") and f.severity == "ERROR" for f in findings)
        assert "private_example" not in repr(findings)

def test_auto_discovery_survives_accidental_schema_removal(tmp_path, catalog):
    (tmp_path / "models/live.schema.json").unlink()
    codes = {f.code for f in ConformanceRunner(tmp_path).run_all()}
    assert "GOV-LIVE-MISSING" in codes


@pytest.mark.parametrize("names", [
    ["challenge.schema.json"], ["challenge.v1.json"], ["challenge.schema.json", "challenge.v1.json"],
])
def test_challenge_is_required_even_after_removal(tmp_path, catalog, names):
    for name in names:
        (tmp_path / "models" / name).unlink()
    findings = [f for f in ConformanceRunner(tmp_path).run_all() if f.code.startswith("GOV-LIVE")]
    assert [(f.code, f.path) for f in findings] == [("GOV-LIVE-CHALLENGE-MISSING", "models/" + names[0])]


@pytest.mark.parametrize(("name", "raw", "code"), [
    ("challenge.schema.json", b'{"$ref":"https://private.invalid/x"}', "CHALLENGE-SCHEMA"),
    ("challenge.v1.json", b'{"cases":[{"id":"sample","expected":"private.invalid"}],"version":1}',
     "CHALLENGE-DIGEST"),
    ("challenge.v1.json", b'{"private.invalid":1,"private.invalid":2}', "DUPLICATE-KEY"),
    ("challenge.v1.json", b'["private.invalid",', "JSON"),
    ("challenge.v1.json", b"x" * (8 * 1024 * 1024 + 1), "SIZE"),
])
def test_challenge_pins_fail_closed_and_redact_input(tmp_path, catalog, name, raw, code):
    (tmp_path / "models" / name).write_bytes(raw)
    findings = ConformanceRunner(tmp_path).run_standard("wellmanifest/live")
    assert [(f.code, f.path) for f in findings] == [("GOV-LIVE-" + code, "models/" + name)]
    assert "private.invalid" not in repr(findings)


def test_challenge_uses_canonical_data_and_ignores_target_code(tmp_path, catalog):
    path = tmp_path / "models/challenge.v1.json"
    path.write_text(json.dumps(json.loads(path.read_bytes()), indent=2, sort_keys=True))
    script = tmp_path / "operations/challenge.py"
    script.parent.mkdir()
    script.write_text('raise RuntimeError("untrusted implementation")')
    assert _live_codes(tmp_path) == []
