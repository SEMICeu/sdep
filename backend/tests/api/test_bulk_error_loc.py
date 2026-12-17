"""Every bulk item error names the field to fix: no `loc: null` for a cross-field check."""

import pytest
from app.schemas.activity import ActivityRequest
from app.schemas.address import CommonAddressRequest
from app.schemas.listing import (
    ListingAcknowledgementRequest,
    ListingRequest,
    ListingScreeningRequest,
)
from app.schemas.temporal import CommonTemporalRequest
from pydantic import BaseModel, ValidationError

# The request schemas that a bulk item is validated against, nested parts included
ITEM_SCHEMAS: tuple[type[BaseModel], ...] = (
    ActivityRequest,
    ListingRequest,
    ListingScreeningRequest,
    ListingAcknowledgementRequest,
    CommonAddressRequest,
    CommonTemporalRequest,
)


@pytest.mark.parametrize("schema", ITEM_SCHEMAS, ids=lambda s: s.__name__)
def test_item_schemas_have_no_model_validator(schema: type[BaseModel]) -> None:
    """A model validator reports its error without a field (loc null).

    Use a field validator on the field to fix instead, see validate_guest_cardinality.
    """
    assert not schema.__pydantic_decorators__.model_validators


def test_guest_count_mismatch_points_at_country_of_guests() -> None:
    with pytest.raises(ValidationError) as caught:
        ActivityRequest.model_validate(
            {
                "areaId": "a",
                "url": "https://example.com/1",
                "address": {
                    "street": "Main",
                    "number": 1,
                    "postalCode": "1000AA",
                    "city": "Amsterdam",
                    "country": "NLD",
                },
                "numberOfGuests": 3,
                "countryOfGuests": ["NLD", "DEU"],
                "temporal": {
                    "startDatetime": "2025-01-01T10:00:00Z",
                    "endDatetime": "2025-01-02T10:00:00Z",
                },
            }
        )

    errors = [e for e in caught.value.errors() if "numberOfGuests (3)" in e["msg"]]
    assert len(errors) == 1
    assert errors[0]["loc"] == ("countryOfGuests",)
