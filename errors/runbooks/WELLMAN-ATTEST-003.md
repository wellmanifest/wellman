# WELLMAN-ATTEST-003: Ignored local build output is present

## Error DSL

```log-error-dsl
{"category":"CONTRACT","causes":["A previous local build or editable install left dist/, build/ or *.egg-info","pip install . was run in the checkout (in-tree build)"],"code":"WELLMAN-ATTEST-003","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"dist/, build/ or *.egg-info exists. PYTHON-DIST checks compare it with the source, so findings would depend on files outside the commit.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Remove dist/, build/ and *.egg-info, or attest from a fresh checkout","In CI install dependencies only; do not install the project in the attested tree"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Ignored local build output is present","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation attest` stopped with `WELLMAN-ATTEST-003 BLOCKED` and exit code 2. No attestation file was written.

## Meaning

dist/, build/ or *.egg-info exists. PYTHON-DIST checks compare it with the source, so findings would depend on files outside the commit.

## Safe resolution

1. Remove dist/, build/ and *.egg-info, or attest from a fresh checkout.
2. In CI install dependencies only; do not install the project in the attested tree.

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
