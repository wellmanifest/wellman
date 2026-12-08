# AI Agent Notes — ticket-144

- Added `_normalize_version_for_compare` and `_versions_equivalent` in `src/wellman/python_pack_checker.py`.
- Added unit tests in `tests/test_python_pack_checker.py` covering equivalent pre-release formats and true mismatches.
- Verified `16 passed` in `tests/test_python_pack_checker.py`, `1113 passed` full suite, and cross-check clearing 8 `wellmanifest/*` repos while keeping `wellmanifest/autonomy` flagged.
