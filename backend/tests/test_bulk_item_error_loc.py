"""Every item error in the bulk services names its field, so a client knows what to fix.

A field-less error is allowed only where the code says so explicitly (`loc=None`): when
Pydantic gives no detail, or when the item as a whole is not an object.
"""

import ast
from pathlib import Path

import pytest

SERVICES = Path(__file__).resolve().parents[1] / "app" / "services"
BULK_SERVICES = sorted(p for p in SERVICES.glob("*bulk*.py"))


def _calls_without_loc(path: Path) -> list[int]:
    """Lines of ErrorDetail(...) and nok_item(...) calls that pass no `loc`."""
    missing = []
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", getattr(node.func, "attr", None))
        if name in {"ErrorDetail", "nok_item"} and not any(
            keyword.arg == "loc" for keyword in node.keywords
        ):
            missing.append(node.lineno)
    return missing


@pytest.mark.parametrize("path", BULK_SERVICES, ids=lambda p: p.name)
def test_every_item_error_passes_a_loc(path: Path) -> None:
    assert _calls_without_loc(path) == []


def test_the_check_finds_a_call_without_loc(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        'ErrorDetail(msg="x", type="y")\nnok_item(cls, 0, None, msg="x", error_type="y", loc=["a"])\n'
    )

    assert _calls_without_loc(sample) == [1]
