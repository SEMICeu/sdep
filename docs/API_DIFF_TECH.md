<h1>API version diff</h1>

Differences between consecutive API versions, generated from the committed OpenAPI
snapshots in `backend/tests/api/fixtures/`. Refresh with `make api-diff-update` from
`backend/`. Do not edit by hand.

For the versioning rules behind these differences, see [API](API_TECH.md).

<h2>Table of contents</h2>

- [Auth v1 to v2](#auth-v1-to-v2)
  - [Added and removed operations](#added-and-removed-operations)
  - [Modified operations](#modified-operations)
  - [Component schemas](#component-schemas)
  - [API description](#api-description)
- [CA v1 to v2](#ca-v1-to-v2)
  - [Added and removed operations](#added-and-removed-operations-1)
  - [Modified operations](#modified-operations-1)
  - [Component schemas](#component-schemas-1)
  - [API description](#api-description-1)
- [STR v1 to v2](#str-v1-to-v2)
  - [Added and removed operations](#added-and-removed-operations-2)
  - [Modified operations](#modified-operations-2)
  - [Component schemas](#component-schemas-2)
  - [API description](#api-description-2)
- [AMA v1 to v2](#ama-v1-to-v2)
  - [Added and removed operations](#added-and-removed-operations-3)
  - [Modified operations](#modified-operations-3)
  - [Component schemas](#component-schemas-3)
  - [API description](#api-description-3)
- [STA v1 to v2](#sta-v1-to-v2)
  - [Added and removed operations](#added-and-removed-operations-4)
  - [Modified operations](#modified-operations-4)
  - [Component schemas](#component-schemas-4)
  - [API description](#api-description-4)

## Auth v1 to v2

| Category          | Added | Removed | Modified | Unchanged |
| ----------------- | ----- | ------- | -------- | --------- |
| Operations        | 0     | 0       | 1        | 0         |
| Component schemas | 0     | 0       | 1        | 3         |
| Security schemes  | 0     | 0       | 0        | 0         |

---

### Added and removed operations

No changes.

---

### Modified operations

---

**`POST /token`**

- Renamed `operationId` from `post_auth_token` to `postAuthTokenV2`
- Made the request body required
- Added the headers `API-Version`, `X-Request-ID` to every response
- Added the header `Retry-After` to the `503` response
- Updated the description of the `400` response: "Bad Request - `grant_type` missing or not `client_credentials`, missing client credentials, or a client-signed JWT without `kid` in its header"
- Updated the description of the `503` response: "Service Unavailable - a dependency (database, authorization server, ...) is temporarily unavailable, retry after the `Retry-After` seconds"
- Updated the endpoint description

---

### Component schemas

- Changed `Auth.TokenRequest`
  - Property `grant_type`: added `enum` `['client_credentials']`, updated the description
  - Property `grant_type` became required

---

### API description

- Auth v1: Authentication endpoints for machine-to-machine OAuth 2.0 Client Credentials flow via Keycloak.

  Status: stable.

  Superseded by Auth v2 (alpha).

- Auth v2: Authentication endpoints for machine-to-machine OAuth 2.0 Client Credentials flow via Keycloak.

  Status: alpha.

  Changes from Auth v1 (breaking):

  - `POST /token` requires `kid` (key ID) in the header of a client-signed JWT (to support key rotation), and returns 400 without it
  - `POST /token` requires `grant_type=client_credentials`, and returns 400 without it

  Changes from Auth v1 (non-breaking):

  - Renames `operationId` `post_auth_token` to `postAuthTokenV2` (all generated clients must be regenerated)
  - Declares the `API-Version`, `X-Request-ID` and `Retry-After` response headers, which v1 sends too

## CA v1 to v2

| Category          | Added | Removed | Modified | Unchanged |
| ----------------- | ----- | ------- | -------- | --------- |
| Operations        | 4     | 0       | 7        | 0         |
| Component schemas | 8     | 0       | 0        | 13        |
| Security schemes  | 1     | 0       | 0        | 1         |

---

### Added and removed operations

- Added `GET /listings`
- Added `GET /listings/count`
- Added `GET /platforms`
- Added `GET /platforms/count`

---

### Modified operations

---

**All modified operations**

- Added the headers `API-Version`, `X-Request-ID` to every response
- Added the header `Retry-After` to the `503` response
- Updated the description of the `503` response: "Service Unavailable - a dependency (database, authorization server, ...) is temporarily unavailable, retry after the `Retry-After` seconds"

---

**`DELETE /areas/{areaId}`**

- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_write`

---

**`GET /activities`**

- Renamed `operationId` from `getActivityByCompetentAuthority` to `getActivityByCompetentAuthorityV2`
- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_read`

---

**`GET /activities/count`**

- Renamed `operationId` from `countActivities` to `countActivitiesV2`
- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_read`

---

**`GET /areas`**

- Renamed `operationId` from `getOwnAreas` to `getOwnAreasV2`
- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_read`

---

**`GET /areas/count`**

- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_read`

---

**`GET /areas/{areaId}`**

- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_read`

---

**`POST /areas`**

- Added the security requirement `BearerAuth` with the roles `sdep_ca`, `sdep_write`

---

### Component schemas

- Added `ListingCountResponse`
- Added `ListingFlag`
- Added `ListingListResponse`
- Added `ListingResponse`
- Added `ListingStatus`
- Added `PlatformCountResponse`
- Added `PlatformListResponse`
- Added `PlatformResponse`

---

### API description

- CA v1: Endpoints for competent authorities to manage areas and to view activities.

  Status: stable.

  Superseded by CA v2 (alpha).

- CA v2: Endpoints for competent authorities to manage areas, to view activities and platforms, and to view acknowledged listings (random checks).

  Status: alpha.

  Changes from CA v1 (breaking):

  - Malware found on `POST /areas` has its own error type, `malware_detected`

  Changes from CA v1 (non-breaking):

  - Renames `operationId` `getActivityByCompetentAuthority`, `countActivities` and `getOwnAreas` to `...V2` (all generated clients must be regenerated)
  - The OpenAPI document names the required roles per operation (all generated clients must be regenerated)
  - Declares the `API-Version`, `X-Request-ID` and `Retry-After` response headers, which v1 sends too
  - Adds `GET /listings` and `GET /listings/count` (acknowledged listings in own areas, random checks)
  - Adds `GET /platforms` and `GET /platforms/count`

## STR v1 to v2

| Category          | Added | Removed | Modified | Unchanged |
| ----------------- | ----- | ------- | -------- | --------- |
| Operations        | 4     | 0       | 4        | 0         |
| Component schemas | 13    | 0       | 0        | 16        |
| Security schemes  | 1     | 0       | 0        | 1         |

---

### Added and removed operations

- Added `GET /listings`
- Added `GET /listings/count`
- Added `POST /listing-acknowledgements/bulk`
- Added `POST /listings/bulk`

---

### Modified operations

---

**All modified operations**

- Added the headers `API-Version`, `X-Request-ID` to every response
- Added the header `Retry-After` to the `503` response
- Updated the description of the `503` response: "Service Unavailable - a dependency (database, authorization server, ...) is temporarily unavailable, retry after the `Retry-After` seconds"

---

**`GET /areas`**

- Renamed `operationId` from `getAreas` to `getAreasV2`
- Added the security requirement `BearerAuth` with the roles `sdep_str`, `sdep_read`

---

**`GET /areas/count`**

- Added the security requirement `BearerAuth` with the roles `sdep_str`, `sdep_read`

---

**`GET /areas/{areaId}`**

- Added the security requirement `BearerAuth` with the roles `sdep_str`, `sdep_read`

---

**`POST /activities/bulk`**

- Renamed `operationId` from `postActivitiesBulk` to `postActivitiesBulkV2`
- Added the security requirement `BearerAuth` with the roles `sdep_str`, `sdep_write`

---

### Component schemas

- Added `ListingAcknowledgementBulkRequest`
- Added `ListingAcknowledgementBulkResponse`
- Added `ListingAcknowledgementBulkResultItem`
- Added `ListingAcknowledgementRequest`
- Added `ListingBulkRequest`
- Added `ListingBulkResponse`
- Added `ListingBulkResultItem`
- Added `ListingCountResponse`
- Added `ListingFlag`
- Added `ListingListResponse`
- Added `ListingRequest`
- Added `ListingResponse`
- Added `ListingStatus`

---

### API description

- STR v1: Endpoints for short-term rental platforms to view areas and to submit activities.

  Status: stable.

  Superseded by STR v2 (alpha).

- STR v2: Endpoints for short-term rental platforms to view areas, to submit and acknowledge listings (random checks), and to submit activities.

  Status: alpha.

  Changes from STR v1 (breaking):

  - None

  Changes from STR v1 (non-breaking):

  - Renames `operationId` `getAreas` and `postActivitiesBulk` to `...V2` (all generated clients must be regenerated)
  - The OpenAPI document names the required roles per operation (all generated clients must be regenerated)
  - Declares the `API-Version`, `X-Request-ID` and `Retry-After` response headers, which v1 sends too
  - Adds the listing endpoints for random checks: `POST /listings/bulk`, `GET /listings`, `GET /listings/count`, `POST /listing-acknowledgements/bulk`

## AMA v1 to v2

| Category          | Added | Removed | Modified | Unchanged |
| ----------------- | ----- | ------- | -------- | --------- |
| Operations        | 0     | 0       | 8        | 0         |
| Component schemas | 0     | 0       | 0        | 18        |
| Security schemes  | 1     | 0       | 0        | 1         |

---

### Added and removed operations

No changes.

---

### Modified operations

---

**All modified operations**

- Added the headers `API-Version`, `X-Request-ID` to every response
- Added the header `Retry-After` to the `503` response
- Updated the description of the `503` response: "Service Unavailable - a dependency (database, authorization server, ...) is temporarily unavailable, retry after the `Retry-After` seconds"
- Added the security requirement `BearerAuth` with the roles `sdep_ama`, `sdep_read`

---

**Operations with only these changes**

- `GET /activities`
- `GET /activities/count`
- `GET /areas`
- `GET /areas/count`
- `GET /competent-authorities`
- `GET /competent-authorities/count`
- `GET /platforms`
- `GET /platforms/count`

---

### Component schemas

No changes.

---

### API description

- AMA v1: Read-only endpoints for the activity monitoring authority to view all registered activity data, platforms, competent authorities and areas.

  Status: stable.

  Superseded by AMA v2 (alpha).

- AMA v2: Read-only endpoints for the activity monitoring authority to view all registered activity data, platforms, competent authorities and areas.

  Status: alpha.

  Changes from AMA v1 (breaking):

  - None

  Changes from AMA v1 (non-breaking):

  - The OpenAPI document names the required roles per operation (all generated clients must be regenerated)
  - Declares the `API-Version`, `X-Request-ID` and `Retry-After` response headers, which v1 sends too

## STA v1 to v2

| Category          | Added | Removed | Modified | Unchanged |
| ----------------- | ----- | ------- | -------- | --------- |
| Operations        | 2     | 0       | 8        | 0         |
| Component schemas | 5     | 0       | 0        | 18        |
| Security schemes  | 1     | 0       | 0        | 1         |

---

### Added and removed operations

- Added `GET /listings`
- Added `GET /listings/count`

---

### Modified operations

---

**All modified operations**

- Added the headers `API-Version`, `X-Request-ID` to every response
- Added the header `Retry-After` to the `503` response
- Updated the description of the `503` response: "Service Unavailable - a dependency (database, authorization server, ...) is temporarily unavailable, retry after the `Retry-After` seconds"
- Added the security requirement `BearerAuth` with the roles `sdep_sta`, `sdep_read`

---

**Operations with only these changes**

- `GET /activities`
- `GET /activities/count`
- `GET /areas`
- `GET /areas/count`
- `GET /competent-authorities`
- `GET /competent-authorities/count`
- `GET /platforms`
- `GET /platforms/count`

---

### Component schemas

- Added `ListingCountResponse`
- Added `ListingFlag`
- Added `ListingListResponse`
- Added `ListingResponse`
- Added `ListingStatus`

---

### API description

- STA v1: Read-only endpoints for the statistics authority to view all registered activity data, platforms, competent authorities and areas.

  Status: stable.

  Superseded by STA v2 (alpha).

- STA v2: Read-only endpoints for the statistics authority to view all registered activity data, all listings (random checks), platforms, competent authorities and areas.

  Status: alpha.

  Changes from STA v1 (breaking):

  - None

  Changes from STA v1 (non-breaking):

  - The OpenAPI document names the required roles per operation (all generated clients must be regenerated)
  - Declares the `API-Version`, `X-Request-ID` and `Retry-After` response headers, which v1 sends too
  - Adds `GET /listings` and `GET /listings/count` (all listings in every lifecycle status, random checks)
