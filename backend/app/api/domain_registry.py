"""API domain metadata registry."""

import posixpath
from dataclasses import dataclass
from html import escape
from typing import Literal

from app.config import settings

# Lifecycle, see docs/API_TECH.md "Design": N goes alpha -> beta -> stable, N-1 goes
# stable -> deprecated. "deprecated" is added once the first version retires; the
# signals it drives are in docs/API_TECH.md "Implementation (deprecations)".
ApiStatus = Literal["stable", "beta", "alpha"]
# EU-harmonized: common to every SDEP implementation. Country-specific: guidance only,
# may differ per Member State (this one is SDEP-NL).
ApiScope = Literal["eu-harmonized", "country-specific"]
# Landing page section a domain version is listed in, see API_GROUPS.
ApiGroup = Literal["authentication", "activities", "authentication-v2", "listings"]

# Landing page groups, in display order: (scope, heading, one-line note).
API_SCOPES: tuple[tuple[ApiScope, str, str], ...] = (
    (
        "eu-harmonized",
        "EU-harmonized",
        "Common to all SDEP implementations in EU Member States.",
    ),
    (
        "country-specific",
        "Country-specific",
        "Implemented for SDEP-NL. This may differ per Member State, but can be used "
        "for guidance and as a reference implementation.",
    ),
)

# Landing page sections, in display order: (group, heading). The heading starts with the
# major version of its domains (checked by the registry tests). The scope groups above
# repeat inside each section.
API_GROUPS: tuple[tuple[ApiGroup, str], ...] = (
    ("authentication", "v1 (authentication)"),
    ("activities", "v1 (activities)"),
    # One major version per group, so Auth v2 gets its own section
    ("authentication-v2", "v2 (authentication)"),
    ("listings", "v2 (activities and listings)"),
)

# OpenAPI specification version every sub-app emits, shown once as a badge in the docs
# landing page header. Bound to the served contract by the registry tests.
OAS_VERSION = "3.1"

# Published location of the generated version diff (see docs/API_DIFF_TECH.md).
VERSION_DIFF_URL = "https://github.com/SEMICeu/sdep/blob/main/docs/API_DIFF_TECH.md"


def _change_order(change: str) -> int:
    """One order for every version: renames, shared v2 items, then the version's own."""
    if change.startswith("Renames `operationId`"):
        return 0
    if change in V2_SHARED_CHANGES:
        return 1 + V2_SHARED_CHANGES.index(change)
    return 1 + len(V2_SHARED_CHANGES)


def _changes_list(title: str, changes: tuple[str, ...]) -> str:
    ordered = sorted(
        changes, key=_change_order
    )  # Stable: keeps the order within a group
    items = "\n".join(f"- {change}" for change in (ordered or ["None"]))
    return f"{title}:\n\n{items}"


def _changes_note(
    previous_label: str, breaking: tuple[str, ...], non_breaking: tuple[str, ...]
) -> str:
    return (
        _changes_list(f"Changes from {previous_label} (breaking)", breaking)
        + "\n\n"
        + _changes_list(f"Changes from {previous_label} (non-breaking)", non_breaking)
    )


# The rule that every v2 contract changes, see docs/API_TECH.md "OpenAPI compliance"
V2_ROLES = (
    "The OpenAPI document names the required roles per operation (all generated "
    "clients must be regenerated)"
)
# Spec-only, see ApiDomain.declare_headers
V2_HEADERS = (
    "Declares the `API-Version`, `X-Request-ID` and `Retry-After` response headers, "
    "which v1 sends too"
)
V2_SHARED_CHANGES = (V2_ROLES, V2_HEADERS)


