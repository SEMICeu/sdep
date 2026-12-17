"""Pydantic schemas for Activity API requests and responses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_serializer,
)
from pydantic_extra_types.country import CountryAlpha3

from app.enums import ActivityStatus
from app.schemas.address import (
    CommonAddressRequest,
    CommonAddressResponse,
)
from app.schemas.common import (
    FunctionalId,
    OptionalFunctionalId,
    OptionalText,
    empty_string_to_none,
)
from app.schemas.temporal import (
    CommonTemporalRequest,
    CommonTemporalResponse,
)

_country_alpha3_adapter = TypeAdapter(CountryAlpha3)


def _validate_country_code_or_na(v: str) -> str:
    """Accept either ``"N/A"`` or a valid ISO 3166-1 alpha-3 country code.

    Uppercase-only (rejects lowercase forms like ``"nld"`` or ``"n/a"``).
    """
    if not isinstance(v, str) or v != v.upper():
        raise ValueError(
            f"Country code '{v}' must be uppercase (ISO 3166-1 alpha-3 or 'N/A')"
        )
    if v == "N/A":
        return v
    try:
        _country_alpha3_adapter.validate_python(v)
    except ValidationError as exc:
        raise ValueError(
            f"Country code '{v}' is not a valid ISO 3166-1 alpha-3 code or 'N/A'"
        ) from exc
    return v


CountryAlpha3OrNA = Annotated[str, AfterValidator(_validate_country_code_or_na)]

__all__ = [
    "ActivityBulkCreate",
    "ActivityCountResponse",
    "ActivityFilters",
    "ActivityListResponse",
    "ActivityRequest",
    "ActivityResponse",
]


class ActivityRequest(BaseModel):
    """Activity request schema for creating rental activities.

    Activity ID:
    - Optional: If not provided, will be auto-generated (RFC 9562 UUID, deprecated)
    - A new provided ID is a lowercase UUID (see services/functional_id.py)

    Activity Name:
    - Optional: Display name (max 64 chars)

    Validation Layer:
    - Validates all syntax constraints (lengths, ranges, types)

    Constraints (enforced at database level):
    - Unique constraint: (activityId, platformId, createdAt) for versioning support
    """

    model_config = ConfigDict(
        title="Activity.Request",
        populate_by_name=True,  # Allow both snake_case and camelCase
    )

    activity_id: Annotated[
        OptionalFunctionalId,
        BeforeValidator(empty_string_to_none),
    ] = Field(
        None,
        alias="activityId",
        description="Functional ID identifying the activity (optionally supplied: a lowercase UUID RFC 9562 for a new ID, alphanumeric with hyphens `^[A-Za-z0-9\\-]+$`, max 64 chars; auto-generated as deterministic UUIDv8 RFC 9562 if not supplied, deprecated)",
        examples=["550e8400-e29b-41d4-a716-446655440000"],
    )  # Functional ID

    activity_name: OptionalText = Field(
        None,
        alias="activityName",
        max_length=64,
        description="Display name of the activity (optional, max 64 chars)",
        examples=["Amsterdam Summer Rental"],
    )  # Functional name

    status: ActivityStatus = Field(
        ActivityStatus.finished,
        description="Lifecycle status of the activity. Defaults to `finished` when omitted; may also be `cancelled`.",
        examples=["finished", "cancelled"],
    )

    area_id: FunctionalId = Field(
        ...,
        alias="areaId",
        description="Functional ID referencing the area where the activity took place (case-sensitive)",
        examples=[
            "58ff0814-3aa1-5019-9afb-3cd9f398602c",
            "58FF0814-3AA1-5019-9AFB-3CD9F398602C",
        ],
    )  # Functional ID reference

    # 2048 is a chosen pragmatic cap, not a browser limit. See docs/DATAMODEL_TECH.md, Activity.
    url: str = Field(
        ...,
        min_length=1,
        max_length=2048,
        description="URL of the originating listing/advertisement (max 2048 chars)",
        examples=["http://example.com/amsterdam-myhouse-1"],
    )  # Attribute

    address: CommonAddressRequest = Field(
        ...,
        description="Address composite (`thoroughfare`, `locatorDesignatorNumber` (optional), `locatorDesignatorLetter` (optional), `locatorDesignatorAddition` (optional), `postCode`, `postName`, `fullAddress`)",
    )  # Composite

    # 128 leaves room for legacy registration numbers. See docs/DATAMODEL_TECH.md, Activity.
    registration_number: str = Field(
        ...,
        alias="registrationNumber",
        min_length=1,
        max_length=128,
        description="Registration number of the address (max 128 chars)",
        examples=["REG0001"],
    )  # Attribute

    number_of_guests: int = Field(
        ...,
        alias="numberOfGuests",
        ge=1,
        le=1024,
        description="Number of guests (1-1024)",
        examples=[4],
    )  # Attribute

    # Elements validated against ISO 3166-1 alpha-3 country codes, plus the
    # sentinel "N/A" for unknown/unreported nationalities. Uppercase only.
    country_of_guests: list[CountryAlpha3OrNA] = Field(
        ...,
        alias="countryOfGuests",
        min_length=1,
        max_length=1024,
        description=(
            "Array of country codes of guests (1-1024; each element is ISO 3166-1 alpha-3 or 'N/A', uppercase only). "
            "Length must equal numberOfGuests: one element per guest. "
            "Guests from the same country repeat the code, e.g. ['NLD', 'NLD', 'NLD']. "
            "A guest whose country is unknown is 'N/A', e.g. ['NLD', 'DEU', 'N/A']."
        ),
        examples=[["NLD", "NLD", "DEU", "BEL"]],
    )  # Attribute

    # A field validator, not a model validator: the error then has loc
    # ["countryOfGuests"], the field to fix. A model validator gives no loc (null).
    @field_validator("country_of_guests")
    @classmethod
    def validate_guest_cardinality(
        cls, country_of_guests: list[str], info: ValidationInfo
    ) -> list[str]:
        """Enforce DATAMODEL class constraint: numberOfGuests == len(countryOfGuests)."""
        number_of_guests = info.data.get("number_of_guests")
        # numberOfGuests is declared first; when it is invalid, its own error suffices
        if number_of_guests is not None and len(country_of_guests) != number_of_guests:
            raise ValueError(
                f"numberOfGuests ({number_of_guests}) must equal the number of "
                f"elements in countryOfGuests ({len(country_of_guests)})"
            )
        return country_of_guests

    temporal: CommonTemporalRequest = Field(
        ...,
        description="Temporal composite (`startDatetime`, `endDatetime`), both in UTC with offset `Z` or `+00:00`",
    )  # Composite

    @property
    def validated_activity_id(self) -> str:
        """Return the normalized activity_id after bulk-service enrichment."""
        if not isinstance(self.activity_id, str):
            raise RuntimeError("activity_id should be set after normalization")
        return self.activity_id


class ActivityBulkCreate(ActivityRequest):
    """Validated activity payload enriched with technical IDs for bulk insert."""

    platform_technical_id: int
    area_technical_id: int
    created_at: datetime


@dataclass(frozen=True)
class ActivityFilters:
    """Optional filters for activity reads."""

    created_at_from: datetime | None = None
    created_at_to: datetime | None = None
    platform_id: str | None = None
    area_id: str | None = None
    competent_authority_id: str | None = None


# Field maximums mirror ActivityRequest, so clients can size their storage from the
# response contract.
class ActivityResponse(BaseModel):
    """Activity response schema."""

    model_config = ConfigDict(
        title="Activity.Response",
        from_attributes=True,
        populate_by_name=True,
    )

    activity_id: FunctionalId = Field(
        ...,
        serialization_alias="activityId",
        description="Functional ID identifying this activity",
        examples=["550e8400-e29b-41d4-a716-446655440000"],
    )  # Functional ID
    activity_name: str | None = Field(
        None,
        serialization_alias="activityName",
        max_length=64,
        description="Display name (optional) of the activity",
    )  # Functional name
    status: ActivityStatus = Field(
        ...,
        description="Lifecycle status of the activity: `finished` or `cancelled`.",
        examples=["finished", "cancelled"],
    )
    area_id: FunctionalId = Field(
        ...,
        serialization_alias="areaId",
        # The ORM model exposes a convenience property for the functional area ID.
        validation_alias="area_id_functional",
        description="Functional ID referencing the area where this activity took place (case-sensitive)",
        examples=[
            "58ff0814-3aa1-5019-9afb-3cd9f398602c",
            "58FF0814-3AA1-5019-9AFB-3CD9F398602C",
        ],
    )  # Functional ID reference
    area_name: str | None = Field(
        None,
        serialization_alias="areaName",
        max_length=64,
        description="Display name (optional) of the area where this activity took place",
    )  # Attribute
    competent_authority_id: FunctionalId = Field(
        ...,
        serialization_alias="competentAuthorityId",
        # The ORM model exposes a convenience property for the functional CA ID.
        validation_alias="competent_authority_id_functional",
        description="Functional ID referencing the competent authority that owns the area",
        examples=[
            "c4ac8ccf-a281-5789-bad7-28dfac20ca7f",
            "a30df3a7-7e38-534c-b9c0-7666bad077d2",
        ],
    )  # Attribute
    competent_authority_name: str | None = Field(
        None,
        serialization_alias="competentAuthorityName",
        max_length=64,
        description="Display name (optional) of the competent authority",
    )  # Attribute
    url: str = Field(
        ...,
        max_length=2048,
        description="URL of the originating listing/advertisement (max 2048 chars)",
    )  # Attribute
    address: CommonAddressResponse = Field(
        ...,
        description="Address composite (`thoroughfare`, `locatorDesignatorNumber` (optional), `locatorDesignatorLetter` (optional), `locatorDesignatorAddition` (optional), `postCode`, `postName`, `fullAddress`)",
    )  # Composite
    registration_number: str = Field(
        ...,
        serialization_alias="registrationNumber",
        max_length=128,
        description="Registration number of the address (max 128 chars)",
    )  # Attribute
    number_of_guests: int = Field(
        ...,
        serialization_alias="numberOfGuests",
        ge=1,
        le=1024,
        description="Number of guests (1-1024)",
    )  # Attribute
    country_of_guests: list[CountryAlpha3OrNA] = Field(
        ...,
        serialization_alias="countryOfGuests",
        min_length=1,
        max_length=1024,
        description=(
            "Array of country codes of guests (1-1024; each element is ISO 3166-1 alpha-3 or 'N/A'). "
            "Length equals numberOfGuests: one element per guest. "
            "Guests from the same country repeat the code, e.g. ['NLD', 'NLD', 'NLD']. "
            "A guest whose country is unknown is 'N/A', e.g. ['NLD', 'DEU', 'N/A']."
        ),
    )  # Attribute
    temporal: CommonTemporalResponse = Field(
        ..., description="Temporal composite (`startDatetime`, `endDatetime`)"
    )  # Composite
    platform_id: FunctionalId = Field(
        ...,
        serialization_alias="platformId",
        # The ORM model exposes a convenience property for the functional platform ID.
        validation_alias="platform_id_functional",
        description="Functional ID referencing the platform that owns the activity",
        examples=[
            "8e70f1e2-4c61-477b-89b8-0dbf25ab8b21",
            "227e07d4-37c4-4ceb-aa16-80346d258f6b",
        ],
    )  # Attribute
    platform_name: str | None = Field(
        None,
        serialization_alias="platformName",
        max_length=64,
        description="Display name (optional) of the platform",
    )  # Attribute
    created_at: datetime = Field(
        ...,
        serialization_alias="createdAt",
        description="Timestamp when this activity version was created (UTC)",
    )  # Attribute

    @model_serializer(mode="wrap")
    def _serialize_model(self, serializer, info):
        """Exclude optional name fields from response when they're None."""
        data = serializer(self)
        if data.get("activityName") is None:
            data.pop("activityName", None)
        if data.get("areaName") is None:
            data.pop("areaName", None)
        if data.get("competentAuthorityName") is None:
            data.pop("competentAuthorityName", None)
        return data


class ActivityListResponse(BaseModel):
    """List of activities for GET responses."""

    model_config = ConfigDict(title="Activity.ListResponse")

    activities: list[ActivityResponse] = Field(..., description="List of activities")


class ActivityCountResponse(BaseModel):
    """Count of activities response schema."""

    model_config = ConfigDict(title="Activity.CountResponse")

    count: int = Field(
        ...,
        ge=0,
        description="Total number of activity records",
        examples=[42],
    )  # Attribute
