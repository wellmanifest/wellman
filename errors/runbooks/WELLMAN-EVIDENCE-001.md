# WELLMAN-EVIDENCE-001: Release evidence is missing

## Error DSL

```log-error-dsl
{"category":"CONTRACT","causes":["The evidence job failed before uploading","The artifact name or path changed","A manual publish skipped the evidence job"],"code":"WELLMAN-EVIDENCE-001","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"No check attestation was supplied to the release gate, so the release has no exact-head evidence.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Run the evidence job for the release head and pass its attestation to verify"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Release evidence is missing","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation verify` reported `WELLMAN-EVIDENCE-001 BLOCKED` and exited 1. In `.github/workflows/publish.yml` this stops the release before the package is built.

## Meaning

No check attestation was supplied to the release gate, so the release has no exact-head evidence.

## Safe resolution

1. Run the evidence job for the release head and pass its attestation to verify.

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