@dataclass(frozen=True)
class ApiDomain:
    label: str
    # The acronym spelled out, e.g. "Short-Term Rental Platform" for STR: the landing page
    # one-liner. Must equal the docs/DEFINITIONS.md heading when the acronym is defined
    # there, casing aside (checked by the docs-consistency gate).
    name: str
    root_path: str
    title: str
    description: str
    status: ApiStatus
    scope: ApiScope
    group: ApiGroup
    # Cross-version links, given as root paths and resolved lazily against API_DOMAINS so a
    # sibling's label and status are never duplicated in this version's text.
    supersedes_path: str | None = None
    superseded_by_path: str | None = None
    # What this version changes relative to the version it supersedes, one item per
    # change, split by "Classes of change" in docs/API_TECH.md. Rendered as two bulleted
    # lists at the top of the OpenAPI description (see version_note).
    breaking_changes: tuple[str, ...] = ()
    non_breaking_changes: tuple[str, ...] = ()
    diff_url: str | None = None
    # Malware found in an upload is `malware_detected` instead of `validation_error`.
    # New in the v2 contracts, v1 keeps its type (see docs/API_TECH.md "Client errors").
    malware_detected_type: bool = False
    # Required roles per operation on a bearer scheme in the OpenAPI document
    # (OpenAPI 3.1 Security Requirement Object). New in the v2 contracts.
    declare_roles: bool = False
    # Declares `API-Version`, `X-Request-ID` and `Retry-After` in the OpenAPI document.
    # Every version sends them, only the v2 contracts declare them (harmonized), see
    # docs/API_TECH.md "Response headers".
    declare_headers: bool = False
    # A trailing slash returns 404 (NLgov `/core/no-trailing-slash`, see docs/API_TECH.md).
    # Auth, CA and STR v1 were frozen with the redirect and keep it, so no client breaks.
    redirect_slashes: bool = False

    @property
    def acronym(self) -> str:
        """The domain acronym as used in the label, e.g. "STR" for "STR v1"."""
        return self.label.split()[0]

    @property
    def major(self) -> int:
        """The major version from the root path, e.g. 2 for "/api/str/v2"."""
        return int(self.root_path.rsplit("/v", 1)[1])

    @property
    def docs_path(self) -> str:
        return f"{self.root_path}/docs"

    @property
    def openapi_path(self) -> str:
        return f"{self.root_path}/openapi.json"

    @property
    def supersedes(self) -> ApiDomain | None:
        return _resolve(self.supersedes_path)

    @property
    def superseded_by(self) -> ApiDomain | None:
        return _resolve(self.superseded_by_path)

    @property
    def version_note(self) -> str:
        """Cross-version pointer, shown at the top of Swagger UI via the OpenAPI description.

        A version that supersedes another lists its breaking and non-breaking changes,
        "None" when a list is empty. The first version of a domain above v1 says so.
        """
        previous = self.supersedes
        if previous is not None:
            return _changes_note(
                self._link_to(previous),
                self.breaking_changes,
                self.non_breaking_changes,
            )

        successor = self.superseded_by
        if successor is not None:
            return f"Superseded by {self._link_to(successor)} ({successor.status})."

        # The first version of a domain above v1 (e.g. LSA v2): no previous version
        if self.major >= 2 and not self.supersedes_path and not self.superseded_by_path:
            first = (f"None, {self.acronym} starts at v{self.major}",)
            return _changes_note(f"{self.acronym} v{self.major - 1}", first, first)

        return ""

    def _link_to(self, other: ApiDomain) -> str:
        """Markdown link to the Swagger UI page of another version."""
        # Relative to this version's Swagger UI page, so it works under any host
        href = posixpath.relpath(other.docs_path, posixpath.dirname(self.docs_path))
        return f"[{other.label}]({href})"

    @property
    def description_with_status(self) -> str:
        # Separate paragraphs, so Swagger UI renders the change list as a list
        parts = (self.description, f"Status: {self.status}.", self.version_note)
        return "\n\n".join(part for part in parts if part)

    @property
    def html(self) -> str:
        status = escape(self.status)
        diff_link = (
            "\n      &nbsp;|&nbsp;\n"
            f'      <a href="{escape(self.diff_url)}">Version diff</a>'
            if self.diff_url
            else ""
        )

        return (
            '    <div class="version">\n'
            f'      <a href="{escape(self.docs_path)}">{escape(self.label)}</a>\n'
            f'      <span class="status status-{status}">{status}</span>\n'
            "      &nbsp;|&nbsp;\n"
            f'      <a href="{escape(self.openapi_path)}">OpenAPI JSON</a>'
            f"{diff_link}\n"
            f'      <span class="name">{escape(self.name)}</span>\n'
            "    </div>"
        )


AUTH_V1 = ApiDomain(
    label="Auth v1",
    name="Authentication",
    root_path="/api/auth/v1",
    title="SDEP - Auth API",
    description=(
        "Authentication endpoints for machine-to-machine OAuth 2.0 Client Credentials flow "
        "via Keycloak."
    ),
    status="stable",
    redirect_slashes=True,
    scope="eu-harmonized",
    group="authentication",
    superseded_by_path="/api/auth/v2",
)

