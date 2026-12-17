"""Freeze the OpenAPI contract for each API domain.

If the public API contract changes intentionally, refresh the committed snapshots
with `make api-snapshot-update` from `backend/Makefile` and review the diff.
"""

from __future__ import annotations

import difflib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from app.api.common import openapi as openapi_module
from app.api.domain_registry import (
    AMA_V1,
    AMA_V2,
    AUTH_V1,
    AUTH_V2,
    CA_V1,
    CA_V2,
    LMA_V2,
    LSA_V2,
    STA_V1,
    STA_V2,
    STR_V1,
    STR_V2,
    ApiDomain,
)
from app.api.domains.ama.v1 import app_ama_v1
from app.api.domains.ama.v2 import app_ama_v2
from app.api.domains.auth.v1 import app_auth_v1
from app.api.domains.auth.v2 import app_auth_v2
from app.api.domains.ca.v1 import app_ca_v1
from app.api.domains.ca.v2 import app_ca_v2
from app.api.domains.lma.v2 import app_lma_v2
from app.api.domains.lsa.v2 import app_lsa_v2
from app.api.domains.sta.v1 import app_sta_v1
from app.api.domains.sta.v2 import app_sta_v2
from app.api.domains.str.v1 import app_str_v1
from app.api.domains.str.v2 import app_str_v2

if TYPE_CHECKING:
    from fastapi import FastAPI

FIXTURES_DIR = Path(__file__).with_name("fixtures")
PLACEHOLDER_VERSION = "<frozen-version>"
PLACEHOLDER_TOKEN_URL = "<token-url>"

DOMAIN_APPS: dict[str, FastAPI] = {
    "auth_v1": app_auth_v1,
    "auth_v2": app_auth_v2,
    "ca_v1": app_ca_v1,
    "ca_v2": app_ca_v2,
    "str_v1": app_str_v1,
    "str_v2": app_str_v2,
    "lsa_v2": app_lsa_v2,
    "lma_v2": app_lma_v2,
    "ama_v1": app_ama_v1,
    "ama_v2": app_ama_v2,
    "sta_v1": app_sta_v1,
    "sta_v2": app_sta_v2,
}

DOMAIN_STATUS_APPS: tuple[tuple[ApiDomain, FastAPI], ...] = (
    (AUTH_V1, app_auth_v1),
    (AUTH_V2, app_auth_v2),
    (CA_V1, app_ca_v1),
    (CA_V2, app_ca_v2),
    (STR_V1, app_str_v1),
    (STR_V2, app_str_v2),
    (LSA_V2, app_lsa_v2),
    (LMA_V2, app_lma_v2),
    (AMA_V1, app_ama_v1),
    (AMA_V2, app_ama_v2),
    (STA_V1, app_sta_v1),
    (STA_V2, app_sta_v2),
)


def snapshot_path(domain: str) -> Path:
    return FIXTURES_DIR / f"openapi_{domain}.snapshot.json"


def _normalized_openapi(app: FastAPI) -> dict[str, Any]:
    """Return the schema with environment-derived values normalized.

    Snapshots capture the full, client-credentials-enabled contract (the OAuth2
    Authorize flow that non-production environments serve). The Bearer-only variant
    served when ``CLIENT_SECRET_AUTH_ENABLED`` is false is covered separately in
    ``tests/test_openapi_and_security_utils.py``, so the flag is forced on here to keep
    the frozen contract independent of the ambient setting.
    """
    original_flag = openapi_module.settings.CLIENT_SECRET_AUTH_ENABLED
    openapi_module.settings.CLIENT_SECRET_AUTH_ENABLED = True
    app.openapi_schema = None
    try:
        schema = app.openapi()
    finally:
        openapi_module.settings.CLIENT_SECRET_AUTH_ENABLED = original_flag
        app.openapi_schema = None

    schema["info"]["version"] = PLACEHOLDER_VERSION

    security_schemes = schema.get("components", {}).get("securitySchemes", {})
    for scheme in security_schemes.values():
        client_credentials = scheme.get("flows", {}).get("clientCredentials", {})
        if "tokenUrl" in client_credentials:
            client_credentials["tokenUrl"] = PLACEHOLDER_TOKEN_URL

    return schema


def _serialize_openapi(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def _expand_for_diff(text: str) -> str:
    """Expand \\n inside JSON strings into real newlines for readable diffs."""
    result = []
    for line in text.splitlines():
        if "\\n" in line:
            indent = len(line) - len(line.lstrip())
            result.append(line.replace("\\n", "\n" + " " * (indent + 2)))
        else:
            result.append(line)
    return "\n".join(result)


def write_openapi_snapshots() -> list[Path]:
    """Write the normalized snapshots whose content changed. Returns those paths."""
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    changed = []
    for domain, app in DOMAIN_APPS.items():
        path = snapshot_path(domain)
        content = _serialize_openapi(_normalized_openapi(app))
        if path.exists() and path.read_text() == content:
            continue
        path.write_text(content)
        changed.append(path)
    return changed


def report_openapi_snapshots() -> str:
    """Write the snapshots and describe what changed. Entry point for `make api-snapshot-update`."""
    changed = write_openapi_snapshots()
    if not changed:
        return "✅ OpenAPI snapshot already up to date, no changes made"

    names = ", ".join(path.name for path in changed)

    return (
        f"✅ OpenAPI snapshot updated ({len(changed)} of {len(DOMAIN_APPS)}): {names}"
    )


@pytest.mark.parametrize("domain", list(DOMAIN_APPS.keys()))
def test_openapi_schema_is_frozen(domain: str) -> None:
    """Detect unreviewed changes in the committed OpenAPI contract snapshot."""
    path = snapshot_path(domain)
    app = DOMAIN_APPS[domain]
    expected = path.read_text()
    actual = _serialize_openapi(_normalized_openapi(app))

    if actual != expected:
        diff = "\n".join(
            difflib.unified_diff(
                _expand_for_diff(expected).splitlines(),
                _expand_for_diff(actual).splitlines(),
                fromfile=f"snapshot ({domain})",
                tofile=f"current ({domain})",
                lineterm="",
            )
        )
        banner = "=" * 72
        # First line is visible in `make test` (--tb=line); full diff shows in `make test-verbose`
        pytest.fail(
            f"OpenAPI schema for {domain} changed. "
            "Run `make test-verbose` to see the diff, or `make api-snapshot-update` to refresh."
            f"\n\n{banner}\n  OpenAPI diff: {domain}\n{banner}\n\n{diff}\n\n{banner}"
        )


@pytest.mark.parametrize(
    "domain,app",
    DOMAIN_STATUS_APPS,
    ids=[domain.label for domain, _app in DOMAIN_STATUS_APPS],
)
def test_openapi_description_contains_api_status(
    domain: ApiDomain, app: FastAPI
) -> None:
    """Detail docs expose each API domain status through the OpenAPI description."""
    description = app.openapi()["info"]["description"]

    assert f"Status: {domain.status}" in description
