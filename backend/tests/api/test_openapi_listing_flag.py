"""Verify that every served listing document explains each listing flag code."""

import pytest
from app.api.domains.ca.v2 import app_ca_v2
from app.api.domains.lma.v2 import app_lma_v2
from app.api.domains.lsa.v2 import app_lsa_v2
from app.api.domains.sta.v2 import app_sta_v2
from app.api.domains.str.v2 import app_str_v2
from app.enums import LISTING_FLAG_MEANINGS, ListingFlag


def test_every_flag_has_a_meaning():
    assert set(LISTING_FLAG_MEANINGS) == set(ListingFlag)


@pytest.mark.parametrize(
    "app",
    [app_ca_v2, app_str_v2, app_lsa_v2, app_lma_v2, app_sta_v2],
    ids=["ca_v2", "str_v2", "lsa_v2", "lma_v2", "sta_v2"],
)
def test_listing_flag_schema_lists_each_code_with_its_meaning(app):
    description = app.openapi()["components"]["schemas"]["ListingFlag"]["description"]

    for flag, meaning in LISTING_FLAG_MEANINGS.items():
        assert f"- `{flag.value}`: {meaning}" in description
    # A repository path is no help to a client, the docs are named instead
    assert "docs/" not in description
