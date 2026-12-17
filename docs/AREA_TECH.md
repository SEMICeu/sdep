<h1>Area (technical)</h1>

This document describes the **technical design** of SDEP areas.

Reference links:

- [Area (functional)](./AREA_FUNC.md)
- [External API endpoints](./API_TECH.md#surface)
- [Internal data model](./DATAMODEL_TECH.md#area)

The generic patterns behind the choices below are in [Architecture](./ARCHITECTURE_TECH.md) and [API](./API_TECH.md#code-structure).

<h2>Table of contents</h2>

- [Characteristics](#characteristics)
- [Data](#data)
  - [`Area.Request`](#arearequest)
  - [`Area.Response`](#arearesponse)
- [Data flow](#data-flow)
  - [`POST /areas`](#post-areas)
  - [`DELETE /areas/{areaId}`](#delete-areasareaid)
- [Shapefile storage](#shapefile-storage)
- [Upload validation](#upload-validation)
- [Versioning and scope](#versioning-and-scope)
- [Delete](#delete)
- [Regulation](#regulation)
- [Code structure](#code-structure)
  - [File map](#file-map)
  - [Endpoint to service](#endpoint-to-service)
  - [Shared with other resources](#shared-with-other-resources)
  - [Runtime wiring](#runtime-wiring)

## Characteristics

For area:

| Aspect      | Description                                                        |
| ----------- | ------------------------------------------------------------------ |
| Owner       | Competent authority (CA)                                           |
| Writers     | CA only                                                            |
| Write shape | One `POST /areas` per area (no `/bulk`, as few areas are expected) |
| Payload     | `multipart/form-data` with a binary shapefile                      |
| Readers     | CA (own areas), STR, AMA, STA, LSA and LMA (all areas)             |
| Concurrency | No version token: a single writer per area, the owning CA          |
| Lifecycle   | Current until deleted (`endedAt` set)                              |
| Delete      | `DELETE /areas/{areaId}` (soft-delete)                             |

Everything else follows the shared patterns: versioning, functional IDs, soft-delete and
the transaction boundary.

---

## Data

**This is an overview, not the contract.** The contract is the OpenAPI document of the
version you call; the persisted columns are in [Internal data model](./DATAMODEL_TECH.md#area).

Areas take no query filters, only pagination. The read endpoints are listed in
[API](./API_TECH.md#surface).

---

### `Area.Request`

There is no `Area.Request` class. `POST /areas` takes `multipart/form-data`, so FastAPI
generates a `Body_postArea` schema, renamed to `Area.Request` by the OpenAPI hook, see
[OpenAPI document](./API_TECH.md#openapi-document).

| Field        | Description                                                                               |
| ------------ | ----------------------------------------------------------------------------------------- |
| `file`       | The shapefile, `.zip` only, at most 1 MiB, filename at most 64 characters                 |
| `areaId`     | Functional ID identifying the area (optional **[1]**, else generated, deprecated **[2]**) |
| `areaName`   | Display name (optional)                                                                   |
| `regulation` | `listing`, `activity` or `all` (optional, defaults to `all`)                              |

[1] A new supplied `areaId` must be a lowercase UUID, an existing `areaId` of the same CA stays accepted. See [ID management](./ARCHITECTURE_TECH.md#id-management).

[2] Deprecated, in favour of a supplied lowercase UUID. A deterministic UUIDv8: an identical upload (`areaName`, `regulation`, filename and file content) gets the same ID, so a resend returns the stored area. After a delete, an identical upload is a new area with a new ID. See [ID management](./ARCHITECTURE_TECH.md#id-management). An identical upload with a supplied `areaId` also returns the stored area, see [Idempotency](./ARCHITECTURE_TECH.md#idempotency).

The competent authority is not a field: it comes from the bearer token.

---

### `Area.Response`

Returned by `GET /areas`. The shapefile itself is **not** in it: `GET /areas/{areaId}`
returns the raw bytes with `Content-Type: application/zip`.

| Field                    | Description                                    |
| ------------------------ | ---------------------------------------------- |
| `areaId`                 | Functional ID identifying the area             |
| `areaName`               | Display name                                   |
| `regulation`             | What the area is regulated for                 |
| `filename`               | The stored shapefile name, sanitized at upload |
| `competentAuthorityId`   | The authority owning the area                  |
| `competentAuthorityName` | Display name of that authority                 |
| `createdAt`              | The version timestamp, managed by SDEP         |

The envelope follows the same pattern as the other resources: `Area.ListResponse` and
`Area.CountResponse`. There is no bulk write, so there is no `Area.BulkResponse`.

---

## Data flow

### `POST /areas`

A. Inputs:

- From JWT (verified by the auth dependency):
  - `clientId` ← `client_id` claim
  - `competentAuthorityName` ← `client_name` claim
- From multipart payload:
  - `areaId` (optional functional id, alphanumeric with hyphens, length \<= 64)
  - `areaName` (optional, length \<= 64)
  - `regulation` (optional enum, defaults to `all`)
  - `file` (.zip, max 1 MiB, ZIP-magic verified, malware-scanned)

B. Steps:

1. Resolve or version the `CompetentAuthority` (its identity row locked on `clientId`, `FOR NO KEY UPDATE`):

   - No row exists for `clientId`: create a new Competent Authority
     - Technical id `id`: autogenerated (int)
     - Functional id `competentAuthorityId`: auto-generated (UUIDv4)
     - Name `competentAuthorityName`: ← JWT
     - Reference `clientId`: ← JWT
     - Timestamp `createdAt`: autogenerated (`now()`)
   - `clientId` exists and `competentAuthorityName` unchanged: reuse as is
   - `clientId` exists and `competentAuthorityName` changed: mark the current Competent Authority as ended (`endedAt = now()`) and insert a new version
     - Technical id `id`: autogenerated (int)
     - Functional id `competentAuthorityId`: same as is
     - Name `competentAuthorityName`: ← JWT
     - Reference `clientId`: same as is
     - Timestamp `createdAt`: autogenerated (`now()`)
   - Only ended rows exist for `clientId`: reject as deactivated

2. Claim the `areaId` (when not supplied: generated as a deterministic UUIDv8 from the CA and the upload, skipping an ID whose area was deleted, see [ID management](./ARCHITECTURE_TECH.md#id-management)): insert its `area_identity` row with this CA as owner when new, and lock it (`FOR UPDATE`)

   - A supplied `areaId` that is new and not a lowercase UUID: reject with `422` (`business_logic_error`), before the claim, see [ID management](./ARCHITECTURE_TECH.md#id-management)
   - The `areaId` is owned by another CA: reject with `409` (`duplicate_error`)

3. Resolve or version the `Area` (row-locked `FOR UPDATE` on `(areaId, competentAuthorityId)`):

   - An active row exists with the same `areaName`, `regulation`, filename and file content (generated or supplied `areaId`): the same upload was sent before (a retry), so return the stored Area, and write nothing

   - `areaId` was generated and no row exists: create a brand-new Area

     - Technical id `id`: autogenerated (int)
     - Functional id `areaId`: generated (UUIDv8)
     - Name `areaName`: ← payload
     - Regulation `regulation`: ← payload
     - File name `filename`: ← payload
     - File data `filedata`: ← payload
     - CA reference `competent_authority_id`: ← technical `id` of the CA row from step 1
     - Timestamp `createdAt`: autogenerated (`now()`)
     - End timestamp `endedAt`: `NULL`

   - `areaId` is supplied and no row exists for `(areaId, competentAuthorityId)`: create a new Area using the supplied functional id

     - Technical id `id`: autogenerated (int)
     - Functional id `areaId`: ← payload
     - Name `areaName`: ← payload
     - Regulation `regulation`: ← payload
     - File name `filename`: ← payload
     - File data `filedata`: ← payload
     - CA reference `competent_authority_id`: ← technical `id` of the CA row from step 1
     - Timestamp `createdAt`: autogenerated (`now()`)
     - End timestamp `endedAt`: `NULL`

   - `areaId` is supplied and an active row exists for `(areaId, competentAuthorityId)` with other content: mark the current Area as ended (`endedAt = now()`) and insert a new version

     - Technical id `id`: autogenerated (int)
     - Functional id `areaId`: same as supplied
     - Name `areaName`: ← payload
     - Regulation `regulation`: ← payload
     - File name `filename`: ← payload
     - File data `filedata`: ← payload
     - CA reference `competent_authority_id`: ← technical `id` of the CA row from step 1
     - Timestamp `createdAt`: autogenerated (`now()`)
     - End timestamp `endedAt`: `NULL`

   - `areaId` is supplied and only ended rows exist for `(areaId, competentAuthorityId)`: reject as deactivated

4. Commit at the API transaction boundary (CRUD layer only flushes)

Net effect:

- 1x new `competent_authority` row inserted only when the CA is new or its name changed; the previous version is marked ended in the latter case
- 1x new `area_identity` row only when the `areaId` is new
- 1x new `area` row, with FK `area.competent_authority_id → competent_authority.id`, unless the upload is a retry
- Optionally 1 old `area` row marked ended if the same `areaId` was resubmitted with other content for this CA

---

### `DELETE /areas/{areaId}`

A. Inputs:

- From JWT: `clientId` identifies the competent authority
- From the path: `areaId`

B. Steps:

1. Look up the current `Area` scoped to the authenticated CA (`get_by_area_id_and_competent_authority_client_id`). No row, an already ended row, or a row owned by another CA all give `404` - the caller learns nothing about areas it does not own.
2. Mark that version ended (`endedAt = now()`). No new row is inserted: this is where an area's lifecycle stops.
3. Commit at the API transaction boundary.

Net effect:

- 1 `area` row marked ended; no insert
- The `areaId` is now deactivated for this CA: a later `POST /areas` with it is rejected, see [Versioning and scope](#versioning-and-scope)

---

## Shapefile storage

The shapefile is stored **in the row**, as a `bytea` column (`area.filedata`), next to the
sanitized `filename`. No object store, no file system.

Why: an area is at most 1 MiB, there are a few hundred of them, and keeping the binary in
the row means one transaction, one backup and one retention rule for the whole record. A
separate store would need its own consistency, lifecycle and access control.

The size cap is enforced three times, cheapest first:

1. Request size (1 MiB plus a multipart envelope), before the body is parsed - returns `413`. A middleware (`security/upload_size.py`) checks `Content-Length`, and counts the bytes of a body sent without it; a check in the endpoint would come too late, because FastAPI parses the form before the endpoint runs
2. Actual file size after `read()`, because the request size covers the whole multipart envelope - returns `422`
3. `ck_area_filedata_max_size` (`length(filedata) <= 1048576`) in the database, on both PostgreSQL and SQLite

---

## Upload validation

`POST /areas` runs its checks in a deliberate order: step 1 in `security/bearer_required.py`, step 2 in `security/upload_size.py`, steps 6 and 7 in `security/zip_check.py`, the others in `ca/routers/areas.py` (`post_area`):

| Step | Check                                                                  | Failure                                       |
| ---- | ---------------------------------------------------------------------- | --------------------------------------------- |
| 1    | Bearer header present, before parsing                                  | `401`                                         |
| 2    | Request size within 1 MiB plus envelope, before parsing                | `413`                                         |
| 3    | Filename sanitized, `.zip`, at most 64 characters, non-empty base name | `422`                                         |
| 4    | Actual file size within 1 MiB                                          | `422`                                         |
| 5    | ZIP magic bytes (`PK\x03\x04`)                                         | `422`                                         |
| 6    | ZIP complete: its file list (central directory) is there **[1]**       | `422`                                         |
| 7    | Plain ZIP, that malware scanner can check completely **[2]**           | `422`                                         |
| 8    | Malware scan (ClamAV)                                                  | `400` malware found, `503` scan could not run |

[1] Central directory:

- A zip ends with a list of the files in it, the central directory
- A program that opens a zip reads that list first
- An upload that stopped halfway misses that end, so nobody can open it
- Python's `zipfile` reads that list, without unpacking

[2] Plain ZIP, see [Zip check](./SECURITY.md#zip-check):

- Not encrypted, no zip64, no unusual compression method
- No zip or other archive inside the zip
- At most 100 MiB after unpacking

Worth knowing about these checks:

- The cheap format checks (steps 3 to 7) run **before** the malware scan:
  - A file that is not a zip is refused without a call to the shared ClamAV service, the slowest step
  - The file is not stored either way, so the order tells a client nothing about the scanner
- The filename is sanitized **before** it is stored:
  - So a malicious filename is never persisted
  - The download path re-sanitizes anyway, as defense in depth
- A zip that ClamAV cannot check completely is refused:
  - ClamAV skips the files that it cannot read, and would report the zip as clean
  - So SDEP checks this itself, with the same result for any ClamAV config
  - A shapefile zip needs none of the refused options

The full security rationale is in [file upload](./SECURITY.md#file-upload) and
[file download](./SECURITY.md#file-download-content-disposition). This section only states the
order and where it lives.

---

## Versioning and scope

An area is versioned like every other resource: the current version is marked ended and a
new row is inserted. Two things are specific to areas.

**The owner is versioned too.** `POST /areas` resolves the `CompetentAuthority` first,
with its identity row locked on `clientId`, and versions it when the name in the JWT claim
changed. Same mechanism as `ensure_platform` for listings and activities, but inlined in the
area service because it is a single write, not a batch; `ensure_platform` locks only on a rename.

**An `areaId` has one owner.** The first CA that submits an `areaId` owns it, for good,
also after a delete (see [Identity](./DATAMODEL_TECH.md#identity)):

- `area_identity` records the owner, one row per `areaId`; the service claims and locks it first
- Another CA gets `409` (`duplicate_error`): it cannot version, take over or share the area
- So a platform that references an `areaId` (`GET /areas/{areaId}`, an activity or listing) always reaches one CA
- The versioning lookup is `get_by_area_id_and_competent_authority_id_str(..., for_update=True)`
- The deactivation guard `exists_any_by_area_id()` refuses a new version of the owner's deleted `areaId`
- `UNIQUE(area_id, created_at)`, and a partial unique index `uq_area_current_area_id` on `area_id WHERE ended_at IS NULL` guarantees at most one **current** row, so the current-row lookup can never find duplicates

See [Tenant isolation](./ARCHITECTURE_TECH.md#tenant-isolation) for the layer-by-layer view.

---

## Delete

Areas are the only resource with a delete endpoint. It is a **soft**-delete:
`mark_as_ended` sets `endedAt` on the current version, scoped to the authenticated CA. An
area belonging to another CA returns `404`, not `403`: the caller learns nothing about
areas it does not own.

Consequences elsewhere:

- The deactivation guard is reachable for areas, unlike for listings and activities where no delete endpoint exists. Creating a new version of a fully ended `areaId` is refused
- Hard-delete is blocked by the foreign keys: an area with listings or activities cannot be removed, see [Deleting](./ARCHITECTURE_TECH.md#deleting)

---

## Regulation

`Area.regulation` (`listing`, `activity`, `all`) is the switch between the two subject
areas, see [Area](./AREA_FUNC.md#regulation) for what it means functionally.

Technically it is enforced in the **referential integrity step** of the bulk writes, not
on the area itself:

- `get_area_ca_map(session, ids)` resolves the referenced areas unfiltered, in one query per batch
- The caller then checks `Regulation.covers(required)`, where `all` covers both

The lookup is deliberately unfiltered: a filtered query would make a regulation mismatch
look like a missing area. Checking afterwards gives the item its own message
(`regulation_error`) instead of `not_found_error`.

---

## Code structure

### File map

| Layer    | File                                                     | What it holds                                                                   |
| -------- | -------------------------------------------------------- | ------------------------------------------------------------------------------- |
| Models   | `app/models/area.py`                                     | The `Area` ORM class, the size and format checks, the current-row index         |
| Enums    | `app/enums.py`                                           | `Regulation`, titled `Common.Regulation`, with `covers()`                       |
| Schemas  | `app/schemas/area.py`                                    | `Area.Response`, `Area.ListResponse`, `Area.CountResponse` **[1]**              |
| CRUD     | `app/crud/area.py`                                       | The lookups, the scoped current-version lookups and the ID maps                 |
| Services | `app/services/area.py`                                   | Create (with CA resolution), the reads and the soft-delete                      |
| API      | `app/api/common/filename.py`                             | Upload and download filename sanitization                                       |
| API      | `app/api/common/area_download.py`                        | The shapefile download response, shared by the STR and CA `GET /areas/{areaId}` |
| API      | `app/api/domains/ca/routers/areas.py`                    | Post, count, download and delete, shared by every CA version                    |
| API      | `app/api/domains/ca/routers/areas_list_v1.py`            | CA areas list v1, `limit` defaults to 1000                                      |
| API      | `app/api/domains/ca/routers/areas_list_v2.py`            | CA areas list v2, `limit` defaults to 1000                                      |
| API      | `app/api/domains/str/routers/areas.py`                   | Count and download, shared by every STR version                                 |
| API      | `app/api/domains/str/routers/areas_list_v1.py`, `_v2.py` | STR areas list v1 and v2, `limit` defaults to 1000                              |
| API      | `app/api/domains/ca/routers/areas_docs.py`               | The shared OpenAPI text and examples for the CA list endpoints                  |
| API      | `app/api/common/area_examples.py`                        | The shared OpenAPI text and examples for the all-areas list endpoints           |
| API      | `app/api/common/reference_routers.py`                    | Areas list and count for AMA, STA, LMA and LSA                                  |

[1] There is no `Area.Request`: the request is `multipart/form-data`, so FastAPI generates a `Body_postArea` schema, renamed to `Area.Request` by the OpenAPI hook, see [OpenAPI document](./API_TECH.md#openapi-document).

---

### Endpoint to service

The endpoint contract per domain and version is in [API](./API_TECH.md#surface).

| Endpoint                 | Domain     | Router                         | Service                             |
| ------------------------ | ---------- | ------------------------------ | ----------------------------------- |
| `POST /areas`            | CA v1, v2  | `ca/routers/areas.py`          | `create_area`                       |
| `GET /areas`             | CA v1      | `ca/routers/areas_list_v1.py`  | `get_areas_by_client_id`            |
| `GET /areas`             | CA v2      | `ca/routers/areas_list_v2.py`  | `get_areas_by_client_id`            |
| `GET /areas/count`       | CA v1, v2  | `ca/routers/areas.py`          | `count_areas_by_client_id`          |
| `GET /areas/{areaId}`    | CA v1, v2  | `ca/routers/areas.py`          | `get_area_by_area_id_and_client_id` |
| `DELETE /areas/{areaId}` | CA v1, v2  | `ca/routers/areas.py`          | `delete_area_by_client_id`          |
| `GET /areas`             | STR v1     | `str/routers/areas_list_v1.py` | `get_areas`                         |
| `GET /areas`             | STR v2     | `str/routers/areas_list_v2.py` | `get_areas`                         |
| `GET /areas/count`       | STR v1, v2 | `str/routers/areas.py`         | `count_areas`                       |
| `GET /areas/{areaId}`    | STR v1, v2 | `str/routers/areas.py`         | `get_area_by_id`                    |

The CA reads are client-scoped (`..._by_client_id`), the STR reads are not: a platform
needs every regulated area to decide what to submit. For CA and STR, the version split is
only about the `operationId` (see [Operation ids](./API_TECH.md#operation-ids)), as both
versions default `limit` to 1000. Both versions mount the same `areas.py` for everything else.

---

### Shared with other resources

| Shared part                          | Used by                                                                  |
| ------------------------------------ | ------------------------------------------------------------------------ |
| `get_area_ca_map()`                  | The listing and activity bulk writes, for referential integrity          |
| `get_area_id_map()`                  | Resolving `areaId` to the technical ID                                   |
| `Regulation.covers()`                | The same two bulk writes, for the `regulation_error` per item            |
| The `Area` relationship              | `Listing.area` and `Activity.area`, both eager-loaded via `selectinload` |
| `areaName`, `competentAuthorityName` | Copied into the listing and activity responses from the related area     |

---

### Runtime wiring

What is registered outside the area files:

- Keycloak role `sdep_ca` for the writes and reads, `sdep_str` for the reads, plus `sdep_read` and `sdep_write`, in `keycloak/roles.yaml` and the `Role` enum
- Audit action rules for the area endpoints, in `app/security/audit.py`
- The `Area` class in `app/models/__init__.py` and the module in `app/crud/__init__.py`
- The `area` table, in the initial Alembic migration
- `Body_postArea` in the OpenAPI rename map, so the multipart body is published as `Area.Request`
- ClamAV, reachable from the backend, for the upload scan
- A test client per role, in `keycloak/machine-clients.yaml` and `scripts/generate-keycloak-machine-clients.py`, with the credentials exported by the root `Makefile`
- End-to-end tests `tests/test_ca_areas.py` and `tests/test_str_areas.py`, run by the `make test-<role>` targets and `scripts/run-tests.sh`
- The `area` rows in `postgres/clean-testrun.sql` (test cleanup) and `postgres/count-app.sql`; seed data in `test-data/`
