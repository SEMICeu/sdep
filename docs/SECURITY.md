<h1>Security</h1>

SDEP is an **API-first application** designed for **machine-to-machine (M2M) integrations**.

This document describes security considerations for the application scope.

<h2>Table of contents</h2>

- [Identification](#identification)
- [Authentication and authorization](#authentication-and-authorization)
- [Smaller platforms](#smaller-platforms)
- [Audit log](#audit-log)
- [OWASP](#owasp)
- [XSS, CSP, SQL, path (injection)](#xss-csp-sql-path-injection)
- [CSRF](#csrf)
- [Swagger UI](#swagger-ui)
- [File upload](#file-upload)
- [File download (Content-Disposition)](#file-download-content-disposition)
- [Malware scanning](#malware-scanning)
  - [Zip check](#zip-check)
  - [ClamAV limits](#clamav-limits)
- [Secrets](#secrets)
- [Functional ID secret](#functional-id-secret)
- [Security headers](#security-headers)
- [Middleware ordering](#middleware-ordering)
- [Security headers, DNS, TLS](#security-headers-dns-tls)
- [Rate limiting (throttling)](#rate-limiting-throttling)
- [Dependency version pinning](#dependency-version-pinning)
- [Non-root](#non-root)
- [Container image scans](#container-image-scans)
- [Authentication and authorization (details)](#authentication-and-authorization-details)
- [Audit log (details)](#audit-log-details)

*This document applies to the application scope only (CI/CD-aspects are outside the scope of this repo).*

## Identification

Confidential machine clients must be identified upfront. This is assumed to be handled through established operational processes and is therefore outside the scope of this document.

## Authentication and authorization

For machine authentication, SDEP supports **OAuth 2.0** with the Client Credentials Grant (`grant_type=client_credentials`).

- OAuth 2.0 with the Client Credentials Grant is the standard framework for trusted machine-to-machine (M2M) communication.
  - It uses one underlying **Client Credentials Flow**, designed for machine-to-machine communication without an end-user context.
  - It supports two types of **Client Authentication**, to authenticate against a same "token endpoint".
- On successful authentication, clients acquire a **Bearer Access Token**.
  - The access token is used to invoke the actual (authorized) endpoints.
  - The access token is short-lived, and should be refreshed frequently (programmatically).

**Client authentication** types are:

- **Client-Signed JWT**
  - The client generates a short-lived JSON Web Token (JWT) and signs it using its own private key (`private_key_jwt`).
  - An Authorization Server validates this request using the client's registered public key, offering a higher level of security since no shared secrets are transmitted over the wire.
- **Client ID & Secret**
  - The client sends a static symmetric shared secret to an Authorization Server (`client_secret_post` / `client_secret_basic`).

**Client-signed JWT** is regarded as the **most secure**:

- The OAuth 2.0 Security Best Current Practice (RFC 9700, section 2.5) recommends asymmetric client authentication (private-key JWT per RFC 7523) over shared secrets.
  - The authorization server stores no symmetric key.
  - There is no shared credential to leak.
  - <https://datatracker.ietf.org/doc/html/rfc9700#section-2.5>
- Client-signed JWTs avoid distributing long-lived shared secrets to API clients.
- The client proves possession of its private key by signing a short-lived JWT for each token request.
  - SDEP and Keycloak only need the corresponding public key to verify it.
- Key rotation becomes explicit.
  - Private key material stays outside SDEP configuration.
- Interactive testing in the Swagger UI is supported.
  - But, it requires a programmatic call to the `/token` endpoint first, in order to acquire a bearer token.

The **Authorization Server** for the reference implementation in this repository is **Keycloak** .

---

**Specification**

- **Client Credentials Grant** (RFC 6749, section 4.4) - <https://datatracker.ietf.org/doc/html/rfc6749#section-4.4>
- **Client-Signed JWT** (RFC 7523) - <https://datatracker.ietf.org/doc/html/rfc7523>
- **Client ID & Secret** (RFC 6749, section 2.3.1) - <https://datatracker.ietf.org/doc/html/rfc6749#section-2.3.1>

---

**Implementation**

SDEP supports both authentication methods, via the same `/token` endpoint:

- Client-signed JWT is always available, it is the most secure method
- Client ID & secret is an optional add-on, for easy testing in the Swagger UI
  - Off by default, `CLIENT_SECRET_AUTH_ENABLED=true` enables it
  - Recommended for local and test environments only, not for production
- Each method gets its own client (account), so the two do not see each other's data

Guidance per method:

- [Client-signed JWT authentication](./GET_STARTED_CLIENT_SIGNED_JWT.md)
- [Client ID & secret authentication](./GET_STARTED_CLIENT_ID_SECRET.md)

---

**Authentication**

Authentication (obtaining a bearer token) proves who the client is, and can take place at the same `/token` endpoint, via:

- Client-signed JWT (`client_signed_jwt`)
- Client secret (`client_id` and `client_secret`)

The Swagger UI **Authorize** button follows the application configuration `CLIENT_SECRET_AUTH_ENABLED`.

- When `CLIENT_SECRET_AUTH_ENABLED` is `true`:
  - The Swagger UI uses the OAuth 2.0 Client Credentials flow with client-secret authentication (client id and secret).
- When `CLIENT_SECRET_AUTH_ENABLED` is `false`:
  - The Swagger UI accepts a Bearer token that the operator obtained out of band with a client-signed JWT, because Swagger cannot sign a client JWT itself.

---

**A note on 2FA**

Software, scripts, and servers cannot approve push notifications or type one-time passcodes. M2M authentication therefore uses non-interactive, cryptographic credentials, instead of human-style two-factor authentication (2FA).

---

**Authorization**

Authorization determines what the client is allowed to do.

- Based on the client's identity and pre-configured permissions, the server issues an access token containing specific **scopes** (roles).
- The client then presents this as a Bearer token during API calls to access protected resources.

Supported scopes (roles) are:

| Scope (role) | Purpose                              |
| :----------- | :----------------------------------- |
| `sdep_ca`    | Competent Authority access           |
| `sdep_str`   | STR Platform access                  |
| `sdep_sta`   | Statistics authority access          |
| `sdep_lsa`   | Listing screening authority access   |
| `sdep_lma`   | Listing monitoring authority access  |
| `sdep_ama`   | Activity monitoring authority access |
| `sdep_read`  | Read operations                      |
| `sdep_write` | Write operations                     |

---

**JWT claims**

JWT Claims used by the application:

| Claim                | Maps to                                                                                                                                    |
| :------------------- | :----------------------------------------------------------------------------------------------------------------------------------------- |
| `client_id`          | Private client ID of the Platform or Competent Authority, linked to its public `platformId` or `competentAuthorityId` but separate from it |
| `client_name`        | Platform or Competent Authority display name                                                                                               |
| `realm_access.roles` | Role-based authorization                                                                                                                   |

## Smaller platforms

Smaller platforms can delegate SDEP API-invocation to a third party.

In that case, the platform arranges data submission with that third party. The third party becomes registered in SDEP.

## Audit log

The audit log, implemented in [`audit.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/security/audit.py), logs "**who** did **what**, **where**, **when**, **from where**, and with what **result**".

Scope:

- (Yet) for technical management only (troubleshooting security, performance, ...)
- Enough context to reconstruct important actions
- No sensitive (personal) data

Implementation approach as follows.

---

**Middleware-based audit capture**

A Starlette `BaseHTTPMiddleware` intercepts each request/response cycle and creates an audit record for every relevant interaction.

---

**Non-blocking audit writes**

Audit records are persisted asynchronously using `asyncio.create_task()`, so audit logging does not block or delay the application response path.

---

**Primary output: `audit_log` database table**

Audit records are written to the `audit_log` table in the application database.

- **Append-only:** records are inserted only; existing audit records are not updated or deleted.
- **Error-resilient:** audit write failures are logged, but they do not interrupt or fail the original request.
- **Application-managed retention:** database retention is handled by the application and may be shorter than external log retention.

---

**Secondary output: structured JSON to stdout**

Each audit record is also emitted as a single-line structured JSON object to stdout.

---

**Complementary access paths**

Together, the database table and stdout output provide complementary access paths:

- **Database audit log:** convenient for application-level querying, investigation, and short-to-medium-term retention.
- **Stdout:** useful for real-time operational visibility, for example when viewing container logs.
- **Stdout → external log management:** stdout can be collected by the runtime environment and forwarded to external log tooling, such as an Elastic/Kibana-based stack, for centralized search and longer retention.

---

**Deployment and log shipping are out of scope**

- This document defines how the application produces audit records and where it emits them.
- (Kubernetes) deployment details and external log management configuration are outside the scope of this repo.

---

For more details, see section [Audit log (details)](#audit-log-details).

## OWASP

Measures taken based on:

- <https://owasp.org/Top10/2025/>
- <https://owasp.org/API-Security/editions/2023/en/0x00-header/>

| ID             | Subject                                         | Explanation                                                 | Measure                                                                                               |
| :------------- | :---------------------------------------------- | :---------------------------------------------------------- | :---------------------------------------------------------------------------------------------------- |
| **A01:2025**   | Broken Access Control                           | Unauthorized access to data or functions                    | Endpoints secured by OAuth 2.0 with JWT                                                               |
| **A02:2025**   | Security misconfiguration                       | Bad configurations, insecure defaults, environment mistakes | Externalized config (`config.py`)                                                                     |
| **A03:2025**   | Software supply chain failures                  | Vulnerabilities in dependencies and external libraries      | [Container image scans](#container-image-scans) (part of CI/CD)                                       |
| **A04:2025**   | Cryptographic failures                          | Failures in encryption, key management                      | TLS terminated at the gateway; RS256 for JWT in the IAM (e.g. Keycloak), both CI/CD                   |
| **A05:2025**   | Injection                                       | SQL, XSS, command, path injection                           | See [XSS, CSP, SQL, Path (Injection)](#xss-csp-sql-path-injection) below                              |
| **A06:2025**   | Insecure design                                 | Security not considered at design/architecture phase        | Security by design (SDEP documentation)                                                               |
| **A07:2025**   | Authentication Failures                         | Weak login, session management or credential handling       | Endpoints secured by OAuth 2.0 with JWT                                                               |
| **A08:2025**   | Software or data integrity failures             | Failures in ensuring data or code integrity                 | Pydantic validation (application), source code control (CI/CD)                                        |
| **A09:2025**   | Logging and alerting failures                   | Insufficient logging, monitoring or alerting                | Audit log                                                                                             |
| **A10:2025**   | Mishandling of exceptional conditions           | Improper handling of errors, edge cases, unexpected input   | Exception handling (`exception_handlers.py`)                                                          |
| **API1:2023**  | Broken Object Level Authorization               | Access to objects by manipulating IDs                       | Object-level scoping via JWT `client_id` in the service/CRUD layer                                    |
| **API2:2023**  | Broken Authentication                           | Flawed identity verification                                | OAuth 2.0 with JWT (RS256), JWKS key rotation, token proxy timeout                                    |
| **API3:2023**  | Broken Object Property Level Authorization      | Exposing or modifying properties without authorization      | Pydantic schemas (explicit fields, no mass assignment, `frozen=True` on auth models)                  |
| **API4:2023**  | Unrestricted Resource Consumption               | Missing limits allowing DoS or cost exploitation            | `401` before the body is read; upload, batch and pagination limits; rate limiting at deployment level |
| **API5:2023**  | Broken Function Level Authorization             | Access to admin or restricted functions                     | Role-based endpoint protection via `RequireRoles`                                                     |
| **API6:2023**  | Unrestricted Access to Sensitive Business Flows | Automated abuse of business operations at scale             | Not applicable: M2M only, client registration is process-controlled                                   |
| **API7:2023**  | Server-Side Request Forgery                     | Fetching remote resources from user-supplied URLs           | Not applicable: no user-supplied URL fetching, the IAM URL is server-configured                       |
| **API8:2023**  | Security Misconfiguration                       | Inappropriate hardening across the stack                    | Security headers, TLS, non-root container, no stack traces in responses                               |
| **API9:2023**  | Improper Inventory Management                   | No visibility of API assets and versions                    | Versioned API mounts (`/api/{domain}/v1`); auto-generated OpenAPI docs                                |
| **API10:2023** | Unsafe Consumption of APIs                      | External APIs integrated without security controls          | IAM (e.g. Keycloak) integration with TLS, timeout (10 s), JWKS caching                                |

## XSS, CSP, SQL, path (injection)

---

**XSS, CSP**

A **Cross-Site Scripting attack (XSS)** has three phases:

1. **Input** - the attacker injects malicious content (e.g. `<script>`)
2. **Storage / Reflection** - the application returns that content to a user
3. **Output / Execution** - the browser executes the script

SDEP mitigates these phases as follows.

**Input** is validated and rejected, to avoid injection.

- Server-side validation by FastAPI and Pydantic
- Rejects incorrect data types before the handler runs

**Output** is escaped, to avoid returning executable content:

- FastAPI automatically JSON-serializes all responses
- Special characters (`<`, `>`, `"`, `'`) are escaped in JSON output

**A strict Content Security Policy header (CSP)** is added, to avoid foreign script execution in the browser:

- Implemented in the [`headers.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/security/headers.py) middleware (tells the browser which sources are allowed to execute, and blocks everything else)
- Every path has the same CSP, including the Swagger UI pages: only files that SDEP serves itself
- Inline scripts and styles are blocked (no `'unsafe-inline'`), see [Swagger UI](#swagger-ui)

---

**SQL**

A **SQL injection** attack manipulates database queries by inserting malicious SQL fragments into user input (e.g. `' OR 1=1 --`), potentially reading, modifying, or deleting data.

SQL injection is mitigated by design through the technology stack:

- All database access uses **SQLAlchemy ORM** with its query builder API (`select()`, `insert()`, `update()`, `delete()`)
- All user-supplied values are passed as **bound parameters** - SQLAlchemy never interpolates values into SQL strings
- There are **no raw SQL strings** anywhere in the codebase (including audit log retention, which also uses the SQLAlchemy query builder)
- Pydantic validates and constrains all input **before** it reaches the database layer (type checks, max lengths, regex patterns)

---

**Path**

A **path traversal** attack manipulates file paths by inserting directory traversal sequences (e.g. `../../etc/passwd`) into user input, potentially reading or overwriting files outside the intended directory.

Path traversal is mitigated by design through the application architecture:

- **No filesystem operations on user-supplied input** - uploaded files are read into memory and stored as binary blobs (`LargeBinary`) in the database, not written to disk
- The uploaded filename is stored as metadata in the database only; it is **never used to construct filesystem paths**
- All functional IDs (used in URL path parameters and form fields) are validated against a strict alphanumeric pattern (`^[A-Za-z0-9\-]+$` in [`common.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/schemas/common.py)), which rejects path traversal characters (`/`, `\`, `.`, `..`)
- A new functional ID that a client supplies must be a lowercase UUID as well (`FUNCTIONAL_ID_UUID_REQUIRED`, default `true`), so it cannot collide with an ID of another client, see [ID management](./ARCHITECTURE_TECH.md#id-management)
- JWT claims used as identifiers (`client_id`) are validated against a similarly strict pattern (`^[A-Za-z0-9._-]+$`), which additionally permits `.` and `_` for Keycloak client naming while still rejecting path separators (`/`, `\`)

## CSRF

Cross-Site Request Forgery (CSRF) allows an attacker to trick a logged-in user into performing actions they didn't intend to do (via another website).

Cross-Site Request Forgery (CSRF) is not applicable for SDEP:

- SDEP uses stateless JWT bearer tokens in the `Authorization` header, not cookies - a browser cannot automatically attach credentials to a forged request, so CSRF is not possible
- Swagger UI authenticates via the same bearer token mechanism - no cookies are used, so CSRF-tokens and cookie attributes (`SameSite=Strict; Secure; HttpOnly`) do not apply

See also [`security.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/common/security.py) (`OAuth2ClientCredentials`).

## Swagger UI

The Swagger UI is intentionally served publicly by FastAPI without authentication, because the API itself is open source.

- As such, exposing the API documentation is considered an accepted and safe design decision rather than a security risk
- Potential risks related to public Swagger UI exposure and unauthorized access to API documentation are therefore not applicable in this context

Unauthorized usage of API endpoints is mitigated through the OAuth 2.0 Client Credentials flow using JWT bearer tokens.

SDEP serves the files of Swagger UI itself, from `backend/app/static`:

- The browser loads no script from another site (CDN), so a changed file over there cannot read the token of a user
- The version is fixed, and part of the folder name, e.g. `swagger-ui-5.36.0`
- The pages hold no inline script or style, so they work under the same strict CSP as the API

To update Swagger UI:

1. Download the package from npm, with `npm pack swagger-ui-dist@<version>`
   - npm checks the hash of the package
2. Copy these files, unchanged, into a new folder `backend/app/static/swagger-ui-<version>`:
   - `swagger-ui-bundle.js`, `swagger-ui.css`, `favicon-32x32.png`, `LICENSE` and `NOTICE`
3. Set the new folder name in `SWAGGER_UI_PATH`, in `backend/app/api/common/docs_pages.py`
4. Remove the old folder
5. Run `make -C backend test`
6. Open a docs page in the browser, e.g. `/api/auth/v1/docs`
   - Check that the browser console shows no CSP errors

## File upload

File upload is implemented in [`areas.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/domains/ca/routers/areas.py) (`post_area`).

File uploads are protected by:

- **Format:**
  - Only `.zip` files are accepted (validated by filename extension, ZIP magic bytes `PK\x03\x04`)
  - The zip must be complete: its file list (central directory) is there, checked without unpacking
  - Non-zip uploads return `422`, before the malware scan
- **Plain zip only:**
  - A zip that ClamAV cannot check completely is refused (`422`), e.g. an encrypted zip, see [Zip check](#zip-check)
- **Size:**
  - Max 1 MiB (`MAX_FILE_SIZE = 1_048_576`)
  - Oversized uploads return `422`
- **Malware scanning:**
  - Uploads are scanned with ClamAV before being accepted; infected files return `400`.
  - A scan that could not run (ClamAV unreachable, timeout, ClamAV `ERROR`) returns `503`: the file is still refused, but the client learns to retry later instead of that its file is suspect
- **Filename sanitization at upload time:**
  - The uploaded filename is sanitized before it is stored in the database, using the shared [`filename.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/common/filename.py) utility (`sanitize_upload_filename`).
  - Malicious filenames are never persisted.
- **Sanitization**:
  - Path separators are stripped (extracts basename from Unix `/` and Windows `\` paths)
  - Control characters (C0 range `\x00`-`\x1f`, CR, LF), double quotes, and backslashes are removed
  - Leading/trailing dots and whitespace are stripped; consecutive dots are collapsed
  - If the resulting base name (before `.zip`) is empty, the upload is rejected with `422`
  - Filenames exceeding 64 characters after sanitization are rejected with `422`

This works together with the download-time sanitization and RFC 5987 encoding, described in [File Download (Content-Disposition)](#file-download-content-disposition). Defense-in-depth: malicious filenames are rejected at upload, re-sanitized at download, and safely encoded in the response header.

## File download (Content-Disposition)

Area file downloads construct the `Content-Disposition` header using the shared [`filename.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/common/filename.py) utility. This complements the upload-time sanitization described in [File Upload](#file-upload) with two download-time measures:

---

**Defense-in-depth re-sanitization (`sanitize_download_filename`)**

As a second line of defense, the download path re-sanitizes the stored filename before constructing the header.

- Re-sanitization can strip all characters, e.g. a filename consisting entirely of control characters
- Rather than emitting an empty `Content-Disposition` filename, the function then returns the literal string `"download"`, so the client always receives a usable filename
- In practice this cannot occur: upload-time sanitization (see [File Upload](#file-upload)) already rejects such filenames - the fallback is a defensive guard only

---

**RFC 5987 encoding (`content_disposition_header`)**

The header is encoded per [RFC 5987](https://datatracker.ietf.org/doc/html/rfc5987), which defines how to include non-ASCII characters in HTTP header field parameters. Both `filename=` and `filename*=` are emitted:

```
Content-Disposition: attachment; filename="ascii-safe.zip"; filename*=UTF-8''percent-encoded.zip
```

- `filename="..."` is the ASCII-safe fallback for legacy clients (non-ASCII characters are replaced with `_`)
- `filename*=UTF-8''...` is the RFC 5987 form for modern clients, using UTF-8 encoding with percent-encoded characters (via `urllib.parse.quote`)
- When both are present, compliant clients prefer `filename*=` over `filename=` (per [RFC 6266, section 4.3](https://datatracker.ietf.org/doc/html/rfc6266#section-4.3))

RFC 5987 solves three problems:

- **Non-ASCII filenames:** characters like `é`, `ü`, or `ñ` are percent-encoded instead of being silently dropped or causing encoding errors
- **Header injection prevention:** percent-encoding neutralizes characters that would otherwise break HTTP header syntax (CR, LF, `"`, `;`)
- **Cross-browser compatibility:** the dual `filename=` / `filename*=` pattern ensures all clients receive a usable filename, regardless of their RFC 5987 support

## Malware scanning

The application uses ClamAV for malware scanning of uploaded files. Configuration is done via environment variables:

| Environment variable          | Default | Description                                 |
| :---------------------------- | :------ | :------------------------------------------ |
| `MALWARE_SCAN_ENABLED`        | `true`  | Enables or disables upload malware scanning |
| `MALWARE_SCAN_CLAMAV_HOST`    | `""`    | ClamAV daemon host                          |
| `MALWARE_SCAN_CLAMAV_PORT`    | `3310`  | ClamAV daemon port                          |
| `MALWARE_SCAN_CLAMAV_TIMEOUT` | `10`    | ClamAV scan timeout in seconds              |

For local testing, Docker Compose starts ClamAV together with the rest of the stack:

```sh
make up
```

This uses `docker-compose.yml` through the top-level Makefile, and loads `.env` plus `.env.extra` when that optional override file exists.

The malware scan is tested automatically. To test malware detection manually, generate an EICAR test archive:

```sh
scripts/generate-eicar-zip.sh
```

Upload the generated file shown by the script through the CA area upload endpoint. The upload should be rejected with `400` because ClamAV detects the EICAR test signature.

---

### Zip check

ClamAV cannot read every file in a zip.

- It skips such a file without an alert, and calls the zip clean.
- So SDEP only accepts a plain zip, and refuses the others before the malware scan (`422`).

| Refused                                  | Why                                                        |
| ---------------------------------------- | ---------------------------------------------------------- |
| Encrypted file                           | ClamAV cannot look inside it                               |
| zip64 format, meant for very large files | ClamAV skips it **[1]**                                    |
| Other method than Deflate, BZip2 or none | ClamAV skips it, e.g. LZMA                                 |
| Same file listed twice                   | ClamAV skips it                                            |
| Header differs from the file list        | ClamAV reads the header, a zip program reads the file list |
| A zip inside the zip **[2]**             | It can hide all of the above one level deeper              |
| Other archive inside the zip **[3]**     | It can hide such a zip as well                             |
| More than 100 MiB after unpacking        | A zip bomb, an area needs far less                         |

[1] zip64:

- ClamAV knows about it, see [issue 1527](https://github.com/Cisco-Talos/clamav/issues/1527).
- A fix is in progress, but not in a release yet, see [pull request 1845](https://github.com/Cisco-Talos/clamav/pull/1845).
- SDEP can accept zip64 again, once ClamAV finds a test virus in such a file.
- An area of at most 1 MiB does not need zip64.
- When a zip library writes it anyway, turn it off there.

[2] A zip inside the zip is found by its content, also under another name or with extra bytes around it.

- Office files, such as `.docx` and `.xlsx`, are zips too, so leave them out of the upload.
- The files of a shapefile (e.g. `.shp`, `.shx`, `.dbf`, `.prj`) are not zips.

[3] 7z, RAR, gzip, bzip2, xz and tar, found by their first bytes.

The check is in `backend/app/security/zip_check.py`.

- It reads the headers, and then unpacks each file to search the content.
- It unpacks in parts of 1 MiB, and stops at 100 MiB, so a zip bomb cannot fill the memory.

---

### ClamAV limits

ClamAV must not call a file clean, when it did not scan all of it.

- A small zip can hold a lot of data, e.g. a zip of 1 MiB can hold hundreds of MB of zeros.
- ClamAV unpacks the zip, and stops at its limits.

The [Zip check](#zip-check) already refuses a zip of more than 100 MiB after unpacking (`422`). The ClamAV limits are the second barrier.

These settings (assumed to be deployed) make ClamAV report such a file as "virus found", so SDEP refuses it (`400`):

| Setting                 | Value  | ClamAV default | Meaning                                     |
| ----------------------- | ------ | -------------- | ------------------------------------------- |
| `AlertExceedsMax`       | "yes"  | "no"           | Report an upload that exceeds a limit       |
| `AlertEncryptedArchive` | "yes"  | "no"           | Report an encrypted archive, also in a zip  |
| `MaxScanSize`           | `512M` | `400M`         | Total, the zip and all files in it together |
| `MaxFileSize`           | `512M` | `100M`         | Size of one file after unpacking            |

**Keep `MaxScanSize` and `MaxFileSize` the same.** `MaxFileSize` must never be lower than `MaxScanSize`:

- At `MaxFileSize`, ClamAV cuts off a file inside a zip, without an alert (also not with `AlertExceedsMax`)
- At `MaxScanSize`, ClamAV does give an alert
- With the same value for both, a file that is cut off always exceeds `MaxScanSize` too
  - The zip itself also counts for the total

Example: a file of 600M in a small zip, with a virus at the end.

| `MaxFileSize` | `MaxScanSize` | What happens                                  | Answer      |
| ------------- | ------------- | --------------------------------------------- | ----------- |
| `110M`        | `440M`        | Cut off at 110M, the total stays below 440M   | Clean       |
| `512M`        | `512M`        | Cut off at 512M, with the zip it is over 512M | Virus found |

Where to set them:

- Local stack: in `docker-compose.yml`
- Deployment: in the `clamd.conf` of its own ClamAV, and test them there

Two basic tests, with a clean file and a test virus:

- `make test-malware`: calls the scan module directly, with a local ClamAV
- `make test-upload`: uploads through the API, also on a deployed environment

## Secrets

To avoid data leaks, secrets are externalized in [`config.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/config.py).

---

## Functional ID secret

`FUNCTIONAL_ID_SECRET` is the key behind the functional IDs that SDEP generates, see [ID management](./ARCHITECTURE_TECH.md#id-management).

- Purpose: nobody without the key can compute an ID, so nobody can claim another owner's ID first, or check a guess of a record's content
- It is not a login credential: a leak gives no access to data
- One key per environment, never shared between environments
- `DTAP` is required, to make sure that every environment other than `DEV` uses its own key of at least 32 characters, and never the local default
- Rotate it only after a leak, and keep a copy in a vault:
  - A new or lost key gives an identical record without an ID another ID
  - So a record that is resent without an ID after the change is stored again (a duplicate)
  - A record with its own ID is not affected
  - Records that are already stored, and their IDs, stay valid

## Security headers

To avoid misuse on various layers, HTTP-headers are hardened in [`main.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/main.py) and [`headers.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/security/headers.py):

| Layer                           | HTTP-header                                                                                                | Avoids                                                                |
| :------------------------------ | :--------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| API version                     | `API-Version: <major.minor.patch>` on every response **[1]**                                               | Clients guessing which release serves them                            |
| Cache control (sensitive paths) | `Cache-Control: no-store, no-cache, must-revalidate, proxy-revalidate, max-age=0` on every API domain path | Cached responses leaking authentication tokens or personal data       |
| Content security                | `Content-Security-Policy: default-src 'self'; script-src 'self'; ...` (CSP)                                | Cross-site scripting (XSS), code injection, and data exfiltration     |
| Cross-origin                    | `Cross-Origin-Embedder-Policy: require-corp` (COEP) **[2]**                                                | Cross-origin resource leaks via embedded content                      |
| Cross-origin                    | `Cross-Origin-Opener-Policy: same-origin` (COOP)                                                           | Browsing context from cross-origin openers                            |
| Cross-origin                    | `Cross-Origin-Resource-Policy: same-origin` (CORP)                                                         | Other origins loading SDEP responses                                  |
| Encryption                      | `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload` (HSTS)                           | Plain (unencrypted) HTTP-sniffing                                     |
| Frame protection                | `frame-ancestors 'none'`                                                                                   | Clickjacking                                                          |
| Frame protection                | `X-Frame-Options: DENY`                                                                                    | Clickjacking                                                          |
| MIME protection                 | `X-Content-Type-Options: nosniff`                                                                          | MIME-sniffing                                                         |
| Permissions                     | `Permissions-Policy: geolocation=(), microphone=(), camera=(), ...` **[3]**                                | Unauthorized access to device features (geolocation, microphone, ...) |
| Referrer policy                 | `Referrer-Policy: no-referrer`                                                                             | Information leakage via Referer                                       |
| Request ID                      | `X-Request-ID: <uuid4>` on every audited response, the `requestId` of its audit record                     | Support searching the audit log by time and client, instead of one ID |

[1] The release version; the contract major is in the path (NLgov REST API Design Rules `/core/version-header`, see [API](./API_TECH.md#nlgov-rest-api-design-rules-compliance)).

[2] Consider `unsafe-none` when encountering 504 issues in deployment.

[3] Full value: `geolocation=(), microphone=(), camera=(), payment=(), usb=(), magnetometer=(), gyroscope=()`.

Although CI/CD-related aspects are outside the scope of this repo, test results for SDEP-NL are as follows.

- SDEP-NL scores `A+` on [securityheaders.com](https://securityheaders.com/?q=https%3A%2F%2Fsdep.gov.nl)
- This validates that response headers provide adequate browser-side protection

**CORS policy: no cross-origin access.** SDEP grants no origin access to the API. There is no CORS middleware and no `Access-Control-Allow-Origin` header, so a browser denies every cross-origin request by default, the most restrictive outcome. This is the deliberate policy, not an omission (NLgov REST API Design Rules `/core/transport/cors`, see [API](./API_TECH.md#nlgov-rest-api-design-rules-compliance)):

- SDEP is a backend API consumed by server-side clients using machine-to-machine (M2M) OAuth 2.0 tokens
  - Server-to-server calls do not go through a browser
  - So CORS is never triggered
- Swagger UI is served from the same origin as the API
  - So its requests are same-origin and CORS does not apply
- Should a browser client ever need access (e.g. a monitoring dashboard on another origin), add Starlette's `CORSMiddleware` with that one origin allowlisted; never `*`

## Middleware ordering

Starlette processes middleware LIFO (last added = outermost = runs first). In `main.py`:

1. **SecurityHeadersMiddleware** (outermost) - added last, runs first
2. **AuditLogMiddleware** - runs inside security headers, so every response below is audited
3. **BearerRequiredMiddleware** - returns `401` for a protected path without a bearer header, before the body is read
4. **UploadSizeLimitMiddleware** (innermost) - added first, returns `413` for an oversize area upload, before the body is parsed

The bearer check runs before the size check, so an anonymous oversize upload gets `401`, not `413`. It checks only that the header is there, the token itself is verified by `RequireRoles`.

## Security headers, DNS, TLS

Although deployment aspects are outside the scope of this repo, additional test results for SDEP-NL are as follows.

- SDEP-NL scores `100%` on [internet.nl](https://internet.nl/site/sdep.gov.nl)
- This validates that transport-level security is correctly applied (poor basic configuration would increase the attack surface)

## Rate limiting (throttling)

Rate limiting protects the API, and the database behind it, against a client that sends too much: by mistake, or as an attack. It is typically enforced at the deployment or infrastructure layer, e.g. the Kubernetes Gateway API, a load balancer, or the IAM (e.g. Keycloak) authorization server.

Three layers are identified, each with its own key, so each protects against something else:

| Layer | Limit                             | Protects against                 | Typical place       |
| ----- | --------------------------------- | -------------------------------- | ------------------- |
| 1     | Connections per client IP         | Connection floods                | Load balancer       |
| 2     | Requests per client IP **[1]**    | A flood on `/token`, floods      | Gateway             |
| 3     | Requests per client (`client_id`) | One platform that sends too much | Application **[2]** |

[1] Per IPv4 address, and per IPv6 `/64` network: a device changes its IPv6 address within its `/64`, so a key per IPv6 address is easy to get around.

[2] Per client identity, the `client_id` from the verified token, as best practice asks ("limit per client identity first"). Not per access token: a token lives only a few minutes, and a new token would start a new count. The application knows the `client_id` after the token check.

- Yet to be implemented: the SDEP application has no limit per client

Purpose per layer:

- **Layer 1** stops connection floods, before they reach the gateway
- **Layer 2** stops anonymous load and one source that floods the API, it is a ceiling, not a quota
  - It cannot protect the database against one platform: its limit must let several platforms behind one shared address through
- **Layer 3** stops one platform that sends too much, and so protects the database

**Token endpoint**

The token endpoint (`/token`) is the main security reason for layer 2:

- It is the only endpoint that does work for an anonymous client: each call costs a call to the authorization server, also with wrong credentials
- So a flood on `/token` is the cheapest way to load the API and its authorization server
- An authorization server may not lock out a machine client after failed logins (Keycloak counts only user accounts), a limit per client IP is then the only limit per source
- A request to `/token` has no bearer token, so only layers 1 and 2 can count it

Guessing is not feasible with a client-signed JWT: forging one needs the private key of the client, and a captured one cannot be replayed, it is valid once and only for a short time.

The application rejects a request without a bearer token with `401`, before its body is read, so an anonymous client cannot make SDEP parse a large body.

**Response above a limit**

A deployment that enforces layer 2 or 3 answers in the same way as SDEP does during an outage (`503`), so a client needs one rule for both:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 30
Content-Type: application/json

{"detail":[{"msg":"Too many requests, retry after 30 seconds","type":"too_many_requests"}]}
```

- `Retry-After`: the seconds to wait before a retry ([RFC 9110, section 10.2.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3))
- Body: the `ErrorResponse` of every other SDEP error, with type `too_many_requests`

**Client guidance**

- On `429` or `503`: wait the `Retry-After` seconds, then retry
- Without `Retry-After`: back off exponentially, with jitter, e.g. 1 second, then 2, then 4
- Reuse an access token until it expires: a token per request costs a call to the authorization server, and counts against the `/token` limit
- Send activities in bulk: one request of 1,000 activities instead of 1,000 requests

The limits themselves are deployment-specific, and outside the scope of this repository.

## Dependency version pinning

Dependencies are declared with flexible lower bounds (`>=`) in `pyproject.toml` and locked to exact versions in `uv.lock`.

**Why `>=` instead of `==` in `pyproject.toml`**

- `pyproject.toml` declares the minimum acceptable version of each dependency (the *intent*)
- `uv.lock` records the exact resolved version of every package, including transitive dependencies (the *pin*)
- The Dockerfile installs with `uv sync --frozen`, which enforces the lock file exactly - no version can drift at build time
- Using `==` in `pyproject.toml` would duplicate what the lock file already does, while making legitimate upgrades harder and not covering transitive dependencies
- Security remediations follow the same rule: the `>=` floor is raised to the version that fixes the CVE (for transitive packages via `[tool.uv]` `constraint-dependencies`), while `uv.lock` keeps pinning the exact shipped version

**Docker base images**

- The Python base image is pinned to a minor version (`python:3.14-slim`) via `ARG PYTHON_IMAGE`
- The `uv` installer is pinned to a specific release (`ghcr.io/astral-sh/uv:0.12.21`)
- PostgreSQL and Keycloak versions are externalized via environment variables in `docker-compose.yml`
- The ClamAV image is pinned to an exact version in `docker-compose.yml` (`clamav/clamav:1.5.5`)

**Keeping dependencies up to date**

- Running `uv lock --upgrade` regenerates the lock file with the latest compatible versions
- The lock file should be committed and reviewed as part of the normal change process

## Non-root

The backend container itself runs as a **non-root** user, following the principle of least privilege.

- This limits the impact of a container escape or an application compromise
- The container does not rely on the platform to enforce this (defense in depth)

Hence, the backend image (`backend/Dockerfile`):

- Runs as user `app`, with the numeric UID 10001, so a `runAsNonRoot` check can verify it
- Runs in group 0, so it also works with an arbitrary UID that a platform may assign
- Has no setuid/setgid binaries, so nothing in the container can raise its privileges

## Container image scans

To minimize exposure to Common Vulnerabilities and Exposures (CVEs), the reference implementation includes container image scanning as part of CI/CD:

- Continuously monitor and remediate Critical and High severity CVEs.
- Implement remediation according to a "comply (fix) or explain" policy.

The reference implementation provides two CVE checks:

- `make test-cve` builds the image, scans it with Trivy, and compares the findings with the CVE allowlist in `docs/CVE_EXPLAINS.md`. It fails when:
  - The scan reports a CVE the allowlist does not justify
  - The allowlist still lists a CVE the scan no longer reports
  - A listed package or severity differs from what the scan reports
  - The same CVE is listed twice
- `make test-cve-offline` scans nothing. It feeds prepared reports to the comparison script, to confirm it still catches each of those cases, and checks that the allowlist identifiers have a plausible year. It needs no image, so it is the fast check and runs in `make all`, while the image scan runs in `make ci-gate`.

The image scan reads a vulnerability database that upstream rebuilds every few hours.

- Trivy caches that database locally, and keeps it until its recorded next-update time (up to a day later)
- So a cached local scan and a fresh pipeline scan can report different CVEs and severities for the same image
- `make test-cve` therefore drops the cached database before every scan and downloads the current one, matching the pipeline
- Set `TRIVY_SKIP_DB_REFRESH=1` to reuse the cached database when working offline or iterating quickly - the result may then no longer match the pipeline

> **Note:** `docs/CVE_EXPLAINS.md` is intentionally not committed. Each EU member state implementing an SDEP is responsible for maintaining its own CVE allowlist and remediation process within its CI/CD pipeline.

Running the scanner and validating its report should be regarded as blocking CI/CD checks (`make ci-gate`).

---

**Each EU member state implementing an SDEP is responsible for monitoring and remediating CVEs within its own CI/CD.**

## Authentication and authorization (details)

SDEP interacts with IAM (e.g. Keycloak) in two distinct ways: **token issuance** (active HTTP call) and **token validation** (local signature verification using cached public keys).

---

**Token issuance (proxy to Keycloak)**

When an external client needs a JWT, it calls SDEP's `/api/auth/v1/token` endpoint.

SDEP acts as a proxy:

1. It takes either the client's `client_id` + `client_secret` (from HTTP Basic Auth or form body) or its `client_id` + `client_signed_jwt`
2. It maps it to Keycloak's OAuth `private_key_jwt` request fields
3. It forwards the token request to Keycloak's token endpoint at `/realms/sdep/protocol/openid-connect/token`
4. It returns the resulting JWT

This is a synchronous request-response - every token request hits Keycloak directly.

The call to Keycloak times out after 10 seconds (`httpx`), so an unresponsive Keycloak frees the API worker, instead of holding it indefinitely.

See [`auth.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/common/routers/auth.py).

---

**Token validation (client-signed JWT)**

On every subsequent API call, the client sends the JWT as a `Bearer` token. SDEP verifies the token signature locally - without calling Keycloak on every request - using the JSON Web Key Set (JWKS) protocol:

1. Keycloak signs JWTs with its private RSA key and publishes the corresponding public keys at the JWKS endpoint: `/realms/sdep/protocol/openid-connect/certs`
2. `PyJWKClient` fetches that key set and caches it in-memory
3. For each incoming request, `get_signing_key_from_jwt(token)` reads the JWT's `kid` (key ID) header, finds the matching public key from the cached set, and verifies the RS256 signature
4. The decoded payload is returned - no HTTP call to Keycloak needed

Library and limits:

- SDEP verifies tokens with `PyJWT` (`pyjwt[crypto]`), which provides `PyJWKClient` and `jwt.decode()`
- `PyJWT` replaced `python-jose`, which is unmaintained and has a known CVE that allows token forgery (CVE-2024-33663)
- Fetching the key set times out after 5 seconds (`JWKS_FETCH_TIMEOUT`, the `PyJWT` default is 30), so a slow Keycloak fails fast with `503`

See [`security.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/common/security.py).

---

**Token scopes**

Access follows the client's **roles**, not OAuth 2.0 **scopes**:

- A role is a permission that the administrator assigns to a client in Keycloak, e.g. `sdep_str`, `sdep_read`, `sdep_write`
- A scope is a permission that the client requests at token time; it can narrow a token below the client's roles, never widen it
- Every access token carries all roles of the client, and each router checks them
- The token endpoint accepts `scope` and ignores it: the request to Keycloak carries only the grant type and the client credentials, so a token with or without `scope` is identical
- The OpenAPI security scheme declares no scopes (`scopes={}`)

Design decision: no scopes. They add little in the client credentials flow:

- Scopes come from delegated flows, where a user consents to part of their rights. A machine client acts on its own behalf, so its roles already define its rights.
- A scope would let a client request a weaker token (e.g. read-only), but the same client credentials can always request a full token
- Required scopes would break every existing client

---

**Audience validation**

A JWT can contain an `aud` (audience) claim that says *which application* the token was issued for. When an application checks `aud`, it rejects tokens that were meant for a different service - even if the signature is valid. This prevents a token issued for Service A from being reused against Service B.

Two different JWTs occur in SDEP, and `aud` is treated differently in each. Which client authentication method was used does not change this: both client secret and client-signed JWT lead to the same kind of access token.

| JWT                                    | Sent to                        | `aud` checked | Checked by |
| :------------------------------------- | :----------------------------- | :------------ | :--------- |
| Client assertion (`client_signed_jwt`) | `/token`, to authenticate      | Yes           | Keycloak   |
| Access token (`Bearer`)                | The API, to authorize the call | No            | -          |

---

**Client assertion**

With client-signed JWT (`private_key_jwt`), the client signs a short-lived assertion whose `aud` is the authorization server's token endpoint. SDEP does not inspect that assertion: it forwards it to Keycloak as `client_assertion`, and Keycloak validates the signature against the registered public key **and** the `aud` against its own token endpoint. An assertion signed for a different token endpoint is rejected with HTTP 401.

This audience binding is required by RFC 7523 and is what stops an intercepted assertion from being replayed against another authorization server. It is also why each environment configures its own `CLIENT_SIGNED_JWT_AUDIENCE`, matching the public issuer URL of that environment's Keycloak.

---

**Access token**

The bearer token that SDEP itself verifies on each API call is **not** audience-checked. The reason is practical:

- Keycloak does not include an `aud` claim in the client credentials tokens it issues to SDEP clients by default
- If SDEP started requiring `aud`, every existing client would be rejected, until the Keycloak configuration is updated to include it

SDEP is the only application in the Keycloak realm, so the `aud` claim always originates from SDEP itself. Therefore this has no security impact.

The validation guarantees for the access token are therefore:

- RS256 signature verification using Keycloak JWKS (proves the token was issued by Keycloak and has not been tampered with)
- Expiry (`exp`) verification (rejects tokens that are no longer valid)
- No `aud` verification (a valid Keycloak token for another service in the same realm would be accepted)

---

**JWKS key rotation (5-minute TTL)**

`PyJWKClient` is configured with `cache_jwk_set=True` and `lifespan=300` (5 minutes). This ensures that when Keycloak rotates or revokes signing keys, SDEP picks up the changes within at most 5 minutes - without requiring a restart. The alternative (`@lru_cache`) would cache keys indefinitely, meaning rotated or revoked keys would never be refreshed until the process was restarted.

| Concern        | How it's addressed                                                                                                      |
| :------------- | :---------------------------------------------------------------------------------------------------------------------- |
| Performance    | 99.9% of requests use cached keys - no network call to Keycloak                                                         |
| Key rotation   | New keys are picked up within 5 minutes                                                                                 |
| Key revocation | Revoked keys stop being trusted within 5 minutes                                                                        |
| Thread safety  | `_get_jwks_client()` uses double-checked locking to ensure exactly one `PyJWKClient` instance is created across threads |

---

**Request authentication flow**

```
Client request with Bearer token
  → OAuth2ClientCredentials extracts the token from the Authorization header
    → verify_bearer_token() calls validate_jwt_token()
      → _get_jwks_client() returns the singleton PyJWKClient
        → client.get_signing_key_from_jwt(token) matches the JWT kid to a cached public key
          → jwt.decode() verifies signature + expiry using that key
            → get_parsed_token() extracts realm_access.roles, client_id, client_name
              → RequireRoles checks roles against endpoint requirements
                → Endpoint handler executes
```

See [`auth_dependencies.py`](https://github.com/SEMICeu/sdep/blob/main/backend/app/api/common/auth_dependencies.py).

## Audit log (details)

**Audit fields**

For each request that matters, capture:

| Field              | Source                      | Description                                                                                                            | Answers |
| :----------------- | :-------------------------- | :--------------------------------------------------------------------------------------------------------------------- | :------ |
| **timestamp**      | Server clock                | UTC, server default `now()`                                                                                            | When    |
| **requestId**      | Generated                   | UUID4 correlation ID, also returned to the client as `X-Request-ID` (SDEP generates it, a client value is never taken) | -       |
| **roles**          | JWT `realm_access.roles`    | Verified roles, or `null` when no token was authenticated (401, or unauthenticated endpoints)                          | Who     |
| **resourceType**   | Derived from path           | Entity type, e.g. `area`, `listing`, `activity`                                                                        | Where   |
| **action**         | Derived from method + path  | Semantic action verb, e.g. `create`                                                                                    | What    |
| **httpMethod**     | Request                     | HTTP method (`GET`, `POST`, `DELETE`)                                                                                  | What    |
| **path**           | Request                     | Request path, e.g. `/api/ca/v1/areas`                                                                                  | Where   |
| **httpStatusCode** | Response                    | HTTP status code                                                                                                       | Result  |
| **statusCode**     | Derived from httpStatusCode | `OK` if httpStatusCode < 400, else `NOK`                                                                               | Result  |
| **durationMs**     | Calculated                  | Request processing time in milliseconds                                                                                | -       |

---

**Role extraction - only from verified tokens**

The audit middleware reads `roles` from the JWT payload. The auth dependency (`verify_bearer_token`) stashes that payload on `request.state.jwt_payload`, after signature and expiry verification.

- Tokens that fail verification never reach `request.state`, so forged tokens cannot pollute the audit trail
- The middleware does not re-decode the token, avoiding a duplicate signature check per audited request
- The 401 vs 403 distinction is encoded in the `httpStatusCode` column
- The `roles` column carries the verified role set when one is available, and `null` otherwise
- Audience validation remains disabled, as described above: `aud` is not enforced until Keycloak token configuration supports it

| Scenario                               | What happens                                                                              | `roles` in audit log      |
| :------------------------------------- | :---------------------------------------------------------------------------------------- | :------------------------ |
| Valid JWT, authorized (2xx)            | Auth dependency verifies the token and stashes the payload on `request.state`             | Verified roles from token |
| Valid JWT, missing required role (403) | Token verified by `verify_bearer_token`; `RequireRoles` then rejects on insufficient role | Verified roles from token |
| Forged, tampered, or expired JWT (401) | Auth dependency rejected the token before the handler ran; no payload on `request.state`  | `null`                    |
| No JWT (e.g. `/token` endpoint)        | No bearer credentials presented                                                           | `null`                    |

---

**Action mapping**

The middleware derives a semantic action and resource type from the HTTP method and request path:

| Method | Path pattern                                  | Resource type | Action             |
| :----- | :-------------------------------------------- | :------------ | :----------------- |
| POST   | `/api/ca/v*/areas`                            | `area`        | `create`           |
| GET    | `/api/ca/v*/areas`                            | `area`        | `list`             |
| GET    | `/api/ca/v*/areas/count`                      | `area`        | `count`            |
| GET    | `/api/ca/v*/areas/{id}`                       | `area`        | `read`             |
| DELETE | `/api/ca/v*/areas/{id}`                       | `area`        | `delete`           |
| GET    | `/api/str/v*/areas`                           | `area`        | `list`             |
| GET    | `/api/str/v*/areas/count`                     | `area`        | `count`            |
| GET    | `/api/str/v*/areas/{id}`                      | `area`        | `read`             |
| POST   | `/api/str/v*/listings/bulk`                   | `listing`     | `create_bulk`      |
| POST   | `/api/lsa/v*/listing-screenings/bulk`         | `listing`     | `screen_bulk`      |
| POST   | `/api/str/v*/listing-acknowledgements/bulk`   | `listing`     | `acknowledge_bulk` |
| GET    | `/api/{str,lsa,ca,lma,sta}/v*/listings`       | `listing`     | `list`             |
| GET    | `/api/{str,lsa,ca,lma,sta}/v*/listings/count` | `listing`     | `count`            |
| POST   | `/api/str/v*/activities/bulk`                 | `activity`    | `create_bulk`      |
| GET    | `/api/ca/v*/activities`                       | `activity`    | `list`             |
| GET    | `/api/ca/v*/activities/count`                 | `activity`    | `count`            |
| GET    | `/api/sta/v*/activities`                      | `activity`    | `list`             |
| GET    | `/api/sta/v*/activities/count`                | `activity`    | `count`            |
| GET    | `/api/ama/v*/activities`                      | `activity`    | `list`             |
| GET    | `/api/ama/v*/activities/count`                | `activity`    | `count`            |
| POST   | `/api/auth/v*/token`                          | `auth`        | `token`            |
| GET    | `/api/ping`                                   | `system`      | `ping`             |

Unmatched paths fall back to action `unknown`.

---

**Example**

```
| id  | timestamp                     | request_id   | roles                        | resource_type | action | http_method | path             | http_status_code | status_code | duration_ms |
| --- | ----------------------------- | ------------ | ---------------------------- | ------------- | ------ | ----------- | ---------------- | ---------------- | ----------- | ----------- |
| 20  | 2026-03-23 15:03:38.519686+00 | a34e8a0e-... | sdep_write,sdep_ca,sdep_read | system        | ping   | GET         | /api/ping        | 200              | OK          | 1           |
| 21  | 2026-03-23 15:03:39.864974+00 | 7bccb30b-... | sdep_write,sdep_ca,sdep_read | area          | create | POST        | /api/ca/v1/areas | 201              | OK          | 33          |
| 22  | 2026-03-23 15:03:39.947615+00 | f357d78c-... | sdep_write,sdep_ca,sdep_read | area          | create | POST        | /api/ca/v1/areas | 201              | OK          | 27          |
| 23  | 2026-03-23 15:03:40.02963+00  | 02294cf4-... | sdep_write,sdep_ca,sdep_read | area          | create | POST        | /api/ca/v1/areas | 201              | OK          | 18          |
```

---

**Skip list**

The following paths are **not** audited (high-frequency, low-value):

- `/` (root)
- `/favicon.ico` (browsers request this automatically; the application does not serve a favicon)
- `/api/docs` (landing page)
- `/api/health`
- The `/openapi.json` and `/docs` path of every API version (`/api/auth/v1` and `v2`, `/api/ca/v1` and `v2`, `/api/str/v1` and `v2`, `/api/lsa/v2`, `/api/lma/v2`, `/api/ama/v1` and `v2`, `/api/sta/v1` and `v2`), plus `/api/openapi.json`, `/api/ping/openapi.json` and `/api/ping/docs`
- The list lives in `backend/app/security/audit.py` (`SKIP_PATHS`); the API version paths are derived from the domain registry (`API_DOMAINS`), so a new API version is skipped without an edit there

---

**Retention of the database**

**For the database table**, expired audit log rows are automatically deleted by a background task that runs every hour.

- The retention period is configurable via the `AUDITLOG_RETENTION` environment variable (default: **1 day**).
- Deletion is batched (1,000 rows per batch) to avoid long-running transactions.

The retention logic in `audit_retention.py` is split into two functions with distinct responsibilities:

- `delete_old_audit_logs` does the actual work.
- `audit_log_cleanup_loop` is the scheduler that ensures that work runs repeatedly for the lifetime of the application.

| Function                                                   | Responsibility                                                      | Invocation                                                                   |
| :--------------------------------------------------------- | :------------------------------------------------------------------ | :--------------------------------------------------------------------------- |
| `delete_old_audit_logs(retention_days)`                    | **One-shot deletion** of rows older than `retention_days` **[1]**   | Each cycle of `audit_log_cleanup_loop`; also standalone in scripts and tests |
| `audit_log_cleanup_loop(retention_days, interval_seconds)` | **Infinite scheduling loop** around `delete_old_audit_logs` **[2]** | An `asyncio.Task` in the FastAPI `lifespan` of `main.py` **[3]**             |

[1] Deletes in batches of 1,000 and returns the total number of deleted rows. A pure async function that runs to completion; it does not loop or sleep.

[2] Runs one deletion, sleeps `interval_seconds` (default 3,600 s = 1 hour), repeats until cancelled. Exceptions are caught and logged, so one failed cycle does not kill the loop.

[3] Started when the application boots, cancelled (`task.cancel()`) when it shuts down.

---

**Retention of stdout**

**For stdout**, retention is assumed to be part of the deployment environment (out of scope of this repo).
