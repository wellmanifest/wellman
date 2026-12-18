"""Pull request delivery cycle metrics (new-project.delivery-cycle/v1).

`wellman delivery measure` splits the time from opening a pull request to its
merge into consecutive stages and names the stage that broke the budget.
`wellman delivery test-budget` runs a test command in CI and records whether it
fits the verification budget. Both only observe: they never approve, merge,
skip a check or delete a test.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

SCHEMA = "new-project.delivery-cycle/v1"
REPORT_SCHEMA = "wellman.delivery-cycle-report/v1"
RECEIPT_SCHEMA = "wellman.test-budget-receipt/v1"
STAGES = ("rework", "admission", "verification", "publication")
UNVERIFIED = "unverified"
POLICY_PATHS = (Path(".governance") / "delivery-cycle.json", Path("governance") / "delivery-cycle.json")
DEFAULT_POLICY: Dict[str, Any] = {
    "schema": SCHEMA,
    "targetSeconds": 300,
    "verificationContext": "onedev/local-verify",
    "stageBudgets": {"rework": 0, "admission": 60, "verification": 180, "publication": 60},
    "testBudget": {"seconds": 150, "enforcement": "report"},
}
TESTLESS_STEPS = (
    "testless scan",
    "testless duplicates --min-overlap 0.85",
    "testless planfiles --out .planfiles/",
)
REMEDIES = {
    "rework": "Run the repository gate on the merge with the current base before opening the pull request.",
    "admission": "Check the coordinator poll interval, API budget and paused admission of the CI queue.",
    "verification": "Reduce the suite with testless, run independent test files in parallel, then re-measure.",
    "publication": "Wake the independent Validator on the green status instead of waiting for its next sweep.",
    UNVERIFIED: "Merged without a green status: find out why CI did not finish first, or add a CI profile.",
}
_REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9._-]+$")
_QUERY = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
pullRequests(first:50,after:$after,states:[MERGED,OPEN],orderBy:{field:CREATED_AT,direction:DESC}){
pageInfo{hasNextPage endCursor} nodes{number state isDraft createdAt mergedAt
commits(last:1){nodes{commit{oid committedDate}}}}}}}"""


class DeliveryCycleError(ValueError):
    """The policy or the observed evidence cannot be used."""


def validate_policy(document: Any) -> List[str]:
    """Return policy violations; an empty list means the document is valid."""
    if not isinstance(document, dict):
        return ["policy must be a JSON object"]
    errors: List[str] = []
    unknown = set(document) - {"$schema"} - set(DEFAULT_POLICY)
    if unknown:
        errors.append(f"unknown fields: {sorted(unknown)}")
    if document.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA}")

    def seconds(value: Any, minimum: int) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and value >= minimum

    target = document.get("targetSeconds")
    if not seconds(target, 1):
        errors.append("targetSeconds must be a positive integer")
    context = document.get("verificationContext")
    if not isinstance(context, str) or not context.strip():
        errors.append("verificationContext must be a non-empty string")
    budgets = document.get("stageBudgets")
    if not isinstance(budgets, dict) or set(budgets) != set(STAGES) \
            or not all(seconds(value, 0) for value in budgets.values()):
        errors.append(f"stageBudgets must give non-negative integers for exactly {list(STAGES)}")
    elif seconds(target, 1) and sum(budgets.values()) > target:
        errors.append("stageBudgets must not add up to more than targetSeconds")
    tests = document.get("testBudget")
    if not isinstance(tests, dict) or set(tests) != {"seconds", "enforcement"} \
            or not seconds(tests.get("seconds"), 1) or tests.get("enforcement") not in ("report", "enforce"):
        errors.append("testBudget requires positive integer seconds and enforcement report or enforce")
    return errors


def read_policy(root: Path, explicit: Optional[Path] = None) -> Dict[str, Any]:
    """Return the adopted policy, or the default when none exists.

    A present but invalid policy is an error: silently measuring against
    another budget would hide the breach the file was written to expose.
    """
    candidates = [explicit] if explicit else [Path(root) / item for item in POLICY_PATHS]
    for path in candidates:
        if not explicit and not path.exists():
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise DeliveryCycleError(f"unreadable policy {path}: {error}") from error
        errors = validate_policy(document)
        if errors:
            raise DeliveryCycleError(f"invalid policy {path}: " + "; ".join(errors))
        return document
    return DEFAULT_POLICY


