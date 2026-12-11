# WELLMAN-EVIDENCE-002: Release evidence is malformed

## Error DSL

```log-error-dsl
{"category":"CONTRACT","causes":["Truncated or non-JSON artifact","An attestation from another tool or schema version","approval set to true or a non-commit headSha"],"code":"WELLMAN-EVIDENCE-002","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"The attestation is unreadable or does not match wellman.check-attestation/v1.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Re-create the attestation with the wellman version being released"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Release evidence is malformed","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation verify` reported `WELLMAN-EVIDENCE-002 BLOCKED` and exited 1. In `.github/workflows/publish.yml` this stops the release before the package is built.

## Meaning

The attestation is unreadable or does not match wellman.check-attestation/v1.

## Safe resolution

1. Re-create the attestation with the wellman version being released.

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
