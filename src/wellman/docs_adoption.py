"""Pinned ``wellmanifest/docs`` adoption metadata and validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from wellman.repository import RepositoryIdentityError, canonical_repository


# These values are copied from the published wellmanifest/docs policy and are
# deliberately immutable in a wellman release.  Updating the policy requires
# a new wellman release and a new adoption revision.
DOCS_STANDARD_REVISION = "aa92136b4e94f48355c39fb206286aba024c6aa4"
DOCS_POLICY_SHA256 = "af5fde2d52e1c292e569cd47a4068f0e42181a8f8fb9fc21737a569bee9a206f"
SUPPORTED_DOCS_POLICIES = {
    DOCS_STANDARD_REVISION: DOCS_POLICY_SHA256,
    # Upstream wellmanifest/docs 0.5.0 tag/release revision
    "6f475fb223e7a259d514b5483fb0d62f0e80a46e": DOCS_POLICY_SHA256,
    # Upstream wellmanifest/docs 0.6.0 tag/release revision
    "b536d012cde20a27fbc9ff2b3dfc8c80bfc075a0":
        "fac05e720ec49370ba393e817a4a03b895d7ed33828e09b3420f9fcfb09264b0",
    # Existing adopters keep their published policy until an explicit upgrade.
    "f4cb34926d7369d74b0a1fe09e896a35b72c016c":
        "fac05e720ec49370ba393e817a4a03b895d7ed33828e09b3420f9fcfb09264b0",
    "19efafbeb18923cfd51cc69bd519330488500137":
        "fac05e720ec49370ba393e817a4a03b895d7ed33828e09b3420f9fcfb09264b0",
    "ebe7501063ef4f3e63ded610c2d3183010ca636e":
        "f6ba9c011ea1d9260e7fac3a1638a767d5ebc9f7d9b32ed51cc3aea22fe95d8c",
    "9fb5fc4d99afb70ca577b84b0bf115e52e43a1c6":
        "fac05e720ec49370ba393e817a4a03b895d7ed33828e09b3420f9fcfb09264b0",
    "0714f71462202788e6b775ed145e9e61a7d5c366":
        "fac05e720ec49370ba393e817a4a03b895d7ed33828e09b3420f9fcfb09264b0",
    "fdb0fcaa7c606dc2503cabb71eff64d5f86ee659":
        "affe2ca5700b8225829d110ef704c793e280efae2349751ab7e3f3ef3303126e",
    # wellmanifest/docs#31: logs error runbooks exempt from --base discovery
    "68b1dedf00b88649ad6fff9e309554d5ee5478d2":
        "76cbcea711557c2929bc7c1373bb81d0740128bb154bf22221e47526d2bb4351",
    # Wellmanifest Docs 0.7.0, published in wellmanifest/docs#33.
    "3c44d73f5c8c80d4db7c46777b9fc82439343d3f":
        "40744f7fadc83d1b38ddd370f6dabd7de13d7b0ee718aaad79057a929b4c1239",
    # wellmanifest/docs#37 (ticket-033): same policy digest as Docs 0.7.0.
    "646a4917d1c9dc58c57310507cfb165e5c9b652f":
        "40744f7fadc83d1b38ddd370f6dabd7de13d7b0ee718aaad79057a929b4c1239",
    # Wellmanifest Docs 0.8.0, published in wellmanifest/docs#41.
    "8806cd20cb9143dfb042a81b3432b561649c9648":
        "120f33d6aa75ef10da5183e0f871a4715cf0fe3a5732c180930eae549ec61bed",
}
DOCS_ADOPTION_SCHEMA = "wellmanifest.docs/adoption/v1"
DOCS_STANDARD_ID = "wellmanifest/docs"


def expected_adoption(root: Path, repository: Optional[str] = None) -> Dict[str, str]:
    """Build the exact docs adoption record for a repository."""

    return {
        "schema": DOCS_ADOPTION_SCHEMA,
        "repository": canonical_repository(root, repository),
        "standard": DOCS_STANDARD_ID,
        "source_revision": DOCS_STANDARD_REVISION,
        "policy_sha256": DOCS_POLICY_SHA256,
    }


def validate_adoption(
    root: Path, *, required: bool = False, repository: Optional[str] = None
) -> List[Dict[str, str]]:
    """Validate repository-bound docs adoption without writing anything."""

    path = root / ".governance" / "docs.json"
    if not path.exists():
        if required:
            return [
                {
                    "code": "GOV-DOCS-MISSING",
                    "message": "Missing .governance/docs.json",
                    "remediation": "Run `wellman adopt baseline` or adopt wellmanifest/docs explicitly.",
                }
            ]
        return []
    if path.is_symlink():
        return [
            {
                "code": "GOV-DOCS-SYMLINK",
                "message": ".governance/docs.json must not be a symlink",
                "remediation": "Replace it with a repository-local generated adoption record.",
            }
        ]

    try:
        actual: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [
            {
                "code": "GOV-DOCS-JSON",
                "message": f"Malformed .governance/docs.json: {exc}",
                "remediation": "Regenerate the docs adoption record.",
            }
        ]

    try:
        expected = expected_adoption(root, repository)
    except RepositoryIdentityError as exc:
        return [
            {
                "code": "GOV-DOCS-IDENTITY",
                "message": str(exc),
                "remediation": "Configure origin or pass a validated repository identity during adoption.",
            }
        ]

    supported_records = (
        dict(expected, source_revision=revision, policy_sha256=digest)
        for revision, digest in SUPPORTED_DOCS_POLICIES.items()
    )
    if actual not in supported_records:
        return [
            {
                "code": "GOV-DOCS-DRIFT",
                "message": "Documentation adoption does not match this repository and a supported published docs policy.",
                "remediation": "Use a supported revision with its matching policy digest and canonical repository; never copy another repository's adoption record.",
            }
        ]
    return []


def render_adoption(root: Path, repository: Optional[str] = None) -> str:
    """Render a stable, newline-terminated docs adoption record."""

    return json.dumps(expected_adoption(root, repository), indent=2) + "\n"
