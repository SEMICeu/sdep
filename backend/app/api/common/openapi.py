"""OpenAPI schema customization utilities for common APIs."""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from app.api.domain_registry import ApiDomain
from app.config import settings
from app.schemas.common import NULL_EXAMPLE


def replace_auto_generated_body_schemas(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Replace auto-generated Body_* schemas with proper namespaced schemas.

    FastAPI auto-generates schemas like 'Body_post_auth_token' for Form parameters.
    This function renames these schemas and their references to use proper namespaces.

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema with renamed schemas
    """
    if (
        "components" not in openapi_schema
        or "schemas" not in openapi_schema["components"]
    ):
        return openapi_schema

    # Map of auto-generated schema names to their replacements
    replacements = {
        "Body_post_auth_token": "Auth.TokenRequest",
        "Body_postAuthTokenV2": "Auth.TokenRequest",
        "Body_postArea": "Area.Request",
    }

    schemas = openapi_schema["components"]["schemas"]

    # Rename schemas in components and update their title
    for old_name, new_name in replacements.items():
        if old_name in schemas:
            # Copy the schema with the new name
            schemas[new_name] = schemas[old_name].copy()
            # Update the title to match the new name
            schemas[new_name]["title"] = new_name
            # Remove the old schema
            del schemas[old_name]

    # Replace references in paths
    for _path, path_item in openapi_schema.get("paths", {}).items():
        for _method, operation in path_item.items():
            if "requestBody" in operation:
                for _content_type, content in (
                    operation["requestBody"].get("content", {}).items()
                ):
                    if "schema" in content and "$ref" in content["schema"]:
                        ref = content["schema"]["$ref"]
                        schema_name = ref.split("/")[-1]
                        if schema_name in replacements:
                            content["schema"]["$ref"] = (
                                f"#/components/schemas/{replacements[schema_name]}"
                            )

    return openapi_schema


def remove_fastapi_validation_schemas(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Remove FastAPI's built-in validation error schemas.

    FastAPI auto-registers HTTPValidationError and ValidationError in components/schemas.
    Since all validation errors are handled by custom exception handlers returning
    ErrorResponse, these schemas are unused and misleading.

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema with FastAPI validation schemas removed
    """
    schemas = openapi_schema.get("components", {}).get("schemas", {})
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    return openapi_schema


def remove_inapplicable_422_responses(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Remove auto-generated 422 responses from endpoints that never emit them.

    FastAPI automatically adds a 422 response to any endpoint with parameters or
    request bodies. This function removes default 422 responses from:
    - GET endpoints whose validation errors return 400, not 422
    - Specific POST endpoints where 422 is never emitted (e.g. Auth v1 /token)

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema with 422 removed from inapplicable endpoints
    """
    # Operations that never emit 422, by operationId: Auth v1 and v2 /token only have
    # optional string fields, v2 checks grant_type itself (400)
    inapplicable = {"post_auth_token", "postAuthTokenV2"}

    for path_item in openapi_schema.get("paths", {}).values():
        get_responses = path_item.get("get", {}).get("responses", {})
        if get_responses.get("422", {}).get("description") == "Validation Error":
            get_responses.pop("422", None)

        # Remove 422 from specific non-GET endpoints
        for operation in path_item.values():
            if (
                isinstance(operation, dict)
                and operation.get("operationId") in inapplicable
            ):
                operation.get("responses", {}).pop("422", None)

    return openapi_schema


def require_v2_grant_type(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    """Declare `grant_type` required in the Auth v2 token request.

    The form field is optional, so the route answers a missing one with 400 instead of
    FastAPI's 422 (see post_auth_token_v2). The contract still asks every client to send it.
    """
    operation = openapi_schema.get("paths", {}).get("/token", {}).get("post", {})
    if operation.get("operationId") != "postAuthTokenV2":
        return openapi_schema
    operation["requestBody"]["required"] = True
    request = openapi_schema["components"]["schemas"]["Auth.TokenRequest"]
    request["required"] = ["grant_type"]
    # A required field is never null: a plain string, limited by its enum
    grant_type = request["properties"]["grant_type"]
    grant_type.pop("anyOf", None)
    grant_type["type"] = "string"
    return openapi_schema


# (bulk request schema, list field, item schema) for every bulk endpoint.
BULK_ITEM_SCHEMAS: tuple[tuple[str, str, str], ...] = (
    ("ActivityBulkRequest", "activities", "ActivityRequest"),
    ("ListingBulkRequest", "listings", "ListingRequest"),
    ("ListingScreeningBulkRequest", "screenings", "ListingScreeningRequest"),
    (
        "ListingAcknowledgementBulkRequest",
        "acknowledgements",
        "ListingAcknowledgementRequest",
    ),
)


def extract_bulk_item_schemas(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Extract the inlined bulk item schemas into components.

    Every bulk request lists its items as `SkipValidation[ItemRequest]` so that
    items pass through without Pydantic validation at request-parse time. A
    side-effect is that FastAPI inlines the item schema instead of registering
    it as a separate component. This hook moves each inlined schema to
    `components.schemas[<item schema>]` and replaces the inline with a `$ref`,
    giving the API contract a reusable, concretely-typed item schema.

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema with the item schemas extracted and referenced
    """
    schemas = openapi_schema.get("components", {}).get("schemas", {})
    for bulk_name, field, item_name in BULK_ITEM_SCHEMAS:
        bulk = schemas.get(bulk_name)
        if not bulk:
            continue
        items_field = bulk.get("properties", {}).get(field, {})
        items = items_field.get("items")
        if not items or "$ref" in items:
            continue
        schemas[item_name] = items
        items_field["items"] = {"$ref": f"#/components/schemas/{item_name}"}
    return openapi_schema


def sort_schemas_by_namespace(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    """Sort schemas by namespace (title prefix) first, then alphabetically.

    Schemas are sorted by their title attribute (e.g., 'Area.Response', 'Auth.TokenRequest').
    First by namespace (Activity, Area, Auth, Common, Error, Health), then alphabetically within each namespace.

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema with sorted schemas
    """
    if (
        "components" not in openapi_schema
        or "schemas" not in openapi_schema["components"]
    ):
        return openapi_schema

    schemas = openapi_schema["components"]["schemas"]

    # Create a sorting key function that extracts namespace from title
    def get_sort_key(item: tuple[str, dict]) -> tuple[str, str]:
        """Return (namespace, name) sort key extracted from a schema's title."""
        schema_name, schema_def = item
        title = schema_def.get("title", schema_name)
        # Split by '.' to get namespace and name
        if "." in title:
            namespace, name = title.split(".", 1)
            return (namespace, name)
        # If no namespace, sort after all namespaced schemas
        return ("zzz_no_namespace", title)

    # Sort schemas by namespace first, then by name
    sorted_schemas = dict(sorted(schemas.items(), key=get_sort_key))

    # Replace with sorted schemas
    openapi_schema["components"]["schemas"] = sorted_schemas

    return openapi_schema


def use_bearer_scheme_when_client_credentials_disabled(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Swap the OAuth 2.0 Client Credentials scheme for an HTTP Bearer scheme when the
    client-credentials (client_secret) token flow is disabled.

    Swagger UI's "Authorize" button for the OAuth 2.0 Client Credentials flow performs a
    client_id/client_secret exchange against ``/token``. When
    ``CLIENT_SECRET_AUTH_ENABLED`` is false that exchange is rejected, so the
    button cannot obtain a token. Swagger cannot sign a client JWT itself, so rather
    than drop authentication from the docs entirely we expose a plain Bearer scheme:
    the operator obtains a token out of band (client-signed JWT) and pastes it into
    Authorize to exercise protected endpoints.

    This only rewrites the OpenAPI document the docs are rendered from; runtime
    bearer-token verification is unchanged. When the flow is enabled the schema is
    returned untouched.
    """
    if settings.CLIENT_SECRET_AUTH_ENABLED:
        return openapi_schema

    components = openapi_schema.get("components", {})
    security_schemes = components.get("securitySchemes", {})

    oauth2_names = {
        name
        for name, scheme in security_schemes.items()
        if scheme.get("type") == "oauth2"
        and "clientCredentials" in scheme.get("flows", {})
    }
    if not oauth2_names:
        return openapi_schema

    bearer_name = "BearerAuth"
    for name in oauth2_names:
        del security_schemes[name]
    security_schemes[bearer_name] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
    components["securitySchemes"] = security_schemes
    openapi_schema["components"] = components

    # Repoint every operation's security requirement at the Bearer scheme.
    for path_item in openapi_schema.get("paths", {}).values():
        for operation in path_item.values():
            security = operation.get("security")
            if security:
                operation["security"] = [
                    {bearer_name: []}
                    if any(scheme_name in oauth2_names for scheme_name in requirement)
                    else requirement
                    for requirement in security
                ]

    return openapi_schema


def restore_null_examples(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    """Replace every NULL_EXAMPLE marker with a JSON null.

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema with the markers replaced by None
    """

    def restore(node: Any) -> Any:
        if node == NULL_EXAMPLE:
            return None
        if isinstance(node, dict):
            return {key: restore(value) for key, value in node.items()}
        if isinstance(node, list):
            return [restore(value) for value in node]
        return node

    return restore(openapi_schema)


def prefer_parameter_examples_over_defaults(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Drop the schema default of each parameter that has examples.

    Swagger UI pre-fills "Try it out" with the schema default and ignores the
    example. Without the default, it pre-fills the example (e.g. `limit` 10).
    The runtime default is unchanged, and the parameter description states it.

    Args:
        openapi_schema: The generated OpenAPI schema dictionary

    Returns:
        Modified OpenAPI schema without defaults on parameters with examples
    """
    for path_item in openapi_schema.get("paths", {}).values():
        for operation in path_item.values():
            for parameter in operation.get("parameters", []):
                if parameter.get("examples"):
                    parameter.get("schema", {}).pop("default", None)

    return openapi_schema


ERROR_RESPONSE_REF = "#/components/schemas/ErrorResponse"
BEARER_SCHEME = "BearerAuth"


# Headers that SDEP sends, declared once and referenced per response (OpenAPI 3.1
# Response Object `headers`). See docs/API_TECH.md "Response headers".
RESPONSE_HEADERS: dict[str, dict[str, Any]] = {
    "API-Version": {
        "description": "SDEP release version in `major.minor.patch` format, where "
        "`major` denotes the current stable API version",
        "schema": {"type": "string", "examples": ["1.11.0"]},
    },
    "X-Request-ID": {
        "description": "SDEP request correlation ID, quote it when you report a problem",
        "schema": {"type": "string", "format": "uuid"},
    },
    "Retry-After": {
        "description": "Seconds to wait before a retry, SDEP sends 30 "
        "(RFC 9110, section 10.2.3)",
        "schema": {"type": "integer", "examples": [30]},
    },
    "Deprecation": {
        "description": "Date that this version became deprecated (RFC 9745)",
        "schema": {"type": "string"},
    },
    "Sunset": {
        "description": "Date that this version is removed (RFC 8594)",
        "schema": {"type": "string"},
    },
    "Link": {
        "description": 'Link to the successor version, `rel="successor-version"` (RFC 8288)',
        "schema": {"type": "string"},
    },
}
DEPRECATION_HEADERS = ("Deprecation", "Sunset", "Link")


def _operations(openapi_schema: dict[str, Any]):
    """Yield (path, method, operation) for every operation in the document."""
    for path, path_item in openapi_schema.get("paths", {}).items():
        for method, operation in path_item.items():
            if isinstance(operation, dict) and "responses" in operation:
                yield path, method, operation


def _is_error(code: str) -> bool:
    return code.isdigit() and int(code) >= 400


def _sorted_responses(responses: dict[str, Any]) -> dict[str, Any]:
    return dict(sorted(responses.items(), key=lambda item: item[0]))


def declare_error_bodies(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    """Give every 4xx and 5xx response without a body the `ErrorResponse` body.

    The exception handlers send that body for every error (see app/exceptions/handlers.py),
    so a response without it would hide the body from generated clients.
    """
    for _path, _method, operation in _operations(openapi_schema):
        for code, response in operation["responses"].items():
            if _is_error(code) and "content" not in response:
                response["content"] = {
                    "application/json": {"schema": {"$ref": ERROR_RESPONSE_REF}}
                }
    return openapi_schema


_CONSTRAINT_KEYS = frozenset(
    {
        "pattern",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "enum",
        "format",
        "const",
    }
)


def _can_fail_validation(schema: dict[str, Any]) -> bool:
    """Whether a value can fail this schema: a constraint, or a type other than string."""
    options = schema.get("anyOf", [schema])
    for option in options:
        if option.get("type") not in (None, "string", "null") or (
            _CONSTRAINT_KEYS & option.keys()
        ):
            return True
        if "items" in option and _can_fail_validation(option["items"]):
            return True
    return False


def declare_invalid_parameter_responses(
    openapi_schema: dict[str, Any],
) -> dict[str, Any]:
    """Declare 400 on every GET with a parameter that can fail validation.

    An invalid value returns 400, see validation_exception_handler in
    app/exceptions/handlers.py. A plain string parameter cannot fail, so it adds no 400.
    """
    for _path, method, operation in _operations(openapi_schema):
        responses = operation["responses"]
        can_fail = any(
            _can_fail_validation(parameter.get("schema", {}))
            for parameter in operation.get("parameters", [])
        )
        if method == "get" and can_fail and "400" not in responses:
            responses["400"] = {
                "description": "Bad Request - invalid query or path parameter",
                "content": {
                    "application/json": {"schema": {"$ref": ERROR_RESPONSE_REF}}
                },
            }
            operation["responses"] = _sorted_responses(responses)
    return openapi_schema


def declare_response_headers(
    openapi_schema: dict[str, Any],
    deprecated: bool = False,
    declare: bool = False,
) -> dict[str, Any]:
    """Declare the headers that SDEP sends, in the contracts that declare them.

    The v2 contracts (`declare`) declare `API-Version` and `X-Request-ID` on every
    response, and `Retry-After` on 503. A deprecated version also declares
    `Deprecation`, `Sunset` and `Link`, see docs/API_TECH.md "Implementation (deprecations)".
    """
    names = ["API-Version", "X-Request-ID"] if declare else []
    if deprecated:
        names += DEPRECATION_HEADERS
    used = set(names)
    for _path, _method, operation in _operations(openapi_schema):
        for code, response in operation["responses"].items():
            headers = {name: {"$ref": f"#/components/headers/{name}"} for name in names}
            if declare and code == "503":
                headers["Retry-After"] = {"$ref": "#/components/headers/Retry-After"}
                used.add("Retry-After")
            if headers:
                response.setdefault("headers", {}).update(headers)
    if used:
        components = openapi_schema.setdefault("components", {})
        components["headers"] = {
            name: header for name, header in RESPONSE_HEADERS.items() if name in used
        }
    return openapi_schema


def _api_routes(routes: list[Any], prefix: str = "", dependencies: tuple = ()):
    """Yield (path, route, dependencies) for every APIRoute, also inside included routers.

    FastAPI keeps an included router behind a wrapper (`original_router` and
    `include_context`), so its routes are walked with the prefix and dependencies of the
    include.
    """
    from fastapi.routing import APIRoute

    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path, route, (*dependencies, *route.dependencies)
            continue
        router = getattr(route, "original_router", None)
        context = getattr(route, "include_context", None)
        if router is not None:
            yield from _api_routes(
                router.routes,
                prefix + getattr(context, "prefix", ""),
                (*dependencies, *getattr(context, "dependencies", [])),
            )


def roles_by_operation(app: FastAPI) -> dict[tuple[str, str], list[str]]:
    """Map (path, method) to the roles that the route requires, from its RequireRoles."""
    from app.api.common.auth_dependencies import RequireRoles

    roles: dict[tuple[str, str], list[str]] = {}
    for path, route, dependencies in _api_routes(app.routes):
        required = [
            str(role)
            for depends in dependencies
            if isinstance(depends.dependency, RequireRoles)
            for role in depends.dependency.required_roles
        ]
        for method in route.methods or ():
            roles[(path, method.lower())] = required
    return roles


def declare_required_roles(
    openapi_schema: dict[str, Any], roles: dict[tuple[str, str], list[str]]
) -> dict[str, Any]:
    """List the required realm roles per operation, on a bearer scheme.

    OpenAPI 3.1 (Security Requirement Object) allows role names for every scheme type
    other than oauth2 and openIdConnect, where the list holds scope names. The SDEP roles
    are Keycloak realm roles, not scopes, so they go on a bearer scheme. An oauth2
    requirement stays as the alternative, for "Authorize" in Swagger UI.
    """
    components = openapi_schema.setdefault("components", {})
    schemes = components.setdefault("securitySchemes", {})
    schemes.setdefault(
        BEARER_SCHEME, {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
    )
    schemes[BEARER_SCHEME]["description"] = (
        "Access token from the token endpoint. The roles in its `realm_access.roles` "
        "claim must include the roles that each operation lists"
    )
    for path, method, operation in _operations(openapi_schema):
        required = roles.get((path, method))
        if not required:
            continue
        others = [
            req for req in operation.get("security", []) if BEARER_SCHEME not in req
        ]
        operation["security"] = [*others, {BEARER_SCHEME: required}]
    return openapi_schema


def _example_from_schema(
    schema: dict[str, Any], schemas: dict[str, Any], depth: int = 0
) -> Any:
    """Build an example value from the `examples` of a schema and its properties."""
    if depth > 6:
        return None
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return _example_from_schema(schemas.get(name, {}), schemas, depth + 1)
    if "examples" in schema:
        return schema["examples"][0]
    if "example" in schema:
        return schema["example"]
    if "anyOf" in schema:
        options = [o for o in schema["anyOf"] if o.get("type") != "null"]
        return _example_from_schema(options[0], schemas, depth + 1) if options else None
    if schema.get("type") == "array" and "items" in schema:
        item = _example_from_schema(schema["items"], schemas, depth + 1)
        return [] if item is None else [item]
    if "properties" in schema:
        example = {}
        for name, prop in schema["properties"].items():
            value = _example_from_schema(prop, schemas, depth + 1)
            if value is not None:
                example[name] = value
        return example
    return None


def fill_missing_success_examples(openapi_schema: dict[str, Any]) -> dict[str, Any]:
    """Give a 2xx JSON response without an example one, built from its field examples.

    Covers e.g. the list envelopes and the count responses, so Swagger UI and mock
    servers show a full body.
    """
    schemas = openapi_schema.get("components", {}).get("schemas", {})
    for _path, _method, operation in _operations(openapi_schema):
        for code, response in operation["responses"].items():
            media = response.get("content", {}).get("application/json")
            if not code.startswith("2") or media is None:
                continue
            if "example" in media or "examples" in media:
                continue
            example = _example_from_schema(media.get("schema", {}), schemas)
            if example:
                media["example"] = example
    return openapi_schema


def create_custom_openapi(app: FastAPI, domain: ApiDomain | None = None) -> Callable:
    """Factory function to create a custom OpenAPI schema generator.

    This factory creates a closure that:
    1. Caches the generated OpenAPI schema
    2. Sorts schemas by namespace first, then alphabetically

    Args:
        app: FastAPI application instance

    Returns:
        Custom OpenAPI schema generator function
    """
    # Store reference to original openapi method
    _original_openapi = app.openapi

    def custom_openapi() -> dict[str, Any]:
        """Generate and cache custom OpenAPI schema."""
        if app.openapi_schema:
            return app.openapi_schema

        # Generate base schema
        openapi_schema = _original_openapi()

        # Replace auto-generated Body_* schemas with proper namespaced schemas
        openapi_schema = replace_auto_generated_body_schemas(openapi_schema)
        openapi_schema = require_v2_grant_type(openapi_schema)

        # Remove FastAPI's built-in validation schemas (replaced by ErrorResponse)
        openapi_schema = remove_fastapi_validation_schemas(openapi_schema)

        # Remove 422 from endpoints that never emit it
        openapi_schema = remove_inapplicable_422_responses(openapi_schema)

        # Extract inlined bulk item schemas into components
        openapi_schema = extract_bulk_item_schemas(openapi_schema)

        # Sort schemas by namespace first, then alphabetically
        openapi_schema = sort_schemas_by_namespace(openapi_schema)

        # Turn NULL_EXAMPLE markers into a JSON null
        openapi_schema = restore_null_examples(openapi_schema)

        # Let Swagger UI pre-fill parameter examples instead of schema defaults
        openapi_schema = prefer_parameter_examples_over_defaults(openapi_schema)

        # When client-secret authentication is disabled, present a Bearer scheme in
        # the docs instead of the (non-functional) OAuth 2.0 Authorize flow.
        openapi_schema = use_bearer_scheme_when_client_credentials_disabled(
            openapi_schema
        )

        # Every error has a body, every GET with a parameter can return 400, and the
        # headers that SDEP sends are declared (see docs/API_TECH.md "OpenAPI document")
        openapi_schema = fill_missing_success_examples(openapi_schema)
        openapi_schema = declare_error_bodies(openapi_schema)
        openapi_schema = declare_invalid_parameter_responses(openapi_schema)
        openapi_schema = declare_response_headers(
            openapi_schema,
            deprecated=domain is not None and domain.status == "deprecated",
            declare=domain is not None and domain.declare_headers,
        )

        # The v2 contracts: the roles per operation
        if domain is not None and domain.declare_roles:
            openapi_schema = declare_required_roles(
                openapi_schema, roles_by_operation(app)
            )
        openapi_schema = sort_schemas_by_namespace(openapi_schema)

        # Cache the schema
        app.openapi_schema = openapi_schema
        return app.openapi_schema

    return custom_openapi
