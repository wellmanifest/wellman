# Error catalog (WELLMAN)

`wellmanifest/logs` error catalog for the codes wellman emits from its exact-head
check attestation and release gate (`python -m wellman.check_attestation`).
Conformance findings (`GOV-*`, `PYTHON-*`, ...) are documented by the standard
that owns each check.

- Contract: `wellmanifest.logs/contract/v0.5` (`72e16ac823359879e01722e1e3e7017f50524c8cdf54e8eaec9d8802bc804e36`)
- Catalog: [`catalog.v1.json`](catalog.v1.json)
- Validate: `python3 standard/logs_check.py error-adoption --root <wellmanifest/logs checkout> --catalog <this repo>/errors/catalog.v1.json`

`WELLMAN-ATTEST-*` means no evidence could be produced (exit code 2).
`WELLMAN-EVIDENCE-*` means the release gate refused the evidence (exit code 1).

| Code | Severity | Category | Runbook |
| --- | --- | --- | --- |
| `WELLMAN-ATTEST-001` | `ERROR` | `DEPENDENCY` | [`runbooks/WELLMAN-ATTEST-001.md`](runbooks/WELLMAN-ATTEST-001.md) |
| `WELLMAN-ATTEST-002` | `ERROR` | `CONTRACT` | [`runbooks/WELLMAN-ATTEST-002.md`](runbooks/WELLMAN-ATTEST-002.md) |
| `WELLMAN-ATTEST-003` | `ERROR` | `CONTRACT` | [`runbooks/WELLMAN-ATTEST-003.md`](runbooks/WELLMAN-ATTEST-003.md) |
| `WELLMAN-ATTEST-004` | `ERROR` | `CONCURRENCY` | [`runbooks/WELLMAN-ATTEST-004.md`](runbooks/WELLMAN-ATTEST-004.md) |
| `WELLMAN-EVIDENCE-001` | `ERROR` | `CONTRACT` | [`runbooks/WELLMAN-EVIDENCE-001.md`](runbooks/WELLMAN-EVIDENCE-001.md) |
| `WELLMAN-EVIDENCE-002` | `ERROR` | `CONTRACT` | [`runbooks/WELLMAN-EVIDENCE-002.md`](runbooks/WELLMAN-EVIDENCE-002.md) |
| `WELLMAN-EVIDENCE-003` | `ERROR` | `SECURITY` | [`runbooks/WELLMAN-EVIDENCE-003.md`](runbooks/WELLMAN-EVIDENCE-003.md) |
| `WELLMAN-EVIDENCE-004` | `ERROR` | `CONTRACT` | [`runbooks/WELLMAN-EVIDENCE-004.md`](runbooks/WELLMAN-EVIDENCE-004.md) |
| `WELLMAN-EVIDENCE-005` | `ERROR` | `CONTRACT` | [`runbooks/WELLMAN-EVIDENCE-005.md`](runbooks/WELLMAN-EVIDENCE-005.md) |
| `WELLMAN-EVIDENCE-006` | `ERROR` | `CONFIGURATION` | [`runbooks/WELLMAN-EVIDENCE-006.md`](runbooks/WELLMAN-EVIDENCE-006.md) |
