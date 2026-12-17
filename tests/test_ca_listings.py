#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "httpx>=0.28.1",
# ]
# ///
"""CA listing endpoints (random checks): acknowledged listings in the authority's own areas.

The CA bearer token is loaded from ./tmp/.bearer_token. The fixture listing is made
acknowledged with the STR and LSA client credentials from the environment.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
SHAPEFILE_PATH = REPO_ROOT / "test-data" / "shapefiles" / "Amsterdam.zip"
BEARER_TOKEN_FILE = Path(os.getenv("TOKEN_FILE", "tmp/.bearer_token"))
AUTH_API_VERSION = "v1"
STATUS_FILTER = "acknowledged"
STR_API_VERSION = "v2"
LSA_API_VERSION = "v2"

ADDRESS = {
    "thoroughfare": "Prinsengracht",
    "locatorDesignatorNumber": 263,
    "postCode": "1016GV",
    "postName": "Amsterdam",
    "fullAddress": "Prinsengracht 263, 1016GV Amsterdam",
}


def as_uuid(name: str) -> str:
    """Return the UUIDv5 of a readable test name: a new functional ID must be a UUID."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


@dataclass
class TestStats:
    total: int = 0
    passed: int = 0
    failed: int = 0


def env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        print(f"Error: {name} environment variable is not set")
        sys.exit(1)
    return value


def compact_json(data: Any) -> str:
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


# Log form of a response body: a collection becomes its item count (lists grow
# with "keep" runs), anything else is cut at `limit` characters.
COLLECTION_KEYS = ("activities", "areas", "listings")


def brief(data: Any, limit: int = 300) -> str:
    if isinstance(data, dict):
        counts = [f"{key}: {len(data[key])} items" for key in COLLECTION_KEYS if isinstance(data.get(key), list)]
        if counts:
            return ", ".join(counts)
    text = compact_json(data)
    return text if len(text) <= limit else f"{text[:limit]}..."


# One list call returns one page: at most PAGE_LIMIT items (the default and max limit).
# A filtered set that is larger (e.g. after "keep" runs) has count > list length.
PAGE_LIMIT = 1000


def load_bearer_token() -> str:
    if BEARER_TOKEN_FILE.exists():
        print(f"Loaded BEARER_TOKEN from {BEARER_TOKEN_FILE}")
        return BEARER_TOKEN_FILE.read_text(encoding="utf-8").strip()
    print(f"No {BEARER_TOKEN_FILE} file found")
    return ""


