# WELLMAN-ATTEST-001: Git could not resolve the attestation subject

## Error DSL

```log-error-dsl
{"category":"DEPENDENCY","causes":["The root is not a Git checkout","git is not installed or not on PATH","The checkout is a shallow or corrupt clone without HEAD"],"code":"WELLMAN-ATTEST-001","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests"],"meaning":"wellman could not read HEAD, its tree or the working-tree status, so no exact subject exists to attest.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Run attest from the repository root of a full Git checkout","Install git and re-run"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Git could not resolve the attestation subject","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation attest` stopped with `WELLMAN-ATTEST-001 BLOCKED` and exit code 2. No attestation file was written.

## Meaning

wellman could not read HEAD, its tree or the working-tree status, so no exact subject exists to attest.

## Safe resolution

1. Run attest from the repository root of a full Git checkout.
2. Install git and re-run.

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
