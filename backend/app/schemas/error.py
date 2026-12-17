"""Error response schemas for consistent API error formatting."""

from pydantic import BaseModel, ConfigDict, Field

# Every error type that SDEP itself sends, with its meaning. A free string in the
# contract (no enum), so a new code stays possible. Checked by tests/test_error_types.py.
ERROR_TYPES: dict[str, str] = {
    "authentication_error": "401, the token is missing, invalid or expired",
    "authorization_error": "403, the token lacks a required role",
    "not_found_error": "404, the resource does not exist, or is not yours",
    "validation_error": "Invalid input, e.g. a query parameter or an upload",
    "business_logic_error": "A business rule is violated, e.g. an id of the wrong form",
    "regulation_error": "The area is not regulated for this kind of record",
    "duplicate_error": "409, the id belongs to another owner, do not retry",
    "conflict_error": "409, a concurrent request wrote the record first, retry",
    "service_unavailable": "503, a dependency is down, retry later",
    "internal_error": "500, an unexpected error",
    "server_error": "5xx from an HTTP exception",
    "malware_detected": "400, the upload may contain malware (v2)",
}

_TYPE_DESCRIPTION = (
    "Error type. One of these codes, or the Pydantic type of a field error "
    "(e.g. `missing`, `string_too_short`):\n\n"
    + "\n".join(f"- `{code}`: {meaning}" for code, meaning in ERROR_TYPES.items())
)


class ErrorDetail(BaseModel):
    """Detail of a single error."""

    model_config = ConfigDict(
        title="Error.Detail",
        json_schema_extra={
            "examples": [
                {
                    "msg": "Field required",
                    "type": "missing",
                    "loc": ["body", "areaId"],
                }
            ]
        },
    )

    msg: str = Field(..., description="Human-readable error message")
    type: str = Field(..., description=_TYPE_DESCRIPTION)
    loc: list[str | int] | None = Field(
        default=None, description="Location of the error (e.g. ['body', 'fieldName'])"
    )


class ErrorResponse(BaseModel):
    """Standardized error response format."""

    model_config = ConfigDict(
        title="Error.Response",
        json_schema_extra={
            "examples": [
                {
                    "detail": [
                        {
                            "msg": "Area with areaId '00000000-0000-0000-0000-000000000000' not found",
                            "type": "not_found_error",
                        }
                    ]
                }
            ]
        },
    )

    detail: list[ErrorDetail] = Field(..., description="List of error details")
