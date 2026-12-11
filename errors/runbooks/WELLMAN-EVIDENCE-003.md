# WELLMAN-EVIDENCE-003: Release evidence was modified

## Error DSL

```log-error-dsl
{"category":"SECURITY","causes":["Manual edit of findings, result or subject","Findings removed and digests recomputed","Corruption in transfer"],"code":"WELLMAN-EVIDENCE-003","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"The evidence digest, findings digest or result counts do not match the document, so it was changed after attestation.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Discard the document and attest the exact head again","Investigate who could write the artifact"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Release evidence was modified","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation verify` reported `WELLMAN-EVIDENCE-003 BLOCKED` and exited 1. In `.github/workflows/publish.yml` this stops the release before the package is built.

## Meaning

The evidence digest, findings digest or result counts do not match the document, so it was changed after attestation.

## Safe resolution

1. Discard the document and attest the exact head again.
2. Investigate who could write the artifact.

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
