# WELLMAN-EVIDENCE-006: Release evidence has the wrong scope or tool version

## Error DSL

```log-error-dsl
{"category":"CONFIGURATION","causes":["attest ran with --standard","VERSION changed after attestation"],"code":"WELLMAN-EVIDENCE-006","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"The attestation covers a different check scope or was produced by a different wellman version than the one released.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Attest with the default implemented-checks scope using the wellman being released"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Release evidence has the wrong scope or tool version","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation verify` reported `WELLMAN-EVIDENCE-006 BLOCKED` and exited 1. In `.github/workflows/publish.yml` this stops the release before the package is built.

## Meaning

The attestation covers a different check scope or was produced by a different wellman version than the one released.

## Safe resolution

1. Attest with the default implemented-checks scope using the wellman being released.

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