AUTH_V2 = ApiDomain(
    label="Auth v2",
    name="Authentication",
    root_path="/api/auth/v2",
    title="SDEP - Auth API",
    description=(
        "Authentication endpoints for machine-to-machine OAuth 2.0 Client Credentials flow "
        "via Keycloak."
    ),
    status="alpha",
    scope="eu-harmonized",
    group="authentication-v2",
    supersedes_path="/api/auth/v1",
    breaking_changes=(
        "`POST /token` requires `kid` (key ID) in the header of a client-signed JWT "
        "(to support key rotation), and returns 400 without it",
        "`POST /token` requires `grant_type=client_credentials`, and returns 400 "
        "without it",
    ),
    non_breaking_changes=(
        "Renames `operationId` `post_auth_token` to `postAuthTokenV2` (all generated "
        "clients must be regenerated)",
        V2_HEADERS,
    ),
    diff_url=VERSION_DIFF_URL,
    malware_detected_type=True,
    declare_headers=True,
)

CA_V1 = ApiDomain(
    label="CA v1",
    name="Competent Authority",
    root_path="/api/ca/v1",
    title="SDEP - Competent Authority (CA) API",
    description=(
        "Endpoints for competent authorities to manage areas and to view activities."
    ),
    status="stable",
    redirect_slashes=True,
    scope="country-specific",
    group="activities",
    superseded_by_path="/api/ca/v2",
)

CA_V2 = ApiDomain(
    label="CA v2",
    name="Competent Authority",
    root_path="/api/ca/v2",
    title="SDEP - Competent Authority (CA) API",
    description=(
        "Endpoints for competent authorities to manage areas, to view activities and "
        "platforms, and to view acknowledged listings (random checks)."
    ),
    status="alpha",
    scope="country-specific",
    group="listings",
    supersedes_path="/api/ca/v1",
    breaking_changes=(
        "Malware found on `POST /areas` has its own error type, `malware_detected`",
    ),
    non_breaking_changes=(
        "Renames `operationId` `getActivityByCompetentAuthority`, `countActivities` and "
        "`getOwnAreas` to `...V2` (all generated clients must be regenerated)",
        V2_ROLES,
        V2_HEADERS,
        "Adds `GET /listings` and `GET /listings/count` (acknowledged listings in "
        "own areas, random checks)",
        "Adds `GET /platforms` and `GET /platforms/count`",
    ),
    diff_url=VERSION_DIFF_URL,
    malware_detected_type=True,
    declare_headers=True,
    declare_roles=True,
)

STR_V1 = ApiDomain(
    label="STR v1",
    name="Short-Term Rental Platform",
    root_path="/api/str/v1",
    title="SDEP - Short-Term Rental Platform (STR) API",
    description=(
        "Endpoints for short-term rental platforms to view areas and to submit activities."
    ),
    status="stable",
    redirect_slashes=True,
    scope="eu-harmonized",
    group="activities",
    superseded_by_path="/api/str/v2",
)

STR_V2 = ApiDomain(
    label="STR v2",
    name="Short-Term Rental Platform",
    root_path="/api/str/v2",
    title="SDEP - Short-Term Rental Platform (STR) API",
    description=(
        "Endpoints for short-term rental platforms to view areas, to submit and "
        "acknowledge listings (random checks), and to submit activities."
    ),
    status="alpha",
    scope="eu-harmonized",
    group="listings",
    supersedes_path="/api/str/v1",
    non_breaking_changes=(
        "Renames `operationId` `getAreas` and `postActivitiesBulk` to `...V2` (all "
        "generated clients must be regenerated)",
        V2_ROLES,
        V2_HEADERS,
        "Adds the listing endpoints for random checks: `POST /listings/bulk`, "
        "`GET /listings`, `GET /listings/count`, `POST /listing-acknowledgements/bulk`",
    ),
    diff_url=VERSION_DIFF_URL,
    malware_detected_type=True,
    declare_headers=True,
    declare_roles=True,
)

