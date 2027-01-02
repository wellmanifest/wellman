from pathlib import Path

import pytest

import wellman
from wellman.planfile_adapter import SUPPORTED_PLANFILE_VERSIONS, load_planfile_adapter
from wellman.selection_contracts import ContractError

planfile = pytest.importorskip("planfile")


@pytest.mark.parametrize("version", SUPPORTED_PLANFILE_VERSIONS)
def test_qualified_versions_are_accepted(monkeypatch, version):
    monkeypatch.setattr(planfile, "__version__", version)
    ticket, store = load_planfile_adapter(("mutation_lock", "get_ticket"))
    assert ticket.__name__ == "Ticket" and store.__name__ == "Store"


# 0.1.131, 0.1.135, and 0.1.140 were published but their exports were not qualified.
@pytest.mark.parametrize("version", ["0.1.131", "0.1.135", "0.1.140", "0.1.999", "0.2.0", "", None])
def test_unqualified_versions_are_refused(monkeypatch, version):
    monkeypatch.setattr(planfile, "__version__", version)
    with pytest.raises(ContractError, match="Unsupported Planfile adapter version"):
        load_planfile_adapter(("get_ticket",))


def test_missing_store_capability_is_refused(monkeypatch):
    monkeypatch.setattr(planfile, "__version__", SUPPORTED_PLANFILE_VERSIONS[-1])
    with pytest.raises(ContractError, match="store capability: not_there"):
        load_planfile_adapter(("get_ticket", "not_there"))


def test_versions_are_declared_only_in_the_adapter():
    package = Path(wellman.__file__).parent
    declaring = sorted(
        path.name
        for path in package.rglob("*.py")
        if any(f'"{version}"' in path.read_text("utf-8") for version in SUPPORTED_PLANFILE_VERSIONS)
    )
    assert declaring == ["planfile_adapter.py"]
