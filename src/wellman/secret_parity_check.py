"""Local secret-scan parity with the independent Validator App scanner.

The independent Validator App (`subactor/validator-agent`) rejects a push
whose diff carries a secret.  When the repository's own scan uses different
patterns, the author learns about that rejection only after the push, often
on a change that looks benign, for example a keyword argument named
`token=`.  This rule compares the repository's local secret scanner with the
Validator's own scanner and reports every disagreement in both directions.

The Validator's patterns are read from the installed Validator App and never
copied into this repository: the secret-marker vocabulary is extracted from
the live `unsafe_change_reasons` code object and the benign keyword-argument
exemptions from the live `_python_secret_text` code object.  A missing or
unrecognised Validator App is reported as unverified parity and never as a
pass.

The comparison probes the mechanisms the Validator implements.  Assignment
markers are compared on a literal secret, a placeholder value, a keyword
argument with a literal secret and a keyword argument with a resolved
reference.  A marker without an assignment form is compared on the literal
secret only, because the Validator's private-key path has no inert-value
vocabulary to compare a placeholder against.
"""
from __future__ import annotations

import importlib
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from wellman.validator import Finding

BLIND_SPOT_CODE = "GOV-SECRET-PATTERN-001"
OVER_BLOCKING_CODE = "GOV-SECRET-PATTERN-002"
UNVERIFIED_CODE = "GOV-SECRET-PATTERN-003"

LOCAL_SCANNER_PATHS = (
    Path(".governance") / "governance_check.py",
    Path("scripts") / "governance_check.py",
)
VALIDATOR_MODULE = "validator_agent.contract"
VALIDATOR_MARKER_FUNCTION = "unsafe_change_reasons"
VALIDATOR_KEYWORD_FUNCTION = "_python_secret_text"

PROBE_SECRET_VALUE = "synthetic-probe-value-0001"
PROBE_PLACEHOLDER_VALUE = "placeholder_value"
PROBE_REFERENCE_VALUE = "resolved_value"
PROBE_CONFIGURATION_FILE = "config.yaml"
PROBE_SOURCE_FILE = "svc.py"

_MARKER_ELEMENT = re.compile(r"^[a-z][a-z0-9_]*=?$")


class Probe:
    """One shared input both scanners are asked to classify."""

    __slots__ = ("identifier", "filename", "content")

    def __init__(self, identifier: str, filename: str, content: str) -> None:
        self.identifier = identifier
        self.filename = filename
        self.content = content


def validator_markers(module: Any) -> Optional[Tuple[str, ...]]:
    """Extract the live secret-marker vocabulary from the Validator App scanner."""
    function = getattr(module, VALIDATOR_MARKER_FUNCTION, None)
    code = getattr(function, "__code__", None)
    if code is None:
        return None
    for constant in code.co_consts:
        if not isinstance(constant, tuple) or len(constant) < 2:
            continue
        if not all(isinstance(item, str) and _MARKER_ELEMENT.match(item) for item in constant):
            continue
        if any(item.endswith("=") for item in constant):
            return tuple(constant)
    return None


def validator_keyword_exemptions(module: Any) -> Optional[FrozenSet[str]]:
    """Extract the live benign keyword-argument exemptions of the Validator scanner."""
    function = getattr(module, VALIDATOR_KEYWORD_FUNCTION, None)
    code = getattr(function, "__code__", None)
    if code is None:
        return None
    for constant in code.co_consts:
        if (isinstance(constant, frozenset) and len(constant) >= 2
                and all(isinstance(item, str) for item in constant)):
            return frozenset(constant)
    return None


def _load_module(path: Path, name: str) -> Optional[Any]:
    """Import one local module without leaving bytecode inside the repository."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        sys.modules[name] = module
        spec.loader.exec_module(module)
    except Exception:
        return None
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(name, None)
    return module


def local_scanner(root: Path) -> Optional[Any]:
    """Load the repository's own managed secret scanner."""
    for relative in LOCAL_SCANNER_PATHS:
        path = root / relative
        if path.is_symlink() or not path.is_file():
            continue
        module = _load_module(path, "wellman_local_secret_scanner")
        if module is not None and hasattr(module, "probable_secret_fields"):
            return module
    return None


def validator_scanner() -> Optional[Any]:
    """Load the installed independent Validator App scanner."""
    try:
        return importlib.import_module(VALIDATOR_MODULE)
    except Exception:
        return None


def _added_file_patch(path: str, content: str) -> str:
    """Render one added file as the unified diff the Validator scanner reads."""
    lines = content.rstrip("\n").split("\n")
    body = "".join(f"+{line}\n" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\n"
        "new file mode 100644\n"
        "index 0000000000000000000000000000000000000000..1111111111111111111111111111111111111111\n"
        "--- /dev/null\n"
        f"+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n"
        f"{body}"
    )


