"""Shared enumerations."""

from __future__ import annotations

from enum import StrEnum


class Regulation(StrEnum):
    """Regulation type for an area: 'listing', 'activity', or 'all' (covers both)."""

    listing = "listing"
    activity = "activity"
    all = "all"

    def covers(self, required: Regulation) -> bool:
        """True when this regulation asks for `required` data; `all` covers both."""
        return self in (required, Regulation.all)

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        json_schema = handler(core_schema)
        json_schema["title"] = "Common.Regulation"
        return json_schema


class ActivityStatus(StrEnum):
    """Lifecycle status for an activity record."""

    finished = "finished"
    cancelled = "cancelled"

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        json_schema = handler(core_schema)
        json_schema["title"] = "Activity.Status"
        return json_schema


class ListingStatus(StrEnum):
    """Lifecycle status for a listing (random check) record."""

    pending = "pending"
    clear = "clear"
    flagged = "flagged"
    acknowledged = "acknowledged"

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        json_schema = handler(core_schema)
        json_schema["title"] = "Listing.Status"
        return json_schema


class ListingFlag(StrEnum):
    """Flag code raised by listing screening, see docs/LISTING_TECH.md "Flag codes"."""

    ABS = "ABS"  # Absent registration number
    UNK = "UNK"  # Unknown registration number
    EXP = "EXP"  # Expired registration number
    MIS = "MIS"  # Mismatched address
    NPR = "NPR"  # Not a private residence
    UNX = "UNX"  # Unexpected registration number
    UDS = "UDS"  # Undeclared short-term rental

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        json_schema = handler(core_schema)
        json_schema["title"] = "Listing.Flag"
        # One line per code, so a client reads the meaning in the spec itself
        lines = [f"- `{flag.value}`: {LISTING_FLAG_MEANINGS[flag]}" for flag in cls]
        json_schema["description"] = (
            "Flag code raised by listing screening:\n\n"
            + "\n".join(lines)
            + "\n\nThe decision table is in the listing technical documentation, "
            'section "Flag codes".'
        )
        return json_schema


# Meaning per flag code, from the decision table in docs/LISTING_TECH.md "Flag codes"
LISTING_FLAG_MEANINGS: dict[ListingFlag, str] = {
    ListingFlag.ABS: "absent registration number, the listing is declared as "
    "short-term rental but has no registration number",
    ListingFlag.UNK: "unknown registration number, the number is not in the register",
    ListingFlag.EXP: "expired registration number, the number is known but no longer valid",
    ListingFlag.MIS: "mismatched address, the address does not match the registration",
    ListingFlag.NPR: "not a private residence, the registered address is not a private residence",
    ListingFlag.UNX: "unexpected registration number, the listing has a number but is not "
    "declared as short-term rental",
    ListingFlag.UDS: "undeclared short-term rental, the listing is not declared and has no "
    "number, but its address is a private residence",
}
