"""Zero-dependency S1 conformance checker for wellmanifest/uribench."""
from __future__ import annotations

import argparse
import ipaddress
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

POLICY_SCHEMA = 'wellmanifest.uribench/policy/v1'
READ_ONLY_AUTHORITIES = (
    'observation_only_no_execution_grant',
    'recommendation_only_not_execution_grant',
)
VALID_OBJECTIVES = ('quality_first', 'balanced', 'low_cost')
FORBIDDEN_STORAGE_FRAGMENTS = ('/tmp', '.local/state', '.local/share')


def _finding(code: str, message: str, path: str = 'uribench.json') -> dict[str, str]:
    return {'code': code, 'message': message, 'path': path}


def _check_service_url(url: Any) -> list[dict[str, str]]:
    if url is None or str(url).strip() == '':
        return []
    parsed = urlparse(str(url))
    host = (parsed.hostname or '').strip().lower()
    if parsed.scheme not in ('http', 'https') or not host:
        return [_finding('URIBENCH-005', f'Invalid service_url: {url!r}', 'service_url')]
    if host == 'localhost':
        return []
    try:
        if ipaddress.ip_address(host).is_loopback:
            return []
    except ValueError:
        pass
    return [_finding('URIBENCH-005', f'service_url must bind strictly to loopback, got {host!r}', 'service_url')]


def _check_storage_paths(doc: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for key in ('runs_dir', 'lock_path'):
        val = doc.get(key)
        if not val:
            continue
        text = str(val).replace('\\', '/')
        if any(frag in text for frag in FORBIDDEN_STORAGE_FRAGMENTS) or text.startswith('/'):
            findings.append(
                _finding('URIBENCH-006', f'{key} must be repository-relative outside /tmp and ~/.local/{{state,share}}', key),
            )
    return findings


def _check_continuous(cont: Any) -> list[dict[str, str]]:
    if cont is None:
        return []
    if not isinstance(cont, dict):
        return [_finding('URIBENCH-007', 'continuous must be an object', 'continuous')]
    findings: list[dict[str, str]] = []
    if cont.get('isolated_worktrees') is not True:
        findings.append(_finding('URIBENCH-007', 'continuous.isolated_worktrees must be true', 'continuous.isolated_worktrees'))
    max_t = cont.get('max_tickets_per_cycle')
    if type(max_t) is not int or not 1 <= max_t <= 10:
        findings.append(_finding('URIBENCH-007', 'continuous.max_tickets_per_cycle must be integer 1..10', 'continuous.max_tickets_per_cycle'))
    return findings


def check_config(doc: Any) -> list[dict[str, str]]:
    """Validate a wellmanifest.uribench/policy/v1 document deterministically."""
    if not isinstance(doc, dict):
        return [_finding('URIBENCH-001', 'Policy document must be a JSON object')]
    findings: list[dict[str, str]] = []
    if doc.get('schema') != POLICY_SCHEMA:
        findings.append(_finding('URIBENCH-001', f'schema must be {POLICY_SCHEMA!r}', 'schema'))
    if doc.get('objective') not in VALID_OBJECTIVES:
        findings.append(_finding('URIBENCH-002', f'objective must be one of {VALID_OBJECTIVES}', 'objective'))
    if doc.get('grants_execution_authority') is not False or doc.get('authority') not in READ_ONLY_AUTHORITIES:
        findings.append(
            _finding('URIBENCH-003', 'grants_execution_authority must be false and authority must be read-only', 'authority'),
        )
    halt_classes = doc.get('fail_closed_halt_classes')
    if not isinstance(halt_classes, list) or 'environment_or_tool_unevaluable' not in halt_classes:
        findings.append(
            _finding('URIBENCH-004', 'fail_closed_halt_classes must include environment_or_tool_unevaluable', 'fail_closed_halt_classes'),
        )
    findings.extend(_check_service_url(doc.get('service_url')))
    findings.extend(_check_storage_paths(doc))
    findings.extend(_check_continuous(doc.get('continuous')))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Validate wellmanifest/uribench policy configuration')
    parser.add_argument('policy_file')
    args = parser.parse_args(argv)
    doc = json.loads(Path(args.policy_file).read_text(encoding='utf-8'))
    findings = check_config(doc)
    print(json.dumps({'ok': not findings, 'findings': findings}, indent=2))
    return 1 if findings else 0


if __name__ == '__main__':
    raise SystemExit(main())