def _validator_detects(module: Any, probe: Probe) -> bool:
    """Report whether the Validator App scanner rejects the probe."""
    reasons = module.unsafe_change_reasons(
        [probe.filename], _added_file_patch(probe.filename, probe.content)
    )
    return any("secret" in str(reason).lower() for reason in reasons)


def probe_documents(
    markers: Tuple[str, ...], exemptions: FrozenSet[str]
) -> List[Probe]:
    """Build the shared probe corpus from the live Validator vocabulary."""
    probes: List[Probe] = []
    for marker in markers:
        name = marker[:-1] if marker.endswith("=") else marker
        probes.append(Probe(
            f"{name}/secret-literal", PROBE_CONFIGURATION_FILE,
            f"{name}={PROBE_SECRET_VALUE}\n",
        ))
        probes.append(Probe(
            f"{name}/keyword-literal", PROBE_SOURCE_FILE,
            f'client = Client({name}="{PROBE_SECRET_VALUE}")\n',
        ))
        if marker.endswith("="):
            probes.append(Probe(
                f"{name}/placeholder", PROBE_CONFIGURATION_FILE,
                f"{name}={PROBE_PLACEHOLDER_VALUE}\n",
            ))
        if name in exemptions:
            probes.append(Probe(
                f"{name}/keyword-reference", PROBE_SOURCE_FILE,
                f"client = Client({name}={PROBE_REFERENCE_VALUE})\n",
            ))
    return probes


def check_validator_secret_parity(root: Path) -> List[Finding]:
    """Compare the local secret scan with the independent Validator App scanner."""
    local = local_scanner(root)
    if local is None:
        # The repository declares no local managed secret scan to compare.
        return []
    scanner_path = next(
        (relative for relative in LOCAL_SCANNER_PATHS if (root / relative).is_file()),
        LOCAL_SCANNER_PATHS[0],
    )
    validator = validator_scanner()
    if validator is None:
        return [Finding(
            code=UNVERIFIED_CODE,
            message=(
                "The independent Validator App scanner is not installed, so the local "
                "secret-pattern parity is unverified."
            ),
            severity="WARNING",
            path=scanner_path.as_posix(),
            remediation=(
                "Install the Validator App (subactor/validator-agent) or run this check on a "
                "host that provides it; an unverified parity is never a pass."
            ),
        )]
    markers = validator_markers(validator)
    exemptions = validator_keyword_exemptions(validator)
    if markers is None or exemptions is None:
        return [Finding(
            code=UNVERIFIED_CODE,
            message=(
                "The installed Validator App scanner does not expose the expected secret-marker "
                "contract, so the local secret-pattern parity is unverified."
            ),
            severity="WARNING",
            path=scanner_path.as_posix(),
            remediation=(
                "Compare the local scanner with the installed Validator App manually, or update "
                "this rule together with the Validator App contract."
            ),
        )]
    findings: List[Finding] = []
    for probe in probe_documents(markers, exemptions):
        try:
            local_detected = bool(local.probable_secret_fields(probe.content, probe.filename))
        except Exception:
            return findings + [Finding(
                code=UNVERIFIED_CODE,
                message=(
                    "The local managed secret scanner could not classify the parity probes, "
                    "so the local secret-pattern parity is unverified."
                ),
                severity="WARNING",
                path=scanner_path.as_posix(),
                remediation="Restore the managed governance checker and re-run this check.",
            )]
        validator_detected = _validator_detects(validator, probe)
        if local_detected == validator_detected:
            continue
        if validator_detected:
            findings.append(Finding(
                code=BLIND_SPOT_CODE,
                message=(
                    f"The local secret scan accepts {probe.identifier} while the independent "
                    "Validator App scanner rejects it; the push can still be rejected after it "
                    "was sent."
                ),
                severity="ERROR",
                path=scanner_path.as_posix(),
                remediation=(
                    "Align the local scanner with the Validator App pattern for this shape. "
                    "Never weaken the Validator App pattern to make this check pass."
                ),
            ))
        else:
            findings.append(Finding(
                code=OVER_BLOCKING_CODE,
                message=(
                    f"The local secret scan rejects {probe.identifier} while the independent "
                    "Validator App scanner accepts it; a benign identifier is blocked before it "
                    "is sent."
                ),
                severity="WARNING",
                path=scanner_path.as_posix(),
                remediation=(
                    "Align the local scanner with the Validator App pattern for this shape. "
                    "Never weaken the Validator App pattern to make this check pass."
                ),
            ))
    return findings
