"""Report known causes of errors that should be fixed before new work starts.

The benefit package owns the rules. Wellman only translates its result: a
requirement that the environment breaks is an error, everything else is a
warning. The result depends on this host, so it is not part of the repeatable
standard checks that CI runs.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from wellman.validator import Finding

CODE = "GOV-BENEFIT-001"
UNCHECKED_CODE = "GOV-BENEFIT-002"


def _unchecked(reason: str) -> Finding:
    return Finding(
        code=UNCHECKED_CODE,
        message=f"Known causes of errors were not fully checked: {reason}.",
        severity="INFO",
        remediation="Install benefit 0.2.0 or newer on Python 3.11+ and create the project's .venv.",
    )


def check_known_causes(root: Path) -> List[Finding]:
    """Findings of `benefit check`; missing evidence is reported and never fails."""
    try:
        from benefit.check import check_project
    except ImportError:
        return [_unchecked("benefit 0.2.0 or newer is not installed")]
    try:
        result = check_project(Path(root))
    except Exception as error:  # An advisory tool must not break the standards check.
        return [_unchecked(f"benefit stopped with {type(error).__name__}")]
    findings = [
        Finding(
            code=CODE,
            message=f"{item.code}: {item.message}.",
            severity="ERROR" if item.level == "must" else "WARNING",
            path="pyproject.toml",
            remediation=item.fix,
        )
        for item in result.findings
    ]
    if result.skipped:
        findings.append(_unchecked("; ".join(result.skipped)))
    return findings
