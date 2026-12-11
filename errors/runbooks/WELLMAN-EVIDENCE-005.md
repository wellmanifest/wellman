# WELLMAN-EVIDENCE-005: Attested checks failed

## Error DSL

```log-error-dsl
{"category":"CONTRACT","causes":["A required standard is not adopted","A conformance check found a real defect"],"code":"WELLMAN-EVIDENCE-005","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests","Do not lower a finding's severity to pass the gate"],"meaning":"The attestation is genuine and current, but wellman check reported errors for the release head.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Read the ERROR findings in the attestation or job summary","Fix them in a ticket, merge, and release the new head"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Attested checks failed","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation verify` reported `WELLMAN-EVIDENCE-005 BLOCKED` and exited 1. In `.github/workflows/publish.yml` this stops the release before the package is built.

## Meaning

The attestation is genuine and current, but wellman check reported errors for the release head.

## Safe resolution

1. Read the ERROR findings in the attestation or job summary.
2. Fix them in a ticket, merge, and release the new head.

## Verification

Run:

```sh
python -m wellman.check_attestation attest --root . --output check-attestation.json
python -m wellman.check_attestation verify --attestation check-attestation.json --root .
```

## Do not

- Do not publish a release without verified exact-head evidence.
- Do not edit an attestation by hand or recompute its digests.
- Do not lower a finding's severity to pass the gate.

## Related events

- `validation_failed`: the gate or attestation run rejected the subject.
- `error_raised`: the command exited with this code.
