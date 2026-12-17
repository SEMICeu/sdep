"""Every error type that the code sends is listed, with its meaning, in the contract."""

import re
from pathlib import Path

from app.schemas.error import ERROR_TYPES, ErrorDetail

APP_DIR = Path(__file__).resolve().parents[1] / "app"

# A type literal in the code: type="x", error_type = "x", or a ternary with two codes
_LITERAL = re.compile(r'(?:\btype=|error_type\s*=\s*|error_type=)\(?\s*"([a-z_]+)"')
_TERNARY = re.compile(
    r'"([a-z_]+)"\s+if uses_malware_detected_type\(request\)\s+else "([a-z_]+)"'
)
_EXCLUDE = {"docs.py", "examples.py"}  # Examples hold Pydantic types too


def _types_in_code() -> set[str]:
    found: set[str] = set()
    for path in APP_DIR.rglob("*.py"):
        if any(path.name.endswith(name) for name in _EXCLUDE):
            continue
        text = path.read_text()
        found.update(_LITERAL.findall(text))
        for pair in _TERNARY.findall(text):
            found.update(pair)
    return found


def test_every_type_in_the_code_is_listed() -> None:
    assert _types_in_code() - set(ERROR_TYPES) == set()


def test_the_contract_explains_each_type() -> None:
    description = ErrorDetail.model_json_schema()["properties"]["type"]["description"]

    for code, meaning in ERROR_TYPES.items():
        assert f"- `{code}`: {meaning}" in description
