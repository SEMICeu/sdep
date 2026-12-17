"""AMA domain v2 sub-application: the v1 endpoints, with the v2 malware type and role rules."""

from app.api.app_factory import create_domain_app
from app.api.common.reference_routers import (
    areas_router,
    competent_authorities_router,
    platforms_router,
)
from app.api.common.security import Role
from app.api.domain_registry import AMA_V2
from app.api.domains.ama.routers import activities_v1

# The endpoints are unchanged from v1, so v2 reuses its routers. What differs comes from
# the registry: the malware error type and the roles in the OpenAPI document.
app_ama_v2, verify_bearer_token = create_domain_app(
    AMA_V2,
    [
        activities_v1.router,
        platforms_router("ama", Role.AMA),
        competent_authorities_router("ama", Role.AMA),
        areas_router("ama", Role.AMA),
    ],
)

__all__ = ["app_ama_v2", "verify_bearer_token"]
