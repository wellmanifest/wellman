"""Delivery cycle stages, policy validation and the CI test budget."""
import json
import sys
from datetime import datetime, timezone

import pytest

from wellman import delivery_cycle as dc
from wellman.cli import main

CONTEXT = "onedev/local-verify"
T0 = 1_797_000_000


def at(seconds):
    return datetime.fromtimestamp(T0 + seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pull(number=1, pushed=-30, merged=None):
    return {"number": number, "state": "OPEN" if merged is None else "MERGED", "isDraft": False,
            "createdAt": at(0), "mergedAt": None if merged is None else at(merged),
            "commits": {"nodes": [{"commit": {"oid": f"{number:040x}", "committedDate": at(pushed)}}]}}


def status(seconds, state, context=CONTEXT):
    return {"created_at": at(seconds), "state": state, "context": context}


def split(item, statuses, now=1000):
    return dc.split_stages(item, statuses, CONTEXT, T0 + now)


def test_stages_add_up_to_the_total_time():
    result = split(pull(merged=400), [status(340, "success"), status(40, "pending")])
    assert result["stages"] == {"rework": 0, "admission": 40, "verification": 300, "publication": 60}
    assert sum(result["stages"].values()) == result["totalSeconds"] == 400
    assert result["dominantStage"] == "verification"


def test_new_commit_and_failed_run_count_as_rework():
    result = split(pull(pushed=100, merged=700), [
        status(120, "pending"), status(200, "failure"), status(500, "pending"), status(600, "success")])
    assert result["stages"] == {"rework": 480, "admission": 20, "verification": 100, "publication": 100}
    assert result["dominantStage"] == "rework"


def test_merge_without_a_green_status_is_unverified():
    for statuses in ([], [status(10, "pending"), status(20, "failure")],
                     [status(10, "pending"), status(900, "success")],
                     [status(10, "success", "another/check")]):
        result = split(pull(merged=600), statuses)
        assert (result["dominantStage"], result["stages"]) == (dc.UNVERIFIED, None)


@pytest.mark.parametrize("statuses, stage", [
    ([], "admission"),
    ([status(10, "pending")], "verification"),
    ([status(10, "pending"), status(20, "failure")], "rework"),
    ([status(10, "pending"), status(20, "success")], "publication"),
    ([status(10, "pending"), status(20, "success"), status(30, "pending")], "verification"),
])
def test_open_pull_request_names_the_stage_it_waits_in(statuses, stage):
    result = split(pull(), statuses)
    assert result["waitingIn"] == stage
    assert sum(result["stages"].values()) == result["totalSeconds"] == 1000


def fake_api(pulls, statuses):
    def api(arguments):
        if arguments[0] == "graphql":
            return {"data": {"repository": {"pullRequests": {
                "nodes": pulls, "pageInfo": {"hasNextPage": False, "endCursor": None}}}}}
        return statuses
    return api


def test_measure_recommends_testless_only_for_slow_verification():
    slow = dc.measure("o/r", dc.DEFAULT_POLICY, days=1, limit=10, now=T0 + 900, api=fake_api(
        [pull(1, merged=600)], [status(10, "pending"), status(590, "success")]))
    assert not slow["ok"] and slow["withinTarget"] == 0
    assert slow["improvements"][0]["stage"] == "verification"
    assert "testless scan" in slow["improvements"][0]["commands"]

    waiting = dc.measure("o/r", dc.DEFAULT_POLICY, days=1, limit=10, now=T0 + 900, api=fake_api(
        [pull(1, merged=600)], [status(10, "pending"), status(20, "success")]))
    assert waiting["improvements"][0]["stage"] == "publication"
    assert waiting["improvements"][0]["commands"] == []


def test_measure_skips_old_pull_requests_and_reports_truncation():
    api = fake_api([pull(2, merged=100), pull(1, merged=100)], [status(10, "pending"), status(20, "success")])
    assert dc.measure("o/r", dc.DEFAULT_POLICY, days=1, limit=1, now=T0 + 900, api=api)["truncated"]
    late = dc.measure("o/r", dc.DEFAULT_POLICY, days=1, limit=9, now=T0 + 10 * 86400, api=api)
    assert (late["merged"], late["truncated"], late["ok"]) == (0, False, True)
    with pytest.raises(dc.DeliveryCycleError):
        dc.measure("not-a-repository", dc.DEFAULT_POLICY, days=1, limit=1, api=api)


def test_policy_defaults_adoption_and_refusals(tmp_path):
    assert dc.validate_policy(dc.DEFAULT_POLICY) == []
    assert dc.read_policy(tmp_path) is dc.DEFAULT_POLICY
    path = tmp_path / ".governance" / "delivery-cycle.json"
    path.parent.mkdir()
    path.write_text(json.dumps({**dc.DEFAULT_POLICY, "targetSeconds": 600}))
    assert dc.read_policy(tmp_path)["targetSeconds"] == 600
    for change in ({"targetSeconds": 60}, {"extra": 1}, {"stageBudgets": {"rework": 1}},
                   {"testBudget": {"seconds": 0, "enforcement": "report"}}, {"targetSeconds": True}):
        path.write_text(json.dumps({**dc.DEFAULT_POLICY, **change}))
        with pytest.raises(dc.DeliveryCycleError):
            dc.read_policy(tmp_path)


def run_budget(tmp_path, code, *options):
    receipt = tmp_path / "receipt.json"
    rc = main(["delivery", "test-budget", "--root", str(tmp_path), "--receipt", str(receipt), *options,
               "--", sys.executable, "-c", code])
    return rc, json.loads(receipt.read_text())


def test_budget_passes_the_command_result_through(tmp_path):
    rc, receipt = run_budget(tmp_path, "pass")
    assert (rc, receipt["withinBudget"], receipt["improvements"]) == (0, True, [])
    rc, receipt = run_budget(tmp_path, "raise SystemExit(7)", "--enforce")
    assert (rc, receipt["returncode"]) == (7, 7)


def test_over_budget_reports_by_default_and_fails_when_enforced(tmp_path, capsys):
    (tmp_path / "junit.xml").write_text(
        '<testsuites><testsuite><testcase classname="a" name="slow" time="1.5"/>'
        '<testcase classname="a" name="fast" time="0.1"/></testsuite></testsuites>')
    options = ("--budget", "1", "--junit", str(tmp_path / "junit.xml"))
    rc, receipt = run_budget(tmp_path, "import time; time.sleep(1.2)", *options)
    assert (rc, receipt["withinBudget"]) == (0, False)
    assert receipt["tests"]["count"] == 2 and receipt["tests"]["slowest"][0]["test"] == "a::slow"
    assert "testless scan" in capsys.readouterr().err
    rc, _ = run_budget(tmp_path, "import time; time.sleep(1.2)", "--enforce", *options)
    assert rc == 1


def test_budget_requires_a_command(tmp_path):
    assert main(["delivery", "test-budget", "--root", str(tmp_path)]) == 2
