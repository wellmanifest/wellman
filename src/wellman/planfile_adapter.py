"""The one place that states which native Planfile versions the exports accept.

A version is listed only after the export tests pass with it. Any other
version is refused before the target project is opened or written.
"""

from __future__ import annotations

from typing import Iterable

from wellman.selection_contracts import ContractError

SUPPORTED_PLANFILE_VERSIONS = ("0.1.126", "0.1.127", "0.1.129", "0.1.132", "0.1.133", "0.1.134", "0.1.136", "0.1.137", "0.1.138", "0.1.139", "0.1.141", "0.1.142")


def load_planfile_adapter(capabilities: Iterable[str]):
    """Return Planfile's ``(Ticket, Store)`` or raise ``ContractError``.

    Planfile stays optional: a missing package raises ``ImportError``.
    """
    import planfile

    if getattr(planfile, "__version__", None) not in SUPPORTED_PLANFILE_VERSIONS:
        raise ContractError(
            "Unsupported Planfile adapter version; expected one of "
            + ", ".join(SUPPORTED_PLANFILE_VERSIONS)
        )
    from planfile.core.models import Ticket
    from planfile.core.store import Store

    for name in capabilities:
        if not callable(getattr(Store, name, None)):
            raise ContractError("Unsupported native Planfile store capability: " + name)
    return Ticket, Store