def auth_token(client: httpx.Client, base_url: str, client_id: str, client_secret: str) -> str:
    response = client.post(
        f"{base_url}/api/auth/{AUTH_API_VERSION}/token",
        data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        body = response.json()
    except json.JSONDecodeError:
        body = {}
    return str(body.get("access_token", ""))


def call(client: httpx.Client, method: str, url: str, token: str, **kwargs: Any) -> tuple[int, Any]:
    response = client.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    try:
        body = response.json()
    except json.JSONDecodeError:
        body = {"raw": response.text}
    return response.status_code, body


def mark(stats: TestStats, ok: bool, passed_message: str, failed_message: str) -> None:
    stats.total += 1
    if ok:
        print(passed_message)
        stats.passed += 1
    else:
        print(failed_message)
        stats.failed += 1


def first_listing(body: Any) -> dict[str, Any]:
    results = body.get("results") if isinstance(body, dict) else None
    return (results[0].get("listing") or {}) if isinstance(results, list) and results else {}


def fail_fixture(step: str, code: int, body: Any) -> None:
    print(f"ERROR: Fixture {step} failed (HTTP {code}): {compact_json(body)[:300]}", file=sys.stderr)
    sys.exit(1)


def create_acknowledged_listing(client: httpx.Client, base_url: str, api: str, ca_token: str, str_token: str, lsa_token: str) -> str:
    """Walk one listing to `acknowledged` in a new CA area, so the sample tests always have data.

    The chain is the one that `test_lsa_listings.py` tests: STR submits, LSA flags, STR acknowledges.
    """
    stamp = int(time.time() * 1000)
    area_id = as_uuid(f"sdep-test-ca-listing-area-{stamp}")
    listing_id = as_uuid(f"sdep-test-ca-listing-{stamp}")
    with SHAPEFILE_PATH.open("rb") as shapefile:
        response = client.post(
            f"{api}/areas",
            headers={"Authorization": f"Bearer {ca_token}"},
            data={"areaId": area_id, "regulation": "listing"},
            files={"file": ("Amsterdam.zip", shapefile, "application/zip")},
        )
    if response.status_code != 201:
        fail_fixture("area", response.status_code, response.text)

    str_api = f"{base_url}/api/str/{STR_API_VERSION}"
    item = {"listingId": listing_id, "areaId": area_id, "url": f"http://example.com/{listing_id}", "address": ADDRESS, "declaredAsShortTermRental": True}
    code, body = call(client, "POST", f"{str_api}/listings/bulk", str_token, json={"listings": [item]})
    submitted = first_listing(body)
    if code != 201:
        fail_fixture("submit", code, body)

    screening = {"platformId": submitted.get("platformId"), "listingId": listing_id, "createdAt": submitted.get("createdAt"), "flags": ["UNK"]}
    code, body = call(client, "POST", f"{base_url}/api/lsa/{LSA_API_VERSION}/listing-screenings/bulk", lsa_token, json={"screenings": [screening]})
    screened = first_listing(body)
    if code != 201 or screened.get("status") != "flagged":
        fail_fixture("screening", code, body)

    acknowledgement = {"listingId": listing_id, "createdAt": screened.get("createdAt")}
    code, body = call(client, "POST", f"{str_api}/listing-acknowledgements/bulk", str_token, json={"acknowledgements": [acknowledgement]})
    if code != 201 or first_listing(body).get("status") != "acknowledged":
        fail_fixture("acknowledgement", code, body)
    print(f"Fixture area: {area_id}; acknowledged listing: {listing_id}")
    return area_id


def main() -> int:
    base_url = env("BACKEND_BASE_URL")
    api_version = os.getenv("API_VERSION", "v2")
    bearer_token = load_bearer_token()
    api = f"{base_url}/api/ca/{api_version}"
    print(f"Testing CA listing endpoints at: {api}/listings")
    print()
    stats = TestStats()

    with httpx.Client(timeout=30.0) as client:
        str_token = auth_token(client, base_url, env("STR_CLIENT_ID"), env("STR_CLIENT_SECRET"))
        lsa_token = auth_token(client, base_url, env("LSA_CLIENT_ID"), env("LSA_CLIENT_SECRET"))
        if not (str_token and lsa_token):
            print("ERROR: Failed to get STR or LSA token for fixture creation", file=sys.stderr)
            return 1
        fixture_area = create_acknowledged_listing(client, base_url, api, bearer_token, str_token, lsa_token)
        print()

        print("Test 1: Count listings (GET /listings/count)")
        print("------------------------------------------------")
        code, body = call(client, "GET", f"{api}/listings/count", bearer_token)
        count = body.get("count") if isinstance(body, dict) else None
        print(f"HTTP Status: {code}: {brief(body)}")
        mark(stats, code == 200 and isinstance(count, int) and count >= 0, f"Test 1 passed: Count is valid ({count})", f"Test 1 failed: Expected 200 with count >= 0, got {code}")
        print()

        print("Test 2: Get listings, at most 1 with limit=1 (GET /listings?limit=1)")
        print("------------------------------------------------")
        code, body = call(client, "GET", f"{api}/listings", bearer_token, params={"limit": 1})
        items = body.get("listings") if isinstance(body, dict) else None
        print(f"HTTP Status: {code}: {brief(body)}")
        mark(stats, code == 200 and isinstance(items, list) and len(items) == 1, "Test 2 passed: One listing returned", f"Test 2 failed: Expected 200 with one listing, got {code}")
        print()

        print("Test 3: The fixture listing matches the fixed scope and carries the listing fields")
        print("------------------------------------------------")
        code, body = call(client, "GET", f"{api}/listings", bearer_token, params={"areaId": fixture_area})
        items = body.get("listings") if isinstance(body, dict) else None
        sample = items[0] if code == 200 and items else None
        if sample is None:
            mark(stats, False, "", f"Test 3 failed: Fixture listing not visible to the CA (HTTP {code}): {brief(body)}")
        else:
            fields = ("listingId", "status", "flags", "areaId", "competentAuthorityId", "platformId", "submittedAt", "createdAt", "declaredAsShortTermRental")
            missing = [f for f in fields if f not in sample]
            scope_ok = STATUS_FILTER is None or sample.get("status") == STATUS_FILTER
            mark(stats, not missing and scope_ok, "Test 3 passed: Listing fields present, scope respected", f"Test 3 failed: missing {missing}, status {sample.get('status')}")
        print()

        print("Test 4: Filters narrow the result (areaId, flags, createdAtFrom/To; /count matches list length)")
        print("------------------------------------------------")
        if sample is None:
            mark(stats, False, "", "Test 4 failed: No fixture listing (see Test 3)")
        else:
            params = {"areaId": sample.get("areaId"), "createdAtFrom": sample.get("createdAt"), "createdAtTo": sample.get("createdAt")}
            if sample.get("flags"):
                params["flags"] = ",".join(sample["flags"])
            code, body = call(client, "GET", f"{api}/listings", bearer_token, params=params)
            code_count, count_body = call(client, "GET", f"{api}/listings/count", bearer_token, params=params)
            items = body.get("listings") if isinstance(body, dict) else None
            print(f"HTTP Status: list {code} (returned={len(items) if isinstance(items, list) else items}), count {code_count} ({brief(count_body)})")
            ok = (
                code == 200 and code_count == 200 and isinstance(items, list) and bool(items)
                and all(i.get("areaId") == sample.get("areaId") for i in items)
                and any(i.get("listingId") == sample.get("listingId") for i in items)
                and isinstance(count_body.get("count"), int) and len(items) == min(count_body["count"], PAGE_LIMIT)
            )
            mark(stats, ok, "Test 4 passed: Filtered listings match, sample included, count matches length", f"Test 4 failed: {compact_json(body)[:200]}")
        print()

        print("Test 5: An unknown flag code is rejected (400)")
        print("------------------------------------------------")
        code, body = call(client, "GET", f"{api}/listings", bearer_token, params={"flags": "NOPE"})
        print(f"HTTP Status: {code}: {brief(body)}")
        mark(stats, code == 400, "Test 5 passed: 400 for an unknown flag code", f"Test 5 failed: Expected 400, got {code}")
        print()

        print("Test 6: POST /listings returns 405 Method Not Allowed (read-only)")
        print("------------------------------------------------")
        code, body = call(client, "POST", f"{api}/listings", bearer_token, json={})
        print(f"HTTP Status: {code}")
        mark(stats, code == 405, "Test 6 passed: POST is rejected with 405", f"Test 6 failed: Expected 405, got {code}")
        print()

        print("Test 7: STR token gets 403 Forbidden (role isolation)")
        print("------------------------------------------------")
        code, body = call(client, "GET", f"{api}/listings/count", str_token)
        print(f"HTTP Status: {code}")
        mark(stats, code == 403, "Test 7 passed: Other role is refused with 403", f"Test 7 failed: Expected 403, got {code}")
        print()

    print("=======================================")
    print("Test Summary (CA listings):")
    print(f"  Total:  {stats.total}")
    print(f"  Passed: {stats.passed} OK")
    print(f"  Failed: {stats.failed} FAIL")
    print("=======================================")
    if stats.failed == 0:
        print("All CA listing tests passed!")
        return 0
    print("Some CA listing tests failed!")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
