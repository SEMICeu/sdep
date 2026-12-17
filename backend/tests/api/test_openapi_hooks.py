"""Edge cases of the OpenAPI hooks that the served documents do not reach."""

from typing import Any

from app.api.common.openapi import (
    _can_fail_validation,
    _example_from_schema,
    declare_required_roles,
    declare_response_headers,
)


def test_array_parameter_can_fail_through_its_items() -> None:
    assert _can_fail_validation({"type": "string"}) is False
    assert _can_fail_validation({"items": {"enum": ["ABS"]}}) is True


def test_deprecated_version_declares_the_deprecation_headers() -> None:
    schema: dict[str, Any] = {
        "paths": {"/x": {"get": {"responses": {"200": {"description": "OK"}}}}}
    }

    declare_response_headers(schema, deprecated=True)

    headers: dict[str, Any] = schema["paths"]["/x"]["get"]["responses"]["200"][
        "headers"
    ]
    assert {"Deprecation", "Sunset", "Link"} <= set(headers)
    assert {"Deprecation", "Sunset", "Link"} <= schema["components"]["headers"].keys()


def test_operation_without_roles_keeps_its_security() -> None:
    schema = {"paths": {"/x": {"get": {"responses": {}, "security": [{"OAuth2": []}]}}}}

    declare_required_roles(schema, {("/x", "get"): []})

    assert schema["paths"]["/x"]["get"]["security"] == [{"OAuth2": []}]


def test_example_from_schema_covers_each_shape() -> None:
    schemas = {"Item": {"properties": {"name": {"example": "a"}}}}

    assert _example_from_schema({"$ref": "#/components/schemas/Item"}, schemas) == {
        "name": "a"
    }
    assert (
        _example_from_schema({"anyOf": [{"type": "null"}, {"examples": [3]}]}, schemas)
        == 3
    )
    assert _example_from_schema({"anyOf": [{"type": "null"}]}, schemas) is None
    assert _example_from_schema({"type": "array", "items": {}}, schemas) == []
    assert _example_from_schema(
        {"type": "array", "items": {"examples": [1]}}, schemas
    ) == [1]
    assert _example_from_schema({}, schemas, depth=7) is None
