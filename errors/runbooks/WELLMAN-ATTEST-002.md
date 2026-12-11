# WELLMAN-ATTEST-002: Working tree differs from HEAD

## Error DSL

```log-error-dsl
{"category":"CONTRACT","causes":["Uncommitted changes to tracked files","Untracked files that are not ignored","A check or tool wrote into the checkout while it ran"],"code":"WELLMAN-ATTEST-002","doNot":["Do not publish a release without verified exact-head evidence","Do not edit an attestation by hand or recompute its digests","Do not add the files to .gitignore only to silence this check"],"meaning":"Tracked edits or untracked files are present, so findings would describe a state no commit contains.","owner":"service:wellman","relatedEventTypes":["validation_failed","error_raised"],"remediation":["Commit or discard the changes, or attest from a fresh checkout of the exact commit","If files appeared during the run, find the check that writes into the repository"],"schema":"wellmanifest.logs/error/v1","severity":"ERROR","title":"Working tree differs from HEAD","verification":["python -m wellman.check_attestation attest --root . --output check-attestation.json","python -m wellman.check_attestation verify --attestation check-attestation.json --root ."],"version":2}
```

## Situation

`python -m wellman.check_attestation attest` stopped with `WELLMAN-ATTEST-002 BLOCKED` and exit code 2. No attestation file was written.

## Meaning

Tracked edits or untracked files are present, so findings would describe a state no commit contains.

## Safe resolution

1. Commit or discard the changes, or attest from a fresh checkout of the exact commit.
2. If files appeared during the run, find the check that writes into the repository.

## Verification

Run:

```sh
python -m wellman.check_attestation attest --root . --output check-attestation.json
python -m wellman.check_attestation verify --attestation check-attestation.json --root .
```

## Do not

- Do not publish a release without verified exact-head evidence.
- Do not edit an attestation by hand or recompute its digests.
- Do not add the files to .gitignore only to silence this check.

## Related events

- `validation_failed`: the gate or attestation run rejected the subject.
- `error_raised`: the command exited with this code.
