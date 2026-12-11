# WELLMAN-ATTEST-004: Checkout changed while the checks ran

## Error DSL

```log-error-dsl
{"category":"CONCURRENCY","causes":["Another process committed, checked out or edited files during the run","A check writes into the repository"],"code":"WELLMAN-ATTEST-004","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"The subject resolved after the conformance run differs from the one before it, so the findings belong to no single commit.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Stop concurrent writers and re-run attest","Report a check that writes into the checkout as a wellman defect"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Checkout changed while the checks ran","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation attest` stopped with `WELLMAN-ATTEST-004 BLOCKED` and exit code 2. No attestation file was written.

## Meaning

The subject resolved after the conformance run differs from the one before it, so the findings belong to no single commit.

## Safe resolution

1. Stop concurrent writers and re-run attest.
2. Report a check that writes into the checkout as a wellman defect.

## Verification

Run:

```sh
python -m wellman.check_attestation attest --root . --output check-attestation.json
python -m wellman.check_attestation verify --attestation check-attestation.json --root .
```

## Do not

- Do not publish a release without verified exact-head evidence.
- Do not edit an attestation by hand or recompute its digests.

## Related events

- `validation_failed`: the gate or attestation run rejected the subject.
- `error_raised`: the command exited with this code.