def _instant(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def split_stages(pull: Dict[str, Any], statuses: Iterable[Dict[str, Any]],
                 context: str, now: float) -> Dict[str, Any]:
    """Split one pull request into stages that add up to its total time.

    rework        opened -> last commit pushed, plus repeated verification of it
    admission     last commit -> first CI status for it
    verification  start of the passing run -> green status (includes CI queue)
    publication   green status -> merge
    """
    created = _instant(pull["createdAt"])
    merged = _instant(pull["mergedAt"]) if pull.get("mergedAt") else None
    end = max(created, merged if merged is not None else now)
    head = pull["commits"]["nodes"][0]["commit"]
    mine = sorted(((_instant(item["created_at"]), item["state"]) for item in statuses
                   if item.get("context") == context), key=lambda item: item[0])
    mine = [item for item in mine if item[0] <= end]
    # The run that let the pull request through is the last green one in time.
    green = next((at for at, state in reversed(mine) if state == "success"), None)
    if mine and mine[-1][1] != "success":
        green = None
    result: Dict[str, Any] = {
        "number": pull["number"], "state": pull["state"], "headSha": head["oid"],
        "totalSeconds": round(end - created), "stages": None, "waitingIn": None,
    }
    if merged is not None and green is None:
        result["dominantStage"] = UNVERIFIED
        return result
    pushed = min(max(created, _instant(head["committedDate"])), end)
    first = max(pushed, mine[0][0]) if mine else None
    starts = [at for at, state in mine if state == "pending" and (green is None or at <= green)]
    start = max(first, starts[-1]) if first is not None and starts else first
    stages = dict.fromkeys(STAGES, 0.0)
    stages["rework"] = pushed - created
    if first is None or start is None:
        stages["admission"], waiting = end - pushed, "admission"
    else:
        stages["admission"] = first - pushed
        stages["rework"] += start - first
        if green is None:
            waiting = "rework" if mine[-1][1] in ("failure", "error") else "verification"
            stages[waiting] += end - start
        else:
            done = max(start, green)
            stages["verification"], stages["publication"] = done - start, end - done
            waiting = "publication"
    result["stages"] = {name: round(value) for name, value in stages.items()}
    result["waitingIn"] = waiting if merged is None else None
    result["dominantStage"] = max(STAGES, key=lambda name: stages[name])
    return result


def _percentile(values: Sequence[float], share: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def summarize(repository: str, pulls: List[Dict[str, Any]], policy: Dict[str, Any]) -> Dict[str, Any]:
    """Aggregate pull requests of one repository against the policy."""
    target = policy["targetSeconds"]
    merged = [item for item in pulls if item["state"] == "MERGED"]
    late = [item for item in pulls if item["totalSeconds"] > target]
    causes = Counter(item["waitingIn"] or item["dominantStage"] for item in late)
    stages = {}
    for name in STAGES:
        values = [item["stages"][name] for item in merged if item["stages"]]
        p90 = _percentile(values, 0.9)
        stages[name] = {"p50": _percentile(values, 0.5), "p90": p90,
                        "budget": policy["stageBudgets"][name],
                        "withinBudget": p90 is None or p90 <= policy["stageBudgets"][name]}
    totals = [item["totalSeconds"] for item in merged]
    actions = [{"stage": name, "latePullRequests": count, "action": REMEDIES[name],
                "commands": list(TESTLESS_STEPS) if name == "verification" else []}
               for name, count in causes.most_common()]
    return {
        "repository": repository, "merged": len(merged), "open": len(pulls) - len(merged),
        "withinTarget": sum(value <= target for value in totals),
        "totalSeconds": {"p50": _percentile(totals, 0.5), "p90": _percentile(totals, 0.9)},
        "stages": stages, "late": len(late), "ok": not late, "improvements": actions,
        "latePullRequests": sorted(late, key=lambda item: -item["totalSeconds"])[:20],
    }


def _gh(arguments: Sequence[str]) -> Any:
    try:
        process = subprocess.run(["gh", "api", *arguments], check=False, capture_output=True,
                                 text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        raise DeliveryCycleError(f"GitHub could not be read: {error}") from error
    if process.returncode:
        raise DeliveryCycleError("GitHub could not be read: " + process.stderr.strip()[:300])
    return json.loads(process.stdout)


def measure(repository: str, policy: Dict[str, Any], *, days: int, limit: int,
            now: Optional[float] = None, api: Callable[[Sequence[str]], Any] = _gh) -> Dict[str, Any]:
    """Read the recent pull requests of OWNER/REPO and summarize them."""
    if not _REPOSITORY.match(repository):
        raise DeliveryCycleError(f"not an OWNER/REPO name: {repository}")
    now = time.time() if now is None else now
    since = now - timedelta(days=days).total_seconds()
    owner, name = repository.split("/", 1)
    pulls: List[Dict[str, Any]] = []
    after: Optional[str] = None
    complete = False
    while not complete and len(pulls) < limit:
        arguments = ["graphql", "-f", f"query={_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"]
        page = api(arguments + (["-f", f"after={after}"] if after else []))
        page = page["data"]["repository"]["pullRequests"]
        for pull in page["nodes"]:
            if _instant(pull["createdAt"]) < since:
                complete = True
                break
            if not pull["isDraft"] and pull["commits"]["nodes"]:
                pulls.append(pull)
        complete = complete or not page["pageInfo"]["hasNextPage"]
        after = page["pageInfo"]["endCursor"]
    truncated = not complete or len(pulls) > limit

    def observe(pull: Dict[str, Any]) -> Dict[str, Any]:
        sha = pull["commits"]["nodes"][0]["commit"]["oid"]
        statuses = api([f"repos/{repository}/commits/{sha}/statuses?per_page=100"])
        return split_stages(pull, statuses, policy["verificationContext"], now)

    with ThreadPoolExecutor(max_workers=8) as pool:
        measured = list(pool.map(observe, pulls[:limit]))
    summary = summarize(repository, measured, policy)
    summary["truncated"] = truncated
    return summary


def _origin_repository(root: Path) -> str:
    process = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"],
                             check=False, capture_output=True, text=True)
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", process.stdout.strip())
    if process.returncode or not match:
        raise DeliveryCycleError("origin is not a GitHub repository; pass --repository OWNER/REPO")
    return match.group(1)


def _write_json(path: Path, document: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _minutes(value: Optional[float]) -> str:
    return "-" if value is None else f"{value / 60:.1f}"


def _cmd_measure(args: argparse.Namespace) -> int:
    root = Path(args.root)
    try:
        policy = read_policy(root, Path(args.policy) if args.policy else None)
        names = args.repository or [_origin_repository(root)]
        rows = [measure(name, policy, days=args.days, limit=args.limit) for name in names]
    except DeliveryCycleError as error:
        print(f"wellman delivery: {error}", file=sys.stderr)
        return 2
    report = {"schema": REPORT_SCHEMA, "observedAt": datetime.now(timezone.utc).isoformat(),
              "days": args.days, "policy": policy, "ok": all(row["ok"] for row in rows),
              "repositories": rows}
    if args.output:
        _write_json(Path(args.output), report)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for row in rows:
            total = row["totalSeconds"]
            print(f"{row['repository']}: {row['withinTarget']}/{row['merged']} merged within "
                  f"{_minutes(policy['targetSeconds'])} min; p50 {_minutes(total['p50'])}, "
                  f"p90 {_minutes(total['p90'])}; {row['late']} late"
                  + (" (older pull requests not read)" if row["truncated"] else ""))
            for name in STAGES:
                stage = row["stages"][name]
                print(f"  {name:<13}p50 {_minutes(stage['p50']):>5}  p90 {_minutes(stage['p90']):>5}  "
                      f"budget {_minutes(stage['budget'])}{'' if stage['withinBudget'] else '  OVER'}")
            for item in row["improvements"]:
                print(f"  -> {item['stage']} ({item['latePullRequests']}): {item['action']}")
                for command in item["commands"]:
                    print(f"       {command}")
    return 1 if args.strict and not report["ok"] else 0


def read_junit(path: Path) -> Dict[str, Any]:
    """Return the test count and the slowest tests of a JUnit XML report."""
    try:
        cases = list(ElementTree.parse(path).getroot().iter("testcase"))
        timed = [(float(case.get("time") or 0), f"{case.get('classname', '')}::{case.get('name', '')}")
                 for case in cases]
    except (OSError, ValueError, ElementTree.ParseError) as error:
        raise DeliveryCycleError(f"unreadable JUnit report {path}: {error}") from error
    slowest = sorted(timed, reverse=True)[:10]
    return {"count": len(timed), "slowest": [{"test": name, "seconds": round(value, 3)}
                                              for value, name in slowest]}


def _cmd_test_budget(args: argparse.Namespace) -> int:
    command = args.command_line[1:] if args.command_line[:1] == ["--"] else args.command_line
    if not command:
        print("wellman delivery: pass the test command after --", file=sys.stderr)
        return 2
    try:
        policy = read_policy(Path(args.root), Path(args.policy) if args.policy else None)
    except DeliveryCycleError as error:
        print(f"wellman delivery: {error}", file=sys.stderr)
        return 2
    budget = args.budget or policy["testBudget"]["seconds"]
    enforce = args.enforce or policy["testBudget"]["enforcement"] == "enforce"
    started = time.monotonic()
    try:
        returncode = subprocess.run(command, cwd=args.root, check=False).returncode
    except OSError as error:
        print(f"wellman delivery: cannot run the test command: {error}", file=sys.stderr)
        return 127
    elapsed = time.monotonic() - started
    within = elapsed <= budget
    receipt: Dict[str, Any] = {
        "schema": RECEIPT_SCHEMA, "observedAt": datetime.now(timezone.utc).isoformat(),
        "command": command, "returncode": returncode, "seconds": round(elapsed, 3),
        "budgetSeconds": budget, "withinBudget": within, "enforced": enforce,
        "cpuCount": os.cpu_count(), "tests": None,
        "improvements": [] if within else [REMEDIES["verification"], *TESTLESS_STEPS],
    }
    problem = None
    if args.junit:
        try:
            receipt["tests"] = read_junit(Path(args.junit))
        except DeliveryCycleError as error:
            problem = str(error)
    if args.receipt:
        _write_json(Path(args.receipt), receipt)
    print(f"WELLMAN-TEST-BUDGET: {'ok' if within else 'OVER'} {elapsed:.1f}s of {budget}s",
          file=sys.stderr)
    if problem:
        print(f"wellman delivery: {problem}", file=sys.stderr)
    if not within:
        for item in (receipt["tests"] or {}).get("slowest", []):
            print(f"  {item['seconds']:>8.1f}s {item['test']}", file=sys.stderr)
        for line in receipt["improvements"]:
            print(f"  -> {line}", file=sys.stderr)
    # A failing suite stays a failing suite; the budget only adds a verdict.
    if returncode:
        return returncode if returncode > 0 else 128 - returncode
    return 1 if enforce and not within else 0


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def add_parser(subparsers: Any) -> None:
    """Register `wellman delivery measure` and `wellman delivery test-budget`."""
    parser = subparsers.add_parser("delivery", help="Measure the pull request cycle against its time budget")
    commands = parser.add_subparsers(dest="delivery_command", required=True)

    p_measure = commands.add_parser("measure", help="Split recent pull requests into stages and name the slow one")
    p_measure.add_argument("--root", "-r", default=".", help="Repository whose policy and origin are used")
    p_measure.add_argument("--repository", action="append", help="OWNER/REPO; repeatable (default: origin)")
    p_measure.add_argument("--policy", help="Explicit delivery-cycle policy file")
    p_measure.add_argument("--days", type=_positive, default=7, help="Age of the pull requests to read (default: 7)")
    p_measure.add_argument("--limit", type=_positive, default=100, help="Pull requests per repository (default: 100)")
    p_measure.add_argument("--output", help="Also write the JSON report to this file")
    p_measure.add_argument("--json", action="store_true", help="Output the report as JSON")
    p_measure.add_argument("--strict", action="store_true", help="Exit 1 when a pull request is over the target")
    p_measure.set_defaults(func=_cmd_measure)

    p_budget = commands.add_parser("test-budget", help="Run a test command and hold it to the test time budget")
    p_budget.add_argument("--root", "-r", default=".", help="Directory in which the command runs")
    p_budget.add_argument("--policy", help="Explicit delivery-cycle policy file")
    p_budget.add_argument("--budget", type=_positive, help="Seconds (default: testBudget.seconds of the policy)")
    p_budget.add_argument("--junit", help="JUnit XML written by the command; adds the slowest tests")
    p_budget.add_argument("--receipt", help="Write the measurement as JSON to this file")
    p_budget.add_argument("--enforce", action="store_true", help="Exit 1 when a passing command is over budget")
    p_budget.add_argument("command_line", nargs=argparse.REMAINDER, metavar="-- COMMAND", help="Test command")
    p_budget.set_defaults(func=_cmd_test_budget)