LSA_V2 = ApiDomain(
    label="LSA v2",
    name="Listing Screening Authority",
    root_path="/api/lsa/v2",
    title="SDEP - Listing Screening Authority (LSA) API",
    description=(
        "Endpoints for the listing screening authority to retrieve submitted listings and to "
        "submit screening results (random checks), and to view platforms, competent "
        "authorities and areas."
    ),
    status="alpha",
    scope="country-specific",
    group="listings",
    malware_detected_type=True,
    declare_headers=True,
    declare_roles=True,
)

LMA_V2 = ApiDomain(
    label="LMA v2",
    name="Listing Monitoring Authority",
    root_path="/api/lma/v2",
    title="SDEP - Listing Monitoring Authority (LMA) API",
    description=(
        "Read-only endpoints for the listing monitoring authority to view all "
        "listings (random checks) in every lifecycle status, and to view platforms, "
        "competent authorities and areas."
    ),
    status="alpha",
    scope="country-specific",
    group="listings",
    malware_detected_type=True,
    declare_headers=True,
    declare_roles=True,
)

AMA_V1 = ApiDomain(
    label="AMA v1",
    name="Activity Monitoring Authority",
    root_path="/api/ama/v1",
    title="SDEP - Activity Monitoring Authority (AMA) API",
    description=(
        "Read-only endpoints for the activity monitoring authority to view all "
        "registered activity data, platforms, competent authorities and areas."
    ),
    status="stable",
    scope="country-specific",
    group="activities",
    superseded_by_path="/api/ama/v2",
)

AMA_V2 = ApiDomain(
    label="AMA v2",
    name="Activity Monitoring Authority",
    root_path="/api/ama/v2",
    title="SDEP - Activity Monitoring Authority (AMA) API",
    description=(
        "Read-only endpoints for the activity monitoring authority to view all "
        "registered activity data, platforms, competent authorities and areas."
    ),
    status="alpha",
    scope="country-specific",
    group="listings",
    supersedes_path="/api/ama/v1",
    non_breaking_changes=(V2_ROLES, V2_HEADERS),
    diff_url=VERSION_DIFF_URL,
    malware_detected_type=True,
    declare_headers=True,
    declare_roles=True,
)

STA_V1 = ApiDomain(
    label="STA v1",
    name="Statistics Authority",
    root_path="/api/sta/v1",
    title="SDEP - Statistics Authority (STA) API",
    description=(
        "Read-only endpoints for the statistics authority to view all "
        "registered activity data, platforms, competent authorities and areas."
    ),
    status="stable",
    scope="country-specific",
    group="activities",
    superseded_by_path="/api/sta/v2",
)

STA_V2 = ApiDomain(
    label="STA v2",
    name="Statistics Authority",
    root_path="/api/sta/v2",
    title="SDEP - Statistics Authority (STA) API",
    description=(
        "Read-only endpoints for the statistics authority to view all "
        "registered activity data, all listings (random checks), platforms, "
        "competent authorities and areas."
    ),
    status="alpha",
    scope="country-specific",
    group="listings",
    supersedes_path="/api/sta/v1",
    non_breaking_changes=(
        V2_ROLES,
        V2_HEADERS,
        "Adds `GET /listings` and `GET /listings/count` (all listings in every "
        "lifecycle status, random checks)",
    ),
    diff_url=VERSION_DIFF_URL,
    malware_detected_type=True,
    declare_headers=True,
    declare_roles=True,
)

API_DOMAINS = (
    AUTH_V1,
    AUTH_V2,
    CA_V1,
    CA_V2,
    STR_V1,
    STR_V2,
    LSA_V2,
    LMA_V2,
    AMA_V1,
    AMA_V2,
    STA_V1,
    STA_V2,
)


def is_served(domain: ApiDomain) -> bool:
    """Whether this deployment serves the version: alpha only with API_ALPHA_ENABLED.

    Read at call time, so the mounts (app/main.py) and the landing page agree.
    """
    return domain.status != "alpha" or settings.API_ALPHA_ENABLED


# The token endpoints, reachable without a bearer token (see BearerRequiredMiddleware)
PUBLIC_API_DOMAINS = (AUTH_V1, AUTH_V2)


def served_api_domains() -> tuple[ApiDomain, ...]:
    return tuple(domain for domain in API_DOMAINS if is_served(domain))


def _resolve(root_path: str | None) -> ApiDomain | None:
    """Look up a sibling domain by root path (lazy - API_DOMAINS is defined above)."""
    if root_path is None:
        return None

    return next(
        (domain for domain in API_DOMAINS if domain.root_path == root_path), None
    )
