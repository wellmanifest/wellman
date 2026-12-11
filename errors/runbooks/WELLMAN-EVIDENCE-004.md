# WELLMAN-EVIDENCE-004: Release evidence is for a different head

## Error DSL

```log-error-dsl
{"category":"CONTRACT","causes":["The tag moved after attestation","Evidence from an earlier commit or another branch was reused"],"code":"WELLMAN-EVIDENCE-004","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"The attested headSha or treeSha differs from the commit being released.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Attest the exact release head and verify again"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Release evidence is for a different head","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation verify` reported `WELLMAN-EVIDENCE-004 BLOCKED` and exited 1. In `.github/workflows/publish.yml` this stops the release before the package is built.

## Meaning

The attested headSha or treeSha differs from the commit being released.

## Safe resolution

1. Attest the exact release head and verify again.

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
