<h1>Client-signed JWT authentication</h1>

This guide illustrates how to use **client-signed JWT authentication** with SDEP.

- Practice in a local running SDEP environment (**Local testing**)
- Operate against SDEP in pre-production (**PRE**) or production (**PRD**)

<h2>Table of contents</h2>

- [Overview](#overview)
- [Step 1: Configure environment (as admin)](#step-1-configure-environment-as-admin)
  - [1a. Local testing](#1a-local-testing)
  - [1b. PRE](#1b-pre)
  - [1c. PRD](#1c-prd)
- [Step 2: Configure keypair (as admin)](#step-2-configure-keypair-as-admin)
  - [2a. Local testing](#2a-local-testing)
  - [2b. PRE](#2b-pre)
  - [2c. PRD](#2c-prd)
- [Step 3: Send public key (as admin)](#step-3-send-public-key-as-admin)
  - [3a. Local testing](#3a-local-testing)
  - [3b. PRE](#3b-pre)
  - [3c. PRD](#3c-prd)
- [Step 4: Receive connection info (as admin)](#step-4-receive-connection-info-as-admin)
  - [4a. Local testing](#4a-local-testing)
  - [4b. PRE](#4b-pre)
  - [4c. PRD](#4c-prd)
- [Step 5: Create a client-signed JWT (as machine)](#step-5-create-a-client-signed-jwt-as-machine)
  - [5a. Local testing](#5a-local-testing)
  - [5b. PRE](#5b-pre)
  - [5c. PRD](#5c-prd)
- [Step 6: Authenticate (as machine)](#step-6-authenticate-as-machine)
  - [6a. Local testing](#6a-local-testing)
  - [6b. PRE](#6b-pre)
  - [6c. PRD](#6c-prd)
- [Step 7: Ping (as machine)](#step-7-ping-as-machine)
  - [7a. Local testing](#7a-local-testing)
  - [7b. PRE](#7b-pre)
  - [7c. PRD](#7c-prd)
- [Step 8: Invoke the SDEP API (as machine)](#step-8-invoke-the-sdep-api-as-machine)
  - [8a. Local testing](#8a-local-testing)
  - [8b. PRE](#8b-pre)
  - [8c. PRD](#8c-prd)
  - [8d. Examples (CA)](#8d-examples-ca)
  - [8e. Examples (STR)](#8e-examples-str)
  - [8f. Examples (AMA)](#8f-examples-ama)
  - [8g. Examples (STA)](#8g-examples-sta)
  - [8h. Examples (LSA, alpha, work in progress)](#8h-examples-lsa-alpha-work-in-progress)
  - [8i. Examples (LMA, alpha, work in progress)](#8i-examples-lma-alpha-work-in-progress)
- [Step 9: In Swagger UI, authenticate (optional, as admin)](#step-9-in-swagger-ui-authenticate-optional-as-admin)
  - [9a. Local testing](#9a-local-testing)
  - [9b. PRE](#9b-pre)
  - [9c. PRD](#9c-prd)
- [Step 10: In Swagger UI, invoke the SDEP API (optional, as admin)](#step-10-in-swagger-ui-invoke-the-sdep-api-optional-as-admin)
  - [10a. Local testing](#10a-local-testing)
  - [10b. PRE](#10b-pre)
  - [10c. PRD](#10c-prd)
- [Step 11: Key rotation (as admin)](#step-11-key-rotation-as-admin)
  - [11a. Local testing](#11a-local-testing)
  - [11b. PRE](#11b-pre)
  - [11c. PRD](#11c-prd)

## Overview

SDEP supports **OAuth 2.0** with the Client Credentials Grant.

The Client Credentials Grant supports **two client authentication methods**:

- **Client-signed JWT**: the client signs a JWT with its private key (and sends it to SDEP), after registering its public key once (at SDEP, `private_key_jwt`, RFC 7523)
- **Client ID & secret**: the client sends a shared secret (to SDEP, `client_secret_post` / `client_secret_basic`, RFC 6749)
- In SDEP, both authentication methods operate on the same `/token` endpoint.

This document focuses on **client-signed JWT**.

- See [Client ID & secret authentication](./GET_STARTED_CLIENT_ID_SECRET.md) for the other method (only local and PRE, not in PRD).
- See [Authentication and authorization](./SECURITY.md#authentication-and-authorization) for general info.

---

Client-signed JWT authentication uses a private/public key pair to get authenticated.

The following actions are performed by the **client**, and are further explained in the sections below:

- As admin:
  - Create a **private/public key pair**
  - Keep the **private key** for yourself
  - Submit the **public key** to team SDEP
  - Receive **connection info** (such as the public key ID) from team SDEP
- As machine (program):
  - Create a **signed JWT** from the private key and the connection info
  - **Authenticate** at the SDEP `/token` endpoint, using the signed JWT
  - Receive a `Bearer` token from the `/token` endpoint
  - Invoke the functional (authenticated) SDEP API endpoints, using the received `Bearer` token in the HTTP `Authorization` header
  - **Re-authenticate** before the `Bearer` token expires (5 minutes), or on the first `401`
- Rotate the private/public key pair according to own security guidelines

The following actions are performed by **team SDEP** (e.g. SDEP-NL), and are further explained in the sections below:

- Receive a request for SDEP access from the client (incl. public key)
- Create a Keycloak machine client (with required roles), containing the public key (identified by public key ID = `kid`)
- Hand out the connection info (incl. `kid`) back to the client

## Step 1: Configure environment (as admin)

### 1a. Local testing

Start the local stack (postgres, keycloak, backend and test data), when not yet running:

```bash
make up
```

In your `.env.extra`, set client-secret authentication to **false**:

```bash
CLIENT_SECRET_AUTH_ENABLED=false
```

Recreate the backend for the change to take effect:

```bash
make backend-recreate
```

Result:

- Only client-signed JWT authentication remains enabled
- In Swagger UI, authorization is performed exclusively using a `Bearer` token

---

### 1b. PRE

N/A.

---

### 1c. PRD

N/A.

## Step 2: Configure keypair (as admin)

### 2a. Local testing

In your local development environment, configuring a keypair is automated by `make up` (idempotent):

```bash
make up
```

Which calls these `make` targets:

```text
make up
  └── make keycloak-configure
        └── keycloak-generate-machine-clients
```

These commands use `scripts/generate-keycloak-machine-clients.py`, which configures a **client-signed JWT test client** for each of the supported SDEP roles:

```
┌───────────────────┬─────────────────────────────────┐
│     Client id     │              Roles              │
├───────────────────┼─────────────────────────────────┤
│ sdep-test-ca.jwt  │ sdep_ca, sdep_read, sdep_write  │
├───────────────────┼─────────────────────────────────┤
│ sdep-test-str.jwt │ sdep_str, sdep_read, sdep_write │
├───────────────────┼─────────────────────────────────┤
│ sdep-test-ama.jwt │ sdep_ama, sdep_read             │
├───────────────────┼─────────────────────────────────┤
│ sdep-test-sta.jwt │ sdep_sta, sdep_read             │
├───────────────────┼─────────────────────────────────┤
│ sdep-test-lsa.jwt │ sdep_lsa, sdep_read, sdep_write │
├───────────────────┼─────────────────────────────────┤
│ sdep-test-lma.jwt │ sdep_lma, sdep_read             │
└───────────────────┴─────────────────────────────────┘
```

Generated configuration is as follows:

---

**Private keys**

Config:

- `./tmp/sdep-test-ca.jwt.private.pem`
- `./tmp/sdep-test-str.jwt.private.pem`
- `./tmp/sdep-test-ama.jwt.private.pem`
- `./tmp/sdep-test-sta.jwt.private.pem`
- `./tmp/sdep-test-lsa.jwt.private.pem`
- `./tmp/sdep-test-lma.jwt.private.pem`

These will be used to authenticate at the local SDEP `/token` endpoint.

---

**Public keys**

Config:

- `./tmp/sdep-test-ca.jwt.public.yaml`
- `./tmp/sdep-test-str.jwt.public.yaml`
- `./tmp/sdep-test-ama.jwt.public.yaml`
- `./tmp/sdep-test-sta.jwt.public.yaml`
- `./tmp/sdep-test-lsa.jwt.public.yaml`
- `./tmp/sdep-test-lma.jwt.public.yaml`

These are used to extend the default `keycloak/machine-clients.yaml`:

---

**Machine clients**

Config:

- `tmp/machine-clients-extended.yaml`

This is the extended `keycloak/machine-clients.yaml`, and is fed into Keycloak.

---

**Smoke test**

For each test client, verify that the public key stored in Keycloak matches the private key in your own possession.

```bash
make keycloak-match-client-public-keys
```

Or show the public key for a single client instead (e.g. `sdep-test-str.jwt`, or any other client in the table of [step 2a](#2a-local-testing))

```bash
make keycloak-show-client-public-key CLIENT_ID=sdep-test-str.jwt
```

---

### 2b. PRE

As admin, on the client system, generate a private key:

```bash
openssl genpkey \
  -algorithm RSA \
  -pkeyopt rsa_keygen_bits:2048 \
  -out your.private.pem
```

Make the private key readable for yourself only:

```bash
chmod 600 your.private.pem
```

Derive the public key from the private key:

```bash
openssl pkey \
  -in your.private.pem \
  -pubout \
  -out your.public.pem
```

This creates:

- `your.private.pem`: a private key that will be used by your client to authenticate (by signing token requests at the `/token` endpoint)
- `your.public.pem`: a public key that you will send to SDEP, to onboard your client in keycloak

Smoke test (pair):

```bash
diff <(openssl pkey -in your.private.pem -pubout) your.public.pem \
  && echo "✅ pair matches" || echo "❌ pair does NOT match"
```

> Always keep the private key exclusively in your possession.

---

### 2c. PRD

Same as [2b. PRE](#2b-pre).

## Step 3: Send public key (as admin)

### 3a. Local testing

N/A.

---

### 3b. PRE

Send the complete content of `your.public.pem` you created in [step 2b](#2b-pre) to team SDEP, including the PEM markers:

```text
-----BEGIN PUBLIC KEY-----
...
-----END PUBLIC KEY-----
```

> Always keep the private key exclusively in your possession.

---

### 3c. PRD

Same as [3b. PRE](#3b-pre).

## Step 4: Receive connection info (as admin)

Info comprises the public key ID to use (`kid`), as well as other connection details.

---

### 4a. Local testing

Public key ID and connection details are predefined.

Load `.env` into your shell:

```bash
set -a && source .env && set +a
```

Create exports based on `.env`:

```bash
export SDEP_BASE_URL="$BACKEND_BASE_URL"
```

```bash
export SDEP_TOKEN_URL="${SDEP_BASE_URL%/}/api/auth/v1/token"
```

```bash
export CLIENT_SIGNED_JWT_AUDIENCE="${BACKEND_KC_BASE_URL%/}/realms/sdep/protocol/openid-connect/token"
```

Then create the exports for one of the client-signed JWT test clients (e.g. `sdep-test-str.jwt`, or any other client in the table of [step 2a](#2a-local-testing)):

```bash
export CLIENT_ID=sdep-test-str.jwt
```

```bash
export KEY_FILE="tmp/$CLIENT_ID.private.pem"
```

```bash
export KID="$CLIENT_ID"
```

---

### 4b. PRE

You will receive the public key ID (`kid`) and connection details from team SDEP.

Based on this, equip your client environment.

For example as follows.

---

**Private key**

Create an export based on the private key file that you created in [step 2b](#2b-pre):

```bash
export KEY_FILE="your.private.pem";  echo KEY_FILE $KEY_FILE
```

---

**Public key and connection**

Create exports based on the values from team SDEP:

```bash
export SDEP_BASE_URL="as_received"; echo SDEP_BASE_URL $SDEP_BASE_URL
```

```bash
export SDEP_TOKEN_URL="as_received"; echo SDEP_TOKEN_URL $SDEP_TOKEN_URL
```

```bash
export CLIENT_ID="as_received"; echo CLIENT_ID $CLIENT_ID
```

```bash
export KID="as_received"; echo KID $KID
```

```bash
export CLIENT_SIGNED_JWT_AUDIENCE="as_received"; echo CLIENT_SIGNED_JWT_AUDIENCE $CLIENT_SIGNED_JWT_AUDIENCE
```

Explanation:

| Value                        | Purpose                                         | Will appear in JWT as |
| ---------------------------- | ----------------------------------------------- | --------------------- |
| `SDEP_BASE_URL`              | SDEP API base URL                               |                       |
| `SDEP_TOKEN_URL`             | SDEP API token endpoint (to authenticate)       |                       |
| `CLIENT_ID`                  | Client-signed JWT payload: issuer and subject   | `iss`, `sub`          |
| `KID`                        | Client-signed JWT header: public key identifier | `kid`                 |
| `CLIENT_SIGNED_JWT_AUDIENCE` | Client-signed JWT payload: audience **[1]**     | `aud`                 |

[1] This identifies the intended recipient of the JWT (the authorization server, e.g. Keycloak)

Always put the `kid` in the JWT header:

- Auth v1 (`/api/auth/v1/token`) accepts a JWT without `kid`, but then Keycloak picks the first key that matches, which fails during a key rotation (see [Step 11: Key rotation (as admin)](#step-11-key-rotation-as-admin))
- Auth v2 (`/api/auth/v2/token`, alpha) rejects a JWT without `kid` with `400`
- Auth v2 also requires `grant_type=client_credentials`, and rejects a missing or other value with `400`. Auth v1 ignores `grant_type`
- SDEP checks only that a `kid` is there, Keycloak rejects a `kid` that matches none of your keys (`401`)

---

### 4c. PRD

Same as [4b. PRE](#4b-pre).

## Step 5: Create a client-signed JWT (as machine)

To prepare for authentication.

---

### 5a. Local testing

For one-time usage (defined by the authorization server, repeat for each new authentication in [step 6a](#6a-local-testing)) and only valid for 60 seconds (defined by the invoked `create-client-signed-jwt.py`).

Programmatically, by example:

```bash
export CLIENT_SIGNED_JWT="$(
  uv run scripts/create-client-signed-jwt.py \
    --token-url "$CLIENT_SIGNED_JWT_AUDIENCE" \
    --client-id "$CLIENT_ID" \
    --key-file "$KEY_FILE" \
    --kid "$KID"
)"
```

Show the client-signed JWT:

```bash
echo $CLIENT_SIGNED_JWT
```

> This example uses Python; you can also implement this in your own stack.

Details:

- SDEP maps `client_signed_jwt` to the authorization server's standard OAuth `private_key_jwt` request fields
- The script sets the required claims (`iss`, `sub`, `aud`, `iat`, `exp`, `jti`) and the `RS256`/`kid` header

---

### 5b. PRE

Same as [5a. Local testing](#5a-local-testing).

---

### 5c. PRD

Same as [5a. Local testing](#5a-local-testing).

## Step 6: Authenticate (as machine)

### 6a. Local testing

Use the client-signed JWT within 60 seconds, and only once, to invoke the `/token` endpoint:

```bash
export TOKEN_RESPONSE="$(
  curl -sS -X POST "$SDEP_TOKEN_URL" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    --data-urlencode "grant_type=client_credentials" \
    --data-urlencode "client_id=$CLIENT_ID" \
    --data-urlencode "client_signed_jwt=$CLIENT_SIGNED_JWT"
)"
```

Show the token response:

```bash
echo "$TOKEN_RESPONSE" | jq .
```

Extract the access token (Bearer) from the token response:

```bash
export ACCESS_TOKEN="$(echo "$TOKEN_RESPONSE" | jq -er '.access_token')" \
  || { echo "❌ No access token:"; echo "$TOKEN_RESPONSE" | jq .; }
```

Remarks:

- The access token is used in the `Authorization` header when calling the API in the next step.
- The access token expires after **5 minutes**.
- Automate this step when your client needs long-running access.

---

### 6b. PRE

Same as [6a. Local testing](#6a-local-testing).

---

### 6c. PRD

Same as [6a. Local testing](#6a-local-testing).

## Step 7: Ping (as machine)

### 7a. Local testing

Verify the token with the role-agnostic ping endpoint:

```bash
curl -sS "$SDEP_BASE_URL/api/ping" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

A valid token returns `{"status": "OK"}`.

Reuse the same `ACCESS_TOKEN` for as many calls as needed, until it expires after 5 minutes.

---

### 7b. PRE

Same as [7a. Local testing](#7a-local-testing).

---

### 7c. PRD

Same as [7a. Local testing](#7a-local-testing).

## Step 8: Invoke the SDEP API (as machine)

### 8a. Local testing

See examples below, assume client environment is already set.

---

### 8b. PRE

Same as [8a. Local testing](#8a-local-testing).

---

### 8c. PRD

Same as [8a. Local testing](#8a-local-testing).

---

### 8d. Examples (CA)

*Only when having the competent authority role (CA).*

Count the own areas:

```bash
curl -sS "$SDEP_BASE_URL/api/ca/v1/areas/count" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Get the own areas (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/ca/v1/areas?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Example response:

```json
{
  "areas": [
    {
      "areaId": "58ff0814-3aa1-5019-9afb-3cd9f398602c",
      "areaName": "Amsterdam",
      "regulation": "all",
      "filename": "Amsterdam.zip",
      "competentAuthorityId": "c4ac8ccf-a281-5789-bad7-28dfac20ca7f",
      "competentAuthorityName": "Amsterdam (inclusief Weesp)",
      "createdAt": "2025-01-01T00:00:00Z"
    }
    ...
  ]
}
```

Get the activities in the own areas (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/ca/v1/activities?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Remarks:

- Results are scoped to the authenticated competent authority, based on the `client_id` in the access token
- See [API](./API_TECH.md) for the full endpoint list, including area upload and delete

---

**CA: Activity filters**

The activity endpoints accept four optional filters.

Count the own activities created in June 2025:

```bash
curl -sS -G "$SDEP_BASE_URL/api/ca/v1/activities/count" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  --data-urlencode "createdAtFrom=2025-06-01T00:00:00Z" \
  --data-urlencode "createdAtTo=2025-06-30T23:59:59Z" \
  | jq .
```

Example response (count):

```json
{
  "count": 42
}
```

Get the own activities for one area and one platform (first 2):

```bash
curl -sS -G "$SDEP_BASE_URL/api/ca/v1/activities" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  --data-urlencode "areaId=58ff0814-3aa1-5019-9afb-3cd9f398602c" \
  --data-urlencode "platformId=8e70f1e2-4c61-477b-89b8-0dbf25ab8b21" \
  --data-urlencode "limit=2" \
  | jq .
```

Remarks:

- Filters combine with AND, omitting a filter means no constraint on that dimension
- `createdAtFrom` and `createdAtTo` are inclusive and must be UTC (`Z` or `+00:00`); a datetime with no offset or another offset returns HTTP 400
- `platformId` and `areaId` are exact-match functional IDs, an invalid format returns HTTP 400
- Use `curl -G --data-urlencode` so the `:` in the timestamps is encoded for you
- For OR semantics, call the endpoint per value and combine the results client-side

---

### 8e. Examples (STR)

*Only when having the short-term rental platform role (STR).*

Count the areas:

```bash
curl -sS "$SDEP_BASE_URL/api/str/v1/areas/count" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Get the areas (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/str/v1/areas?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Example response:

```json
{
  "areas": [
    {
      "areaId": "86de11c8-1744-5241-9c82-a19444d7a6d8",
      "areaName": "Zwolle",
      "regulation": "all",
      "filename": "Zwolle.zip",
      "competentAuthorityId": "10f2b986-802c-537f-82d2-8069a25c6c11",
      "competentAuthorityName": "Zwolle",
      "createdAt": "2025-01-01T00:00:00Z"
    }
    ...
  ]
}
```

---

### 8f. Examples (AMA)

*Only when having the activity monitoring authority role (AMA).*

AMA serves the same read as STA, behind its own role: read-only and unscoped.

Get all activities (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/ama/v1/activities?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Example response:

```json
{
  "activities": [
    {
      "activityId": "550e8400-e29b-41d4-a716-446655440000",
      "activityName": "Amsterdam Summer Rental",
      "status": "finished",
      "areaId": "58ff0814-3aa1-5019-9afb-3cd9f398602c",
      "areaName": "Amsterdam",
      "competentAuthorityId": "c4ac8ccf-a281-5789-bad7-28dfac20ca7f",
      "competentAuthorityName": "Gemeente Amsterdam",
      "url": "http://example.com/amsterdam-myhouse-1",
      "address": {
        "thoroughfare": "Prinsengracht",
        "locatorDesignatorNumber": 263,
        "postCode": "1016GV",
        "postName": "Amsterdam",
        "fullAddress": "Prinsengracht 263, 1016GV Amsterdam"
      },
      "registrationNumber": "REG0001",
      "numberOfGuests": 4,
      "countryOfGuests": ["NLD", "DEU", "BEL", "N/A"],
      "temporal": {
        "startDatetime": "2025-06-01T14:00:00Z",
        "endDatetime": "2025-06-07T11:00:00Z"
      },
      "platformId": "8e70f1e2-4c61-477b-89b8-0dbf25ab8b21",
      "platformName": "Test STR 01 (interactive usage, persistent)",
      "createdAt": "2025-06-01T12:00:00Z"
    }
    ...
  ]
}
```

Remarks:

- AMA has no `status` and `flags` filters

---

### 8g. Examples (STA)

*Only when having the statistics authority role (STA).*

Count all activities:

```bash
curl -sS "$SDEP_BASE_URL/api/sta/v1/activities/count" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Get all activities (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/sta/v1/activities?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Example response:

```json
{
  "activities": [
    {
      "activityId": "550e8400-e29b-41d4-a716-446655440000",
      "activityName": "Amsterdam Summer Rental",
      "status": "finished",
      "areaId": "58ff0814-3aa1-5019-9afb-3cd9f398602c",
      "areaName": "Amsterdam",
      "competentAuthorityId": "c4ac8ccf-a281-5789-bad7-28dfac20ca7f",
      "competentAuthorityName": "Gemeente Amsterdam",
      "url": "http://example.com/amsterdam-myhouse-1",
      "address": {
        "thoroughfare": "Prinsengracht",
        "locatorDesignatorNumber": 263,
        "postCode": "1016GV",
        "postName": "Amsterdam",
        "fullAddress": "Prinsengracht 263, 1016GV Amsterdam"
      },
      "registrationNumber": "REG0001",
      "numberOfGuests": 4,
      "countryOfGuests": ["NLD", "DEU", "BEL", "N/A"],
      "temporal": {
        "startDatetime": "2025-06-01T14:00:00Z",
        "endDatetime": "2025-06-07T11:00:00Z"
      },
      "platformId": "8e70f1e2-4c61-477b-89b8-0dbf25ab8b21",
      "platformName": "Test STR 01 (interactive usage, persistent)",
      "createdAt": "2025-06-01T12:00:00Z"
    }
    ...
  ]
}
```

Remarks:

- Results are not scoped: they cover all competent authorities and all platforms
- `limit` defaults to 1000, which is also the maximum - page with `offset` and `/activities/count`
- Optional filters (AND semantics): `createdAtFrom`, `createdAtTo`, `platformId`, `areaId`, `competentAuthorityId`

---

### 8h. Examples (LSA, alpha, work in progress)

*Only when having the listing screening authority role (LSA).*

The screening authority reads the listings waiting to be screened, and posts the result back. Both
steps are listings (random checks), see [Listing](./LISTING_FUNC.md).

Count the listings waiting to be screened:

```bash
curl -sS "$SDEP_BASE_URL/api/lsa/v2/listings/count" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Get the listings waiting to be screened (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/lsa/v2/listings?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Example response:

```json
{
  "listings": [
    {
      "listingId": "amsterdam-listing-0001",
      "listingName": "Amsterdam Canal Apartment",
      "status": "pending",
      "areaId": "58ff0814-3aa1-5019-9afb-3cd9f398602c",
      "areaName": "Amsterdam",
      "competentAuthorityId": "c4ac8ccf-a281-5789-bad7-28dfac20ca7f",
      "competentAuthorityName": "Gemeente Amsterdam",
      "url": "http://example.com/amsterdam-myhouse-1",
      "address": {
        "thoroughfare": "Prinsengracht",
        "locatorDesignatorNumber": 263,
        "postCode": "1016GV",
        "postName": "Amsterdam",
        "fullAddress": "Prinsengracht 263, 1016GV Amsterdam"
      },
      "declaredAsShortTermRental": true,
      "registrationNumber": "REG0001",
      "flags": [],
      "submittedAt": "2026-09-01T09:00:00Z",
      "platformId": "8e70f1e2-4c61-477b-89b8-0dbf25ab8b21",
      "platformName": "Test STR 01 (interactive usage, persistent)",
      "createdAt": "2026-09-01T09:00:00Z"
    }
    ...
  ]
}
```

Post the screening result. `createdAt` is the version you screened, copied from the
response above:

```bash
curl -sS -X POST "$SDEP_BASE_URL/api/lsa/v2/listing-screenings/bulk" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "screenings": [
          {
            "platformId": "8e70f1e2-4c61-477b-89b8-0dbf25ab8b21",
            "listingId": "amsterdam-listing-0001",
            "createdAt": "2026-09-01T09:00:00Z",
            "flags": ["UNK"]
          }
        ]
      }' \
  | jq .
```

Remarks:

- The read is fixed to `pending` listings across every platform: the scope is not a filter and cannot be widened
- An empty `flags` array is a valid result: it moves the listing to `clear`
- `createdAt` is the concurrency token. If the platform corrected the listing in the meantime, the item is refused with `conflict_error` on `createdAt`, and the corrected listing shows up in your next read
- Optional filters (AND semantics): `createdAtFrom`, `createdAtTo`, `areaId`, `platformId`, `competentAuthorityId`

---

### 8i. Examples (LMA, alpha, work in progress)

*Only when having the listing monitoring authority role (LMA).*

LMA is read-only and unscoped, like STA. It reads listings in every lifecycle status.

Get all listings, any status (first 2):

```bash
curl -sS "$SDEP_BASE_URL/api/lma/v2/listings?limit=2" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Get only the flagged listings:

```bash
curl -sS -G "$SDEP_BASE_URL/api/lma/v2/listings" \
  --data-urlencode "status=flagged" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  | jq .
```

Example response:

```json
{
  "listings": [
    {
      "listingId": "amsterdam-listing-0001",
      "listingName": "Amsterdam Canal Apartment",
      "status": "flagged",
      "areaId": "58ff0814-3aa1-5019-9afb-3cd9f398602c",
      "areaName": "Amsterdam",
      "competentAuthorityId": "c4ac8ccf-a281-5789-bad7-28dfac20ca7f",
      "competentAuthorityName": "Gemeente Amsterdam",
      "url": "http://example.com/amsterdam-myhouse-1",
      "address": {
        "thoroughfare": "Prinsengracht",
        "locatorDesignatorNumber": 263,
        "postCode": "1016GV",
        "postName": "Amsterdam",
        "fullAddress": "Prinsengracht 263, 1016GV Amsterdam"
      },
      "declaredAsShortTermRental": true,
      "registrationNumber": "REG0001",
      "flags": ["UNK"],
      "submittedAt": "2026-09-01T09:00:00Z",
      "platformId": "8e70f1e2-4c61-477b-89b8-0dbf25ab8b21",
      "platformName": "Test STR 01 (interactive usage, persistent)",
      "createdAt": "2026-09-01T09:00:00Z"
    }
    ...
  ]
}
```

Remarks:

- LMA and STA v2 have the `status` and `flags` filters (comma-separated flag codes), CA v2 has `flags` only

## Step 9: In Swagger UI, authenticate (optional, as admin)

### 9a. Local testing

Make sure your environment is prepared for client-signed JWT (see [step 1a](#1a-local-testing)).

First obtain a `Bearer` token:

- Programmatically, see [step 6a](#6a-local-testing); or
- In the Swagger UI, via the token endpoint - http://localhost:8000/api/auth/v1/docs
  - As `client_id`, enter a test client id
  - As `client_secret`, make empty, so that "send empty value" gets checked
  - As `client_signed_jwt`, enter a one-off client-signed JWT that you generated in [5a. Local testing](#5a-local-testing)
  - As `grant_type`, keep it as `client_credentials`

Then, in the Swagger UI, navigate to your endpoints page (CA, STR, ...), from http://localhost:8000/api/docs.

At your endpoints page, select **Authorize** and paste the `Bearer` token.

---

### 9b. PRE

N/A in PRE for client-signed JWT, see [Client ID & secret authentication](./GET_STARTED_CLIENT_ID_SECRET.md#7b-pre) instead.

---

### 9c. PRD

First obtain a `Bearer` token:

- Programmatically, see [step 6c](#6c-prd); or
- In the Swagger UI, via the token endpoint - https://sdep.gov.nl/api/auth/v1/docs#/auth/post_auth_token
  - As `client_id`, enter your client id
  - As `client_secret`, make empty, so that "send empty value" gets checked
  - As `client_signed_jwt`, enter a one-off client-signed JWT that you generated in [step 5c](#5c-prd)
  - As `grant_type`, keep it as `client_credentials`

Then, in the Swagger UI, navigate to your endpoints (CA, STR, ...), from https://sdep.gov.nl/api/docs.

At your endpoints page, select **Authorize** and paste the `Bearer` token.

## Step 10: In Swagger UI, invoke the SDEP API (optional, as admin)

### 10a. Local testing

Once authorized in Swagger UI (see [step 9a](#9a-local-testing)), try out the other endpoints of your role:

- Open an endpoint, select **Try it out**, fill in the parameters, and select **Execute**
- Swagger UI shows the request as a `curl` command, plus the response
- Only the endpoints of your role are allowed, others return `403 Forbidden`

---

### 10b. PRE

N/A in PRE for client-signed JWT, see [Client ID & secret authentication](./GET_STARTED_CLIENT_ID_SECRET.md#8b-pre) instead.

---

### 10c. PRD

Same as [10a. Local testing](#10a-local-testing).

## Step 11: Key rotation (as admin)

This allows integration partners to replace their signing keys without interrupting existing connections.

**How it works:**

1. You generate a new key pair and share the new public key with SDEP.
2. SDEP registers the new public key alongside your existing key, with a new `kid` (Key ID), and sends you this new `kid`. Both keys will be accepted during the transition period.
3. You switch to signing JWTs with your new private key, and include the new `kid` from step 2 in the JWT header.
4. Once you confirm the switch is complete, SDEP removes the old public key.
5. If not confirmed, the old key will be removed after 1 week (SDEP-NL)

**Impact:**

- No immediate changes will be required to your existing integration.
- During a key rotation, both the old and new keys will be supported temporarily.
- Your JWTs must include the correct `kid` during rotation to identify the signing key (required in Auth v2, still optional in Auth v1)
- We will coordinate the rotation with you to avoid service interruptions.

**Disclaimer**:

- As integration partner, you are responsible to rotate your keys periodically, e.g. every 6-12 months.
- SDEP-NL will expire keys, this process will be effectuated within 1 year after go-live (2026 > 2027)

---

### 11a. Local testing

Delete the generated private keys:

```bash
rm tmp/*.private.pem
```

Generate new keypairs and machine clients:

```bash
make keycloak-generate-machine-clients
```

Load the new public keys into Keycloak:

```bash
make keycloak-configure
```

---

### 11b. PRE

Rotate a key by coordinating the public-key update with SDEP:

1. Generate a new private/public key pair.
2. Send the new public key to SDEP.
3. Wait for SDEP to assign and confirm the new `kid`.
4. Start signing new client-signed JWTs with the new private key and `kid`.
5. Keep the old private key only until SDEP confirms it is no longer accepted.

---

### 11c. PRD

Same as [11b. PRE](#11b-pre).
