<h1>Technical architecture</h1>

This document provides an overview of the SDEP (Single Digital Entry Point) technical architecture.

<h2>Table of contents</h2>

- [Overview](#overview)
- [Technology stack](#technology-stack)
  - [Backend](#backend)
  - [Infrastructure](#infrastructure)
  - [Development tools](#development-tools)
- [Repository and directory structure](#repository-and-directory-structure)
- [API (versioning)](#api-versioning)
- [Application (versioning)](#application-versioning)
- [Backend](#backend-1)
  - [API layer (`app/api/`)](#api-layer-appapi)
  - [Schemas layer (`app/schemas/`)](#schemas-layer-appschemas)
  - [Service layer (`app/services/`)](#service-layer-appservices)
  - [CRUD layer (`app/crud/`)](#crud-layer-appcrud)
  - [Models layer (`app/models/`)](#models-layer-appmodels)
  - [Request flow](#request-flow)
- [Data](#data)
  - [ID management](#id-management)
  - [Idempotency](#idempotency)
  - [Versioning](#versioning)
  - [Deleting](#deleting)
  - [Locking](#locking)
  - [NULL-values](#null-values)
  - [Tenant isolation](#tenant-isolation)
  - [Lazy loading](#lazy-loading)
  - [Data flow](#data-flow)
- [Transactions](#transactions)
- [Validations](#validations)
  - [Layers](#layers)
  - [Functional IDs (general)](#functional-ids-general)
  - [Functional IDs (user-supplied)](#functional-ids-user-supplied)
  - [Owner IDs and JWT client IDs](#owner-ids-and-jwt-client-ids)
- [Exceptions](#exceptions)
- [Bulk](#bulk)
  - [Approach](#approach)
  - [Validation flow](#validation-flow)
  - [Status codes](#status-codes)
  - [Design decisions](#design-decisions)

## Overview

SDEP is a FastAPI-based REST API that enables:

- Competent Authorities (CA) to register regulated areas with geospatial data
- Short-Term Rental platforms (STR) to query regulated areas, submit listings (random checks) and submit rental activities
- The listing screening authority (LSA) to retrieve submitted listings and return screening results (flags)
- Short-Term Rental platforms (STR) to retrieve their flagged listings and acknowledge them
- Competent Authorities (CA) to query acknowledged listings in their own areas, and rental activities
- The monitoring authorities (LMA, AMA) to query all listings and all activities
- The statistics authority (STA) to query all registered listings and rental activities for statistical analysis
- Compliance with EU Regulation 2024/1028

SDEP-NL production is the reference implementation for this repo:

https://sdep.gov.nl/api/docs.

## Technology stack

### Backend

- **Python:** 3.14+
- **Framework:** FastAPI 0.115+
- **ORM:** SQLAlchemy 2.0+ (async)
- **Migrations:** Alembic
- **Validation:** Pydantic 2.10+
- **Authentication:** OAuth 2.0 Client Credentials via authorization server (e.g. Keycloak)
- **Server:** Uvicorn

---

### Infrastructure

- **Container Platform:** Docker + Docker Compose
- **Identity Provider:** e.g. Keycloak (OAuth 2.0)
- **Database:** PostgreSQL 15+
- **Package Manager:** uv (Python)

---

### Development tools

- **Linting:** Ruff
- **Type Checking:** Pyright
- **Testing:** pytest (with pytest-asyncio, pytest-xdist for parallel execution)
- **Pre-commit:** Hooks for code quality
- **CI/CD:** Pipeline platform of choice (out of scope for this project)

## Repository and directory structure

```
sdep-app/
├── backend/                                                     # Python FastAPI application
│   ├── app/                                                     # Application code
│   │   ├── api/                                                 # API layer (routers, endpoints)
│   │   │   ├── app_factory.py                                   # Domain sub-app factory (shared setup for all domains)
│   │   │   ├── common/                                          # Shared API components (routers, openapi, security)
│   │   │   │   ├── routers/                                     # API routers
│   │   │   │   │   ├── auth.py                                  # Authentication router
│   │   │   │   │   ├── health.py                                # Health check router
│   │   │   │   │   └── ping.py                                  # Ping endpoint
│   │   │   │   ├── activity_examples.py                         # Shared OpenAPI activity response examples
│   │   │   │   ├── activity_handlers.py                         # Shared activity logic (CA v1/v2, STA and AMA)
│   │   │   │   ├── area_download.py                             # Shared area shapefile download response
│   │   │   │   ├── area_examples.py                             # Shared OpenAPI text and examples for the all-areas list
│   │   │   │   ├── auth_dependencies.py                         # Shared auth/role dependencies
│   │   │   │   ├── bulk_json.py                                 # HTTP status mapping of every bulk result
│   │   │   │   ├── docs_pages.py                                # Swagger UI pages and static files
│   │   │   │   ├── exception_handlers.py
│   │   │   │   ├── filename.py                                  # Download filename sanitization
│   │   │   │   ├── listing_examples.py                          # Shared OpenAPI listing examples and field text
│   │   │   │   ├── listing_filters.py                           # Shared listing query-parameter types
│   │   │   │   ├── listing_handlers.py                          # Shared listing logic (one read, fixed scope per audience)
│   │   │   │   ├── openapi.py
│   │   │   │   ├── pagination.py                                # Shared pagination helpers
│   │   │   │   ├── reference_examples.py                        # Shared OpenAPI text for platforms and competent authorities
│   │   │   │   ├── reference_routers.py                         # Read-only platforms, competent authorities and areas routers
│   │   │   │   └── security.py
│   │   │   ├── common_app.py                                    # Version-independent sub-app (health, ping)
│   │   │   ├── domain_registry.py                               # Centralized API domain metadata (label, paths, status)
│   │   │   └── domains/                                         # Per-domain versioned sub-apps
│   │   │       ├── ama/
│   │   │       │   ├── v1.py                                    # AMA domain sub-app
│   │   │       │   ├── v2.py                                    # AMA domain sub-app v2 (v1 routers, v2 error and role rules)
│   │   │       │   └── routers/
│   │   │       │       └── activities_v1.py                     # AMA activity endpoints (read-only, as STA)
│   │   │       ├── auth/
│   │   │       │   ├── v1.py                                    # Auth domain sub-app v1
│   │   │       │   └── v2.py                                    # Auth domain sub-app v2 (kid required)
│   │   │       ├── ca/
│   │   │       │   ├── v1.py                                    # CA domain sub-app v1
│   │   │       │   ├── v2.py                                    # CA domain sub-app v2 (with listings)
│   │   │       │   └── routers/
│   │   │       │       ├── activities_filters.py                # Shared query filters for the CA activity list and count (v1, v2)
│   │   │       │       ├── activities_v1.py                     # CA activity endpoints v1 (limit default 1000)
│   │   │       │       ├── activities_v2.py                     # CA activity endpoints v2 (limit default 1000)
│   │   │       │       ├── areas.py                             # CA area endpoints shared by every version (post, count, get, delete)
│   │   │       │       ├── areas_docs.py                        # Shared OpenAPI text and examples for the areas list
│   │   │       │       ├── areas_list_v1.py                     # CA areas list v1 (limit default 1000)
│   │   │       │       ├── areas_list_v2.py                     # CA areas list v2 (limit default 1000)
│   │   │       │       └── listings_v2.py                       # CA listing endpoints v2 (acknowledged, own areas)
│   │   │       ├── lma/
│   │   │       │   ├── v2.py                                    # LMA domain sub-app
│   │   │       │   └── routers/
│   │   │       │       └── listings_v2.py                       # LMA listing endpoints (read-only, every status)
│   │   │       ├── lsa/
│   │   │       │   ├── v2.py                                    # LSA domain sub-app
│   │   │       │   └── routers/
│   │   │       │       ├── listing_screenings_bulk_v2.py        # LSA bulk screening results endpoint
│   │   │       │       ├── listings_docs.py                     # OpenAPI text and examples for the LSA endpoints
│   │   │       │       └── listings_v2.py                       # LSA listing endpoints (pending)
│   │   │       ├── sta/
│   │   │       │   ├── v1.py                                    # STA domain sub-app v1 (activities)
│   │   │       │   ├── v2.py                                    # STA domain sub-app v2 (activities, listings)
│   │   │       │   └── routers/
│   │   │       │       ├── activities_v1.py                     # STA activity endpoints (read-only, v1 and v2)
│   │   │       │       └── listings_v2.py                       # STA listing endpoints (read-only, every status)
│   │   │       └── str/
│   │   │           ├── v1.py                                    # STR domain sub-app v1
│   │   │           ├── v2.py                                    # STR domain sub-app v2 (with listings)
│   │   │           └── routers/
│   │   │               ├── activities_bulk_docs.py              # Shared OpenAPI text and examples for the bulk endpoint
│   │   │               ├── activities_bulk_v1.py                # STR bulk activity endpoint v1
│   │   │               ├── activities_bulk_v2.py                # STR bulk activity endpoint v2 (same rules as v1)
│   │   │               ├── areas.py                             # STR area endpoints shared by every version (count, get)
│   │   │               ├── areas_list_v1.py                     # STR areas list v1 (limit default 1000)
│   │   │               ├── areas_list_v2.py                     # STR areas list v2 (limit default 1000)
│   │   │               ├── listing_acknowledgements_bulk_v2.py  # STR bulk listing acknowledgements endpoint v2
│   │   │               ├── listings_bulk_v2.py                  # STR bulk listings endpoint v2 (random checks)
│   │   │               ├── listings_docs.py                     # OpenAPI text and examples for the STR listing endpoints
│   │   │               └── listings_v2.py                       # STR listing endpoints v2 (own flagged listings)
│   │   ├── crud/                                                # Database operations (CRUD)
│   │   │   ├── activity.py
│   │   │   ├── area.py
│   │   │   ├── competent_authority.py
│   │   │   ├── identity.py                                      # Claim functional ids, read their owners
│   │   │   ├── listing.py
│   │   │   └── platform.py
│   │   ├── db/                                                  # Database configuration
│   │   │   └── config.py                                        # Database session management
│   │   ├── exceptions/                                          # Custom exceptions
│   │   │   ├── auth.py                                          # Authentication exceptions
│   │   │   ├── base.py                                          # Base exception classes
│   │   │   ├── business.py                                      # Business logic exceptions
│   │   │   ├── handlers.py                                      # Exception handlers
│   │   │   ├── infrastructure.py                                # Infrastructure exceptions (DB, auth server)
│   │   │   ├── rendering.py                                     # Error body (ErrorResponse), Retry-After on 503
│   │   │   └── validation.py                                    # Validation exceptions
│   │   ├── models/                                              # SQLAlchemy ORM models
│   │   │   ├── activity.py
│   │   │   ├── address.py
│   │   │   ├── area.py
│   │   │   ├── audit_log.py                                     # Audit log record
│   │   │   ├── competent_authority.py
│   │   │   ├── identity.py                                      # Identity tables: one owner per functional id
│   │   │   ├── listing.py
│   │   │   ├── platform.py
│   │   │   ├── temporal.py
│   │   │   └── types.py                                         # Dialect-aware TypeDecorators (e.g. StringArray)
│   │   ├── schemas/                                             # Pydantic schemas (request/response)
│   │   │   ├── activity.py
│   │   │   ├── activity_bulk.py
│   │   │   ├── address.py
│   │   │   ├── area.py
│   │   │   ├── auth.py
│   │   │   ├── common.py                                        # Shared types: FunctionalId, UtcDateTime, validate_client_id()
│   │   │   ├── competent_authority.py
│   │   │   ├── error.py
│   │   │   ├── health.py
│   │   │   ├── listing.py
│   │   │   ├── listing_bulk.py
│   │   │   ├── platform.py
│   │   │   └── temporal.py
│   │   ├── security/                                            # Security utilities
│   │   │   ├── audit.py                                         # Audit logging middleware
│   │   │   ├── audit_retention.py                               # Background audit log cleanup
│   │   │   ├── bearer_required.py                               # Bearer header check, before the body is read
│   │   │   ├── headers.py                                       # Security headers
│   │   │   ├── malware_scan.py                                  # ClamAV malware scanning
│   │   │   ├── upload_size.py                                   # Upload size limit, before the body is parsed
│   │   │   └── zip_check.py                                     # Refuses a zip that ClamAV cannot check completely
│   │   ├── services/                                            # Business logic layer
│   │   │   ├── activity.py
│   │   │   ├── activity_bulk.py
│   │   │   ├── area.py
│   │   │   ├── competent_authority.py                           # Competent authority reads
│   │   │   ├── functional_id.py                                 # Generated functional IDs (deterministic UUIDv8)
│   │   │   ├── listing.py
│   │   │   ├── listing_acknowledgement_bulk.py
│   │   │   ├── listing_bulk.py
│   │   │   ├── listing_bulk_common.py                           # Shared steps of the three listing bulk services
│   │   │   ├── listing_screening_bulk.py
│   │   │   └── platform.py                                      # Platform resolution for STR writes, platform reads
│   │   ├── static/                                              # Swagger UI files and style sheets, served by SDEP itself
│   │   ├── config.py                                            # Application configuration
│   │   ├── enums.py                                             # Shared enumerations (Regulation, ListingStatus, ListingFlag, ActivityStatus)
│   │   └── main.py                                              # Application entry point
│   ├── alembic/                                                 # Database migrations
│   │   ├── env.py                                               # Alembic environment config
│   │   ├── script.py.mako                                       # Template for new migration scripts
│   │   └── versions/                                            # Migration scripts
│   │       ├── 001_initial.py                                   # Initial migration
│   │       └── *.py                                             # Additional migrations on top
│   ├── scripts/                                                 # Backend helper scripts
│   │   ├── check_db_matches_models.py                           # CHECK constraints and partial indexes match the models (make test-migrations)
│   │   └── wait_for_postgres.py                                 # Block until the database accepts connections
│   ├── tests/                                                   # Unit tests (mirrors app/ structure)
│   │   ├── api/                                                 # API layer tests
│   │   ├── crud/                                                # CRUD layer tests
│   │   ├── fixtures/                                            # Test fixtures and factories
│   │   ├── security/                                            # Security tests
│   │   ├── services/                                            # Service layer tests
│   │   ├── conftest.py                                          # pytest configuration
│   │   ├── test_app_misc.py                                     # Root app, lifespan and landing page
│   │   ├── test_bulk_item_error_loc.py                          # Every bulk item error names its field (loc)
│   │   ├── test_exception_handlers.py                           # Exception handler mapping
│   │   ├── test_error_types.py                                  # Every error type in the code is listed in Error.Detail
│   │   ├── test_failure_message_summary.py                      # Terminal failure summary hook
│   │   ├── test_filename.py                                     # Download filename sanitization
│   │   ├── test_low_level_helpers.py                            # Small helpers across layers
│   │   ├── test_models_and_schemas.py                           # Model constraints and schema serializers
│   │   └── test_openapi_and_security_utils.py                   # OpenAPI post-processing and security utilities
│   ├── alembic.ini                                              # Alembic configuration
│   ├── Dockerfile                                               # Backend container image
│   ├── Makefile                                                 # Backend-specific make targets
│   ├── pyproject.toml                                           # Python project configuration (uv)
│   └── uv.lock                                                  # Locked dependencies
│
├── tests/                                                       # Integration tests + performance tests
│   ├── lib/                                                     # Test library utilities
│   │   └── create_fixture_areas.py                              # Area fixture creation
│   ├── malware/                                                 # Malware scanning tests
│   │   └── test_malware_scan.py                                 # ClamAV malware scan test
│   ├── performance/                                             # Performance tests (Locust)
│   │   └── locustfile.py                                        # Bulk activity load test
│   ├── suites.txt                                               # Integration test runs per suite, client, API version and environment
│   ├── test_auth_client_bootstrap.py                            # Bearer token acquisition utility (client secret)
│   ├── test_auth_client_jwt.py                                  # Test client-signed JWT (private_key_jwt) + roles
│   ├── test_auth_client_secret.py                               # Test client-secret authentication
│   ├── test_auth_headers.py                                     # Security headers compliance
│   ├── test_auth_unauthorized.py                                # Test unauthorized access rejection
│   ├── test_ama_activities.py                                   # Test AMA activity endpoints
│   ├── test_ca_activities.py                                    # Test CA activity endpoints
│   ├── test_ca_listings.py                                      # Test CA listing endpoints
│   ├── test_ca_areas.py                                         # Test CA area submission
│   ├── test_client_id_regex.py                                  # Test client ID regex validation
│   ├── test_cve_ids.py                                          # Guard against corrupted (year-rewritten) CVE ids
│   ├── test_health_ping.py                                      # Health check tests
│   ├── test_malware_upload.py                                   # Test the malware scan through an area upload
│   ├── test_postgres_check_constraints.py                       # Test database check constraints
│   ├── test_reference_data.py                                   # Test platforms, competent authorities and areas reads
│   ├── test_lma_listings.py                                     # Test LMA listing endpoints
│   ├── test_lsa_listings.py                                     # Test LSA endpoints and the listing lifecycle
│   ├── test_sta_activities.py                                   # Test STA activity endpoints
│   ├── test_sta_listings.py                                     # Test STA listing endpoints
│   ├── test_smoketest.py                                        # Smoke test audit-excluded endpoints
│   ├── test_str_activities.py                                   # Test STR activity submission (bulk endpoint)
│   ├── test_str_listings.py                                     # Test STR listing endpoints
│   ├── test_str_areas.py                                        # Test STR area query endpoints
│   ├── test_suites.py                                           # Check that tests/suites.txt lists every test (make test-suites)
│   ├── test_tenant_isolation.py                                 # Test isolation between two CAs and two platforms
│   └── test_trivy_allowlist.py                                  # Test CVE allowlist policy validation
│
├── keycloak/                                                    # Keycloak config
│   ├── Dockerfile                                               # Optimized image (build-time options baked in)
│   ├── add-realm-admin.sh                                       # Create realm admin user
│   ├── add-realm-machine-clients.sh                             # Configure OAuth 2.0 machine clients
│   ├── add-realm-roles.sh                                       # Configure roles
│   ├── add-realm.sh                                             # Initialize realm
│   ├── get-client-secret.sh                                     # Retrieve client secret
│   ├── machine-clients.yaml                                     # Machine client definitions (CA, STR, STA, LSA, LMA, AMA)
│   ├── realm.yaml                                               # Realm configuration
│   ├── roles.yaml                                               # Role definitions
│   └── wait.sh                                                  # Wait for Keycloak startup
│
├── postgres/                                                    # PostgreSQL initialization
│   ├── clean-app.sql                                            # Database cleanup
│   ├── clean-testrun.sql                                        # Test run cleanup
│   ├── count-app.sql                                            # Row count queries
│   ├── delete-activities.sql                                    # Delete the activities of a platform (make postgres-activities-delete)
│   ├── diff-activity.sql                                        # Differences between the versions of an activity (make postgres-activities-diff)
│   ├── init-keycloak.sql                                        # Keycloak database setup
│   └── init-app.sql                                             # SDEP database setup
│
├── test-data/                                                   # Test data for integration tests
│   ├── shapefiles/                                              # Shapefile test data (zipped)
│   ├── 01-competent-authority.sql                               # Competent authority fixtures
│   ├── 02-area-generated.sql                                    # Generated area data
│   └── postgres-prep-area-sql.sh                                # Area data generator script
│
├── docs/                                                        # Documentation
│   ├── ACTIVITY_FUNC.md                                         # Activity functional design
│   ├── ACTIVITY_TECH.md                                         # Activity technical design
│   ├── API_TECH.md                                              # API technical design
│   ├── API_DIFF_TECH.md                                         # Generated diff between consecutive API versions
│   ├── ARCHITECTURE_FUNC.md                                     # Functional architecture
│   ├── ARCHITECTURE_TECH.md                                     # Architecture overview (this file)
│   ├── AREA_FUNC.md                                             # Area functional design
│   ├── AREA_TECH.md                                             # Area technical design
│   ├── DATABASE_DIALECTS.md                                     # SQLite/PostgreSQL compatibility
│   ├── DATAMODEL_TECH.md                                        # Internal data model technical design
│   ├── DEFINITIONS.md                                           # Informal definitions of SDEP concepts
│   ├── DEVELOPMENT.md                                           # Workflow, testing, configuration
│   ├── GET_STARTED_CLIENT_ID_SECRET.md                          # Getting started with client ID & secret (client_secret_post)
│   ├── GET_STARTED_CLIENT_SIGNED_JWT.md                         # Getting started with client-signed JWT (private_key_jwt)
│   ├── GET_STARTED_PRD.md                                       # Getting started with the production (PRD) environment
│   ├── GET_STARTED_PRE.md                                       # Getting started with the pre-production (PRE) environment
│   ├── HOST_FUNC.md                                             # Host role (out of scope for SDEP)
│   ├── HOST_TECH.md                                             # Host technical design (not applicable, out of scope)
│   ├── INTEGRATION_TESTS.md                                     # Integration test documentation
│   ├── LISTING_FUNC.md                                          # Listing functional design
│   ├── LISTING_TECH.md                                          # Listing technical design
│   ├── MIGRATION_ADDRESS_INSPIRE.md                             # Address field migration guide (INSPIRE/STR-AP)
│   ├── PERFORMANCE_TESTS.md                                     # Performance test documentation
│   ├── SECURITY.md                                              # Security documentation
│   ├── STR Regulation QA rev.pdf                                # Q&A on STR Regulation random checks (Article 7)
│   ├── WOW.md                                                   # Ways of working
│   ├── sdep_openapi_auth_v1.pdf                                 # OpenAPI auth v1 PDF export
│   ├── sdep_openapi_ca_v1.pdf                                   # OpenAPI CA v1 PDF export
│   ├── sdep_openapi_str_v1.pdf                                  # OpenAPI STR v1 PDF export
│   ├── diagrams/                                                # Architecture diagrams
│   │   └── ARCHITECTURE_FUNC.png
│   └── markdown-tooling/                                        # Markdown format/lint tooling (see `make md-format`, `make md-lint`)
│       ├── markdownlint-rules/                                  # Custom markdownlint rules
│       └── mdformat/                                            # mdformat plugin enforcing the project style rules
│
├── scripts/                                                     # Utility scripts
│   ├── api-versions.sh                                          # Print the API versions of a test (tests/suites.txt)
│   ├── authenticate.py                                          # Client-signed JWT, bearer and ping, step by step (make client-signed-jwt, bearer, ping)
│   ├── check_architecture_tree.py                               # Check this directory tree against the filesystem (make dod)
│   ├── check_changelog.sh                                       # Changelog currency against the git log (make dod)
│   ├── check_cve_allowlist.py                                   # Reconcile Trivy report vs CVE_EXPLAINS.md (own allowlist, not published)
│   ├── check_dead_links.py                                      # Check Markdown links and anchors (make dod)
│   ├── check_docs_consistency.py                                # Routes, columns, roles, domain names and test scripts against the docs (make dod)
│   ├── check_forbidden_references.sh                            # Public-tree gate: no private paths, deployment repo or issue numbers named (make dod, mirror sync)
│   ├── confirm.sh                                               # Show the context and ask to proceed, before a destructive target
│   ├── create-client-signed-jwt.py                              # Create a client-signed JWT assertion (portable, standalone)
│   ├── generate-eicar-zip.sh                                    # Generate EICAR test archive (malware scan test)
│   ├── generate-keycloak-machine-clients.py                     # Generate client-signed JWT test clients (CA, STR, STA, LSA, LMA, AMA)
│   ├── public_files.sh                                          # List the public files (git-known minus export-ignore), used by the gates and Markdown targets
│   ├── run-dod.sh                                               # Definition of Done runner (make dod)
│   ├── run-suite.sh                                             # Run one suite of tests/suites.txt locally (make test-<suite>)
│   ├── run-tests.sh                                             # Integration test runner
│   ├── run-tests-perf.sh                                        # Performance test runner (Locust)
│   ├── run-trivy-scan.sh                                        # Run Trivy and emit the JSON report (scan only)
│   ├── show-keycloak-client-jwks.py                             # Show a client's public key (JWKS) stored in Keycloak
│   ├── suites.sh                                                # Print the test runs of one environment (tests/suites.txt)
│   └── validate-client-key-pair.py                              # Verify a private key matches the configured public key
│
├── .codespellrc                                                 # Spell check config: typos and Oxford spelling (see `make spell-check`)
├── .env                                                         # Environment variables
├── .env.extra.example                                           # Template for `.env.extra`, the optional local override file
├── .gitignore                                                   # Git ignore rules
├── CHANGELOG.md                                                 # Changelog
├── docker-compose.yml                                           # Multi-container orchestration (local, with hot reload)
├── LICENSE.md                                                   # EUPL License
├── Makefile                                                     # Root-level make targets
└── README.md                                                    # Quick start guide
```

## API (versioning)

See separate [API design document](API_TECH.md).

## Application (versioning)

Backward compatibility:

- Clients that are built against an older contract, continue to work against a newer release of the same API version
- This is the primary design goal: existing integrations must not break on a same-version update

Forward compatibility:

- An older server gracefully handling newer client payloads (e.g. by ignoring unknown fields)
- Is a best-effort courtesy, not a guarantee across API versions

The deployed application (serving the contract) follows [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`):

- **MAJOR** - incompatible changes (e.g. architectural overhaul, removed internal behaviour)
- **MINOR** - backward-compatible new functionality
- **PATCH** - backward-compatible bug fixes

The application version is **independent** of the API version.

An application major bump does not necessarily coincide with an API version bump, and vice versa.

Internal refactors, dependency upgrades, or infrastructure changes may warrant a new application MAJOR while the API contract stays on v1.

## Backend

The backend follows a **layered architecture** pattern:

---

### API layer (`app/api/`)

- HTTP request/response handling
- Route definitions and parameter validation
- Authentication/authorization enforcement
- Transaction boundary via `get_async_db` dependency (auto-commit on success, rollback on exception)

---

### Schemas layer (`app/schemas/`)

- Pydantic models for request/response validation
- Data serialization/deserialization
- camelCase aliases for JSON API (e.g. `activityId`, `areaId`, `postCode`)
- Validation (Layer 1: type/format validation)

---

### Service layer (`app/services/`)

- Business logic implementation
- Validation (Layer 2: business rules, e.g. area exists, platform lookup/creation)
- Raises `ApplicationValidationError` for domain-level errors (e.g. area not found)
- Does not commit or roll back transactions directly (delegated to API layer)

---

### CRUD layer (`app/crud/`)

- Database operations (Create, Read, Update, Delete)
- Data access abstraction
- SQLAlchemy query construction
- Uses flush (not commit) - defers transaction control to upper layers

---

### Models layer (`app/models/`)

- SQLAlchemy ORM models
- Database table definitions
- Relationships and constraints
- Includes `audit_log.py` for audit trail

For key patterns, see also [Internal data model](./DATAMODEL_TECH.md), [Security](./SECURITY.md), and [API](./API_TECH.md).

---

### Request flow

```
POST /api/str/v1/activities/bulk (JSON body with activities array)
  │
  ├── API Layer (str/routers/activities_bulk_v1.py, v2: activities_bulk_v2.py)
  │   ├── verify_bearer_token() → auth checks (roles, claims)
  │   ├── ActivityBulkRequest (Pydantic) → validates wrapper (min 1, max 1000)
  │   └── get_async_db → auto-commit/rollback transaction
  │
  ├── Service Layer (activity_bulk.py) - Application-First Validation
  │   ├── Step 1: Per-item Pydantic validation via TypeAdapter
  │   ├── Platform resolution (once per batch, version on name change only)
  │   ├── Intra-batch dedup (last-wins)
  │   ├── Step 2: RI check → single SELECT for area IDs → Python dict
  │   │     └── Area must be regulated for activities, else NOK (regulation_error)
  │   ├── Activity versioning → batch UPDATE (mark-as-ended)
  │   ├── Step 3: Bulk INSERT (single multi-row INSERT)
  │   └── Step 4: Build per-item OK/NOK feedback
  │
  ├── CRUD Layer (activity.py, area.py)
  │   └── flush (not commit)
  │
  └── Response: 201 (all OK) / 200 (partial) / 422 (all NOK)
       + ActivityBulkResponse (camelCase JSON)

POST /api/ca/v1/areas (multipart/form-data: file + optional areaId, areaName)
  │
  ├── API Layer (areas.py)
  │   ├── verify_bearer_token() → auth checks (roles, claims)
  │   ├── File validation (max 1 MiB)
  │   ├── areaId/areaName validation (pattern, length)
  │   └── get_async_db → auto-commit/rollback transaction
  │
  ├── Service Layer (area.py)
  │   ├── create_area(session, area_id, area_name, filename, filedata, ca_id, ca_name)
  │   ├── Lookup/create competent authority from JWT claims
  │   └── Create area via CRUD
  │
  ├── CRUD Layer (area.py)
  │   └── flush (not commit)
  │
  └── Response: 201 + AreaResponse (camelCase JSON)

GET /api/ca/v2/activities (bearer token, optional filter query params)
  │
  ├── API Layer (activities_v2.py)
  │   ├── verify_bearer_token() → auth checks (roles, claims)
  │   ├── activity_filters() → parse createdAtFrom/To, platformId, areaId
  │   │     └── invalid functional ID format → 400
  │   └── get_async_db_read_only → read-only session
  │
  ├── Handler (activity_handlers.py)
  │   └── list_activities(client, session, offset, limit, filters)
  │
  ├── Service Layer (activity.py)
  │   └── relay filters to CRUD
  │
  ├── CRUD Layer (activity.py)
  │   └── apply WHERE clauses for each provided filter (AND semantics)
  │
  └── Response: 200 + ActivityListResponse (camelCase JSON)
```

The listing endpoints follow both flows unchanged: the three bulk writes take the first
shape, the five audience reads the second. What differs per listing endpoint is in
[Listing (technical)](./LISTING_TECH.md#code-structure).

## Data

### ID management

**Technical IDs**

- Represent technical keys, on the **"inside"** (under the hood), never exposed in the API
- Primary key of a version row: one per version, whereas a functional id repeats per version
- Foreign key to one exact version: e.g. an activity keeps the area version that was current when it was submitted (see [Versioning](#versioning) below)
- Second sort key: rows of one bulk write share the same `createdAt`, so `ORDER BY created_at, id` sorts them by `id` as well
  - Without `id`, rows with the same `createdAt` have no fixed order: the database may return them in another order on every request
- An integer, so smaller and faster in indexes and joins than a functional id (up to 64 characters)

**Functional IDs**

- Represent business identifiers, on the **"outside"**
- Are always returned/made visible after a POST
- Can be resubmitted, to update or correct (see [Versioning](#versioning) below)
- Are unique and belong to one owner
  - For example: when a platform gets a shapefile by `areaId`, this unambiguously belongs to exactly one CA
- Can be created by the client (recommended, as UUID)
- Can be created by SDEP, when the client leaves the ID initially empty (alternative, deprecated)

**Functional IDs created by the client** (recommended)

A CA or platform (STR) can submit their own ids (`areaId`, `listingId`, `activityId`).

Motivation:

- Less error-prone (more awareness because you already created the ID yourself)
  - Avoiding: "I submit a new version of a record, but forgot to include the ID" > duplicate record
- You know the ID before you send
  - When the response gets lost, you can still resend, correct or cancel the record without waiting for SDEP's answer
- Two different records with exactly the same data can stay separate when required
  - Without an ID, SDEP gives them one generated ID, so they become one record
- A new random check of the same listing only needs a new (your) ID
  - Without an ID, an identical listing returns the stored one, and no new check starts

Recommended format: a lowercase UUID following [RFC 9562](https://www.rfc-editor.org/rfc/rfc9562) (in the future mandatory)

- Motivation: UUIDs are regarded as practically unique. They avoid unexpected rejections due to IDs that are taken by other clients.
  - An ID belongs to one owner (first come, first served), so a simple ID such as `area-1` may be taken already (`duplicate_error`)
- Option: **random UUIDs**
  - **UUIDv4** (section 5.4)
- Option: **deterministic UUIDs**
  - **General rule:** derive UUIDs from a stable key, not from content that may change over time
  - **UUIDv5** (section 5.5): use a private namespace, to make recomputation by others more difficult
  - **UUIDv8 with SHA-256** (section 5.8): use HMAC-SHA-256 with a secret key instead of plain SHA-256, for stronger protection against recomputation by others

UUIDs are regarded as "collision-resistant" rather than 100% guaranteed unique

- However the probability of a duplicate is so infinite small that it is treated as [zero](https://en.wikipedia.org/wiki/Universally_unique_identifier)

Choice between random or deterministic UUIDs:

- A random UUID must be stored with the record (or in a mapping table)
  - Advantage: the structure or values of any field may change later
- A deterministic UUID is derived from (a selection of) the record's own data
  - Advantage: no need to store the mapping
  - Disadvantage: the structure or values of the fields that the UUID is derived from may never change afterwards (a change gives another UUID)

UUID format check in SDEP-NL:

- Anticipating on the mandatory UUID, SDEP-NL already validates the format of a supplied functional ID
- A new ID must be a lowercase UUID: `8-4-4-4-12` hexadecimal characters, e.g. `3f2a1b4c-5d6e-4f70-8a9b-0c1d2e3f4a5b`
  - The version is free (v4, v5, v8)
  - Uppercase is refused: IDs are case-sensitive, so each UUID has one spelling
- Any other new ID is refused: `422` (`business_logic_error`) on `POST /areas`, or item NOK (`business_logic_error`) on bulk writes
- An existing ID of the same owner stays accepted, also when it is not a UUID, so its record can still be updated or corrected
- An ID that refers to another record (e.g. the `areaId` of a listing or activity), a path parameter and a filter keep the general pattern, see [Functional IDs (general)](#functional-ids-general)
- Setting: `FUNCTIONAL_ID_UUID_REQUIRED` (default `true`), another Member State can set it to `false`
- Implementation: `refused_ids` in `app/services/functional_id.py`

Functional IDs are case-sensitive:

- SDEP preserves and returns IDs exactly as submitted.
- Existing non-UUID identifiers that differ only in capitalization are treated as distinct IDs (e.g. `Amsterdam-Centrum` and `amsterdam-centrum`).

**Functional IDs created by SDEP** (alternative, deprecated)

> **Deprecated:** functional ID generation by SDEP (a functional ID left empty) is deprecated, in favour of a client-supplied lowercase UUID. It stays supported until that UUID becomes mandatory.

When the functional ID is left empty, SDEP creates one and returns it:

- HMAC-SHA-256 ([RFC 2104](https://www.rfc-editor.org/rfc/rfc2104)) is a hash with a secret key: the same input and key always give the same output, and without the key nobody can compute it
- Deterministic UUIDv8 ([RFC 9562](https://www.rfc-editor.org/rfc/rfc9562), section 5.8), lowercase, made with HMAC-SHA-256 from:
  - A secret key as seed (`FUNCTIONAL_ID_SECRET`)
  - The record type (`area`, `listing` or `activity`)
  - The owner (`competentAuthorityId` or `platformId`)
  - The key fields of the record, per type:
    - Area: `areaName`, `regulation`, the filename and the SHA-256 of the file
    - Activity: `registrationNumber`, `startDatetime`, `endDatetime` and `url`
    - Listing: `url`
  - A generation number (see "Delete, then resubmit" below)
- The key fields go in after validation, in one normalized form:
  - Optional text is trimmed, and `""`, only spaces, `null` and a left-out field all mean "no value" (see [NULL-values](#null-values) below)
  - Equal values are written one way, e.g. the UTC offsets `Z` and `+00:00` in a timestamp, or an omitted `status` and `finished`
  - So `" Name "` and `"Name"` give the same ID
- Result: a record with the same key of the same owner always gets the same ID (see [Idempotency](#idempotency) below)
- Implementation: `app/services/functional_id.py` (`KEY_FIELDS`, `key`)

Why deterministic:

- [Idempotency](#idempotency) on network failure

Why a key, not all fields (activity, listing):

- A key follows the general rule above: derive UUIDs from a stable key, not from content that may change over time
- A correction without an ID becomes a new version, instead of a duplicate record
  - E.g. a corrected `numberOfGuests` keeps its `activityId`
- A new field leaves the ID unchanged, also when fields are added in the future
- The registration number alone is not enough: registration numbers are public, so a bad actor can copy one
  - The `url` keeps a real and a copied listing apart, the owner keeps two platforms apart
- Area keeps all its fields as key: its content is its identity, and production data depends on its IDs
- Up to 1.10.1, the ID of an activity or listing came from all its fields (input version 1)

Why both dates in the activity key:

- An activity is one stay, and a listing has many stays over time: the dates tell the stays apart
- A key without dates (`url`, `registrationNumber`, owner) identifies the listing, not the stay

Why a secret key (seed):

- Without it, anyone could compute the ID of another owner's record, and submit it first as their own ID (the real owner then gets `duplicate_error`)
- The ID would also reveal its content: a guess could be checked
- One key per environment, see [Functional ID secret](./SECURITY.md#functional-id-secret)

Delete, then resubmit:

- A deleted ID stays deleted, because an ID has one owner for good
- So SDEP takes the next generation (0, 1, 2, ...): an identical record becomes a new record with a new ID
- A resend of that new record lands on the same new ID
- A screened listing follows the same path: a changed listing becomes a new listing with a new ID (a new random check), see [Generated listing ID](./LISTING_TECH.md#generated-listing-id)

The public `competentAuthorityId` and `platformId` stay random UUIDv4

- SDEP creates them once per client, so a resend cannot duplicate them

Other:

- A listing that is resent for a new random check returns yet the stored listing (WIP)
- Give two different records with the same key their own IDs: without an ID, SDEP stores them as one, the last as a version of the first
- After a key rotation, a record that is resent without an ID gets a new ID, so it is stored again (avoid this)

---

### Idempotency

The approach: harden SDEP against network failures, while keeping the [versioning](#versioning) pattern.

- **Network failures:** a client does not know whether a write arrived when the response got lost, so it sends the record again. That resend must not create a duplicate.
- **Versioning:** a record with the same ID and other content must still create a new version (an update or correction).
- **Rule:** only the content decides. An identical record is stored only once, a changed record with the same ID is a new version.

| When        | Supplied functional ID by client       | With content as                 | Then for Area                        | Then for Activity                    | Then for Listing                                                |
| ----------- | -------------------------------------- | ------------------------------- | ------------------------------------ | ------------------------------------ | --------------------------------------------------------------- |
| Submitted   | **New, lowercase UUID** **[1]**        | New                             | Submitted ID, new record             | Submitted ID, new record             | Submitted ID, new record (`pending`)                            |
| Submitted   | New, other format (deprecated) **[2]** | New                             | Submitted ID, new record             | Submitted ID, new record             | Submitted ID, new record (`pending`)                            |
| Resubmitted | **Existing, lowercase UUID** **[3]**   | Same as before                  | Same ID, same record **[4]**         | Same ID, same record **[4]**         | Same ID, same record **[4]**, whatever its status               |
| Resubmitted | **Existing, lowercase UUID**           | Different from before           | Same ID, new record version **[5]**  | Same ID, new record version **[5]**  | New version **[5]** while `pending`, otherwise `conflict_error` |
| Resubmitted | Existing, other format (deprecated)    | Same as before                  | Same ID, same record **[4]**         | Same ID, same record **[4]**         | Same ID, same record **[4]**, whatever its status               |
| Resubmitted | Existing, other format (deprecated)    | Different from before           | Same ID, new record version **[5]**  | Same ID, new record version **[5]**  | New version **[5]** while `pending`, otherwise `conflict_error` |
| Submitted   | Empty (deprecated)                     | New                             | New ID (created by SDEP), new record | New ID (created by SDEP), new record | New ID (created by SDEP), new record (`pending`)                |
| Resubmitted | Empty (deprecated)                     | Same as before                  | Same ID, same record **[4]**         | Same ID, same record **[4]**         | Same ID, same record **[4]**, whatever its status               |
| Resubmitted | Empty (deprecated)                     | Other value in key field(s)     | New ID (created by SDEP), new record | New ID (created by SDEP), new record | New ID (created by SDEP), new record (`pending`)                |
| Resubmitted | Empty (deprecated)                     | Other value in non-key field(s) | n/a **[6]**                          | Same ID, new record version **[5]**  | New version **[5]** while `pending`, otherwise a new ID **[7]** |

[1] Unless taken by another owner (`duplicate_error`). This is checked for, but with a UUID this practically never happens.

[2] Unless taken by another owner (`duplicate_error`). A new ID in another format is not supported by the reference implementation SDEP-NL, only the UUID syntax is accepted (`business_logic_error`), see [ID management](#id-management).

[3] Created by the client, or created earlier by SDEP and kept by the client.

[4] SDEP answers OK with the stored version (same ID, same `createdAt`), and writes nothing (**idempotency**).

[5] See [Versioning](#versioning) below.

[6] Every field of an area is a key field.

[7] A screened listing is closed, so SDEP takes the next generation: a new ID, a new `pending` listing (a new random check). See [Generated listing ID](./LISTING_TECH.md#generated-listing-id).

The empty ID rows come last, because leaving the ID empty is deprecated.

The key (it makes the generated ID) means:

- See "Functional IDs created by SDEP" in [ID management](#id-management)

The content (it decides on a resend) means:

- Listing, activity: all fields of the item, except its ID
- Area: `areaName`, `regulation`, the filename and the file content
- Equal values count as the same: the UTC offset `Z` equals `+00:00` in a timestamp, an omitted field equals its default (`status` `finished`, `regulation` `all`), and `""`, only spaces, `null` and an omitted optional field all mean "no value" (see [NULL-values](#null-values) below)

Other cases:

- Same key after a delete (area), without an ID: a new record with a new ID, see "Delete, then resubmit" above
- Same ID after a delete (area): refused, the ID stays deleted
- Both delete cases apply to areas only: activities and listings have no delete endpoint
- Same content of another owner: a new record of that owner (without an ID), or `duplicate_error` (with the ID of the first owner)
- The same record twice in one batch: the last one counts, the earlier one is NOK (`duplicate_error`), see [Bulk](#bulk)
- Two items with the same key in one batch, without an ID: the same rule, the last one counts
- Two different activities with the same key, e.g. two rooms behind one listing on the same dates: without an ID, the second becomes a version of the first. Supply an own `activityId` per activity to keep them apart.
- A changed `url` gives a new key, so a new record

---

**Recomputation**

SDEP detects a resend by comparing its content with the current version of the functional ID:

- Without an ID: the HMAC-SHA-256 of the key only makes the ID, a resend lands on the same ID (see "Functional IDs created by SDEP" in [ID management](#id-management)). SDEP never stores the HMAC.
- With an ID: SDEP uses the ID as supplied, a client ID can be anything
- In both cases: SDEP loads the current version of that ID and compares the content field by field

Why a field comparison:

- Cheap: SDEP loads the current version anyway (owner, status, versioning), and comparing the fields takes microseconds
- Area files are 1 MiB at most (`ck_area_filedata_max_size`), so comparing the bytes is cheap too
- Always in step: `stored_content` sends the stored version through the current request model, so both sides are normalized the same way

Why not a stored hash:

- It ages badly. A hash keeps the normalization of the day it was written. A real resend would then look changed, and SDEP would quietly create a new version. Changes that cause this:
  - A new field with a default
  - Different trimming
  - A new `_INPUT_VERSION`
- It costs more work:
  - A migration
  - A backfill of the existing rows
  - Tests that keep the hash in sync

When to look at this again:

- Areas allow large files. Then add a `file_sha256` column for areas only. Use plain SHA-256, which stays valid after a key rotation.
- The resend check must run without loading the current version.

This is design decision D11, see [Design decisions](#design-decisions).

Implementation: `app/services/functional_id.py` (`content`, `stored_content`), used by the area, listing and activity services.

---

### Versioning

Functional IDs are used for versioning:

- When keeping the **same id** for the **same object**: resubmitting it with changed content creates a new **version**
- Resubmitting it unchanged creates nothing new, see [Idempotency](#idempotency) above
- Always send UUIDs in lowercase, because e.g. `3F2A…` and `3f2a…` are regarded as two different ids, and SDEP-NL refuses a new uppercase UUID (see [ID management](#id-management) above)

---

Implementation details are as follows.

Building upon the standard attribute pattern from the [internal datamodel](./DATAMODEL_TECH.md#overview):

- Technical id (`id`)
- Functional id (`<class name>Id`)
- Display name (`<class name>Name`)
- ... (other attributes)
- Creation timestamp (`createdAt`)
- Ended-at timestamp (`endedAt`) (soft-delete)

The versioning pattern is as follows:

- A write never updates an existing row in place. Instead:
  - the current row is closed by setting its `endedAt`
  - a new row is inserted with a new `createdAt`
  - this means every change creates a new version
- A functional id (e.g. an `areaId`) belongs to one owner, for good:
  - an identity table records the owner, one row per functional id, see [Identity](./DATAMODEL_TECH.md#identity)
  - another owner that submits the id is refused: `409` (`duplicate_error`), or item NOK in a bulk write
- For each functional id, there can be at most one current version:
  - a current version is a row where `endedAt` is `null`
  - a partial unique index enforces this rule in the database
- The owner is the party that submitted the row:
  - for a CA or platform, the owner is the logged-in client (`clientId`)
  - for an area, the owner is the CA
  - for a listing or activity, the owner is the platform
- Areas, listings and activities belong to their owner:
  - a CA owns its areas
  - a platform owns its listings and activities
- SDEP finds these records using the owner's **functional id**:
  - `competentAuthorityId` for a CA
  - `platformId` for a platform
  - these ids stay the same across versions
- SDEP does **not** use the owner's technical database id for lookup:
  - the technical id changes whenever a new version of the owner is created
  - using it would therefore break ownership lookups after an owner changes
  - the technical database ids are solely used for referential integrity: a row points to another row by its technical id (foreign key, FK)
- Example:
  - suppose platform `P1` owns listing `L1`
  - to find that listing, SDEP looks for the current row with:
    - `listingId = L1`
    - `platformId = P1`
  - it does not look for a particular technical version of platform `P1`
- When an owner gets a new version, its related data is not lost:
  - for example, changing a platform's `client_name` creates a new platform version
  - the platform keeps the same `platformId`
  - its listings and activities can therefore still be found
  - the same applies to a CA and its areas
- Older rows keep pointing to the owner version that existed when those rows were written.
  - new rows point to the owner's current version
  - this preserves the history of which owner version was active at the time
  - the same holds for the area that a listing or activity references (its shape and `regulation` at the time)
- Concurrent writes of the same functional id:
  - every write first claims and locks the identity rows of its ids, also for a new id
  - so two requests for the same id wait for each other, instead of both creating a current version
  - two parallel first contacts of a new client also wait: the second one then reuses the CA or platform of the first
  - a remaining unique violation gives HTTP `409` (`conflict_error`), and can be retried
- See also the versioning rules in [Datamodel](./DATAMODEL_TECH.md#classes).

Versioned classes:

| Class              | Functional id          | One current row per | Finds its owner by          |
| ------------------ | ---------------------- | ------------------- | --------------------------- |
| CompetentAuthority | `competentAuthorityId` | `clientId`          | (owner is the login client) |
| Platform           | `platformId`           | `clientId`          | (owner is the login client) |
| Area               | `areaId`               | `areaId`            | `competentAuthorityId`      |
| Listing            | `listingId`            | `listingId`         | `platformId`                |
| Activity           | `activityId`           | `activityId`        | `platformId`                |

Example (area and activities):

1. CA submits an area: a new row, with a technical `id` and the functional `areaId`
2. STR gets the areas: this yields the functional `areaId`s
3. STR submits activities for these `areaId`s: each activity row references the current area row by FK (`activity.area_id` → `area.id`, the area's technical `id`)
4. CA gets its activities: this yields the activities of step 3
5. CA updates the area (same `areaId`): the area gets a new current row (new technical `id`, same `areaId`); the previous row is ended
6. CA gets its activities: this still yields the activities of step 3. They keep referencing the previous area row, but the read matches them through the CA's `client_id` and the functional `areaId`, not through the area's technical `id`
7. STR gets the areas: this yields the current (updated) area, with the same `areaId`
8. STR submits activities for the same `areaId`: these reference the new area row (FK to the new technical `id`)
9. CA gets its activities: this yields the activities of steps 3 and 8

---

### Deleting

---

Concept:

**Soft-Delete**

- When all versions of a functional ID have `endedAt` set, the entity is considered **deactivated**
- Creating a new version with a deactivated functional ID is rejected (HTTP 422)
- This prevents "resurrecting" soft-deleted entities
- The guard applies to: `competentAuthorityId`, `platformId`, `areaId` and `activityId`; listings have no guard, because a listing cannot be deleted

When e.g. an area is deleted, and the CA retrieves activities, then:

- The activities that were submitted for that area are still returned: they keep their FK to the (now ended) area row, and the read matches them through the CA's `client_id`, without filtering on the area's `endedAt`
- STR can no longer submit new activities for that `areaId`: only current areas are found, so these items are NOK (`not_found_error`)
- The CA cannot reuse that `areaId`: a new version of a deactivated `areaId` is rejected (HTTP 422)

---

**Hard-Delete**

Hard-delete removes a row from the database (as opposed to soft-delete, which sets `endedAt`).

When a parent row has child rows referencing it via a foreign key, the database must decide what to do with those children. The three standard behaviours are:

| Behaviour      | FK clause                                     | Effect                                                 | When to use                                                                                  |
| :------------- | :-------------------------------------------- | :----------------------------------------------------- | :------------------------------------------------------------------------------------------- |
| **Restricted** | `NO ACTION` / `RESTRICT` (PostgreSQL default) | Parent delete is **blocked** if children exist         | When children must not exist without their parent, and accidental deletion must be prevented |
| **Nullified**  | `ON DELETE SET NULL`                          | Child FK column is set to `NULL`; children survive     | When children can exist independently (optional relationship)                                |
| **Cascaded**   | `ON DELETE CASCADE`                           | Children are **automatically deleted** with the parent | When children have no meaning without their parent (composition)                             |

**Current implementation:**

All foreign keys use the PostgreSQL default (`NO ACTION`), which is **restricted delete**:

| Parent             | Child         | FK column                     | Hard-delete behaviour                    |
| :----------------- | :------------ | :---------------------------- | :--------------------------------------- |
| CompetentAuthority | Area          | `area.competent_authority_id` | Restricted - blocked if Areas exist      |
| Area               | Activity      | `activity.area_id`            | Restricted - blocked if Activities exist |
| Platform           | Activity      | `activity.platform_id`        | Restricted - blocked if Activities exist |
| Area               | Listing       | `listing.area_id`             | Restricted - blocked if Listings exist   |
| Platform           | Listing       | `listing.platform_id`         | Restricted - blocked if Listings exist   |
| Activity           | *(leaf node)* | -                             | Unrestricted - deletes cleanly           |
| Listing            | *(leaf node)* | -                             | Unrestricted - deletes cleanly           |

In practice, the application uses **soft-delete** (`mark_as_ended`) for all operations. Hard-delete functions are not provided.

---

### Locking

In internet applications, three common locking strategies are typically used:

- **No locking**
  No concurrency protection is applied. This is simple and fast, but concurrent updates may overwrite each other and lead to inconsistent data.

- **Optimistic locking**
  Multiple transactions are allowed to proceed concurrently. Conflicts are detected only when data is written, typically using a version number or timestamp. If a conflict occurs, one transaction must retry.

- **Pessimistic locking**
  Data is locked before modification to prevent concurrent transactions from changing the same records simultaneously. Other transactions must wait until the lock is released.

In SDEP, **pessimistic locking** is used:

- Versioned write operations follow a *mark-as-ended → create-new-version* pattern.
- To prevent concurrent requests from creating duplicate "current" versions, these operations use `SELECT ... FOR UPDATE`.

This approach was chosen because:

- Concurrency on the same entity is expected to be very low.
- Compared to optimistic locking, pessimistic locking is simpler to implement and does not require retry logic.

Pessimistic locking applies to:

- `CompetentAuthority` versioning (single POST), and `Platform` versioning on a rename (bulk POSTs)
- `Area` versioning (single POST)
- `Listing` bulk versioning (the three listing bulk POSTs: submit, screen, acknowledge)
- `Activity` bulk versioning (bulk POST)

---

**Behaviour During Concurrent Requests**

If two requests attempt to version the same entity at the same time:

1. The first request acquires the row lock
2. The second request waits until the first transaction commits
3. The second request then continues safely using the updated state

A lock needs an existing row. For areas, listings and activities that row is the identity row: a write first inserts the identity rows of its new ids (`INSERT ... ON CONFLICT DO NOTHING`), then locks all its identity rows (`SELECT ... FOR UPDATE`, in sorted order, so concurrent writers do not deadlock). So also the first write of a new functional ID waits for a concurrent one, see [Identity](./DATAMODEL_TECH.md#identity). A CA or platform locks its identity row too, because a rename ends the version row: a concurrent request waits, and then reuses the new version. A platform locks only on a rename, so its other bulk writes stay parallel. This lock is `FOR NO KEY UPDATE`, so new IDs that reference the identity row do not wait (see `lock_client` in `app/crud/identity.py`). The first contact of a new client has no row to lock: there the unique `client_id` of the identity table decides. The second request waits on its insert, finds the client of the first one, and uses it (see `ensure_platform` in `app/services/platform.py`, and `_create_competent_authority` in `app/services/area.py`).

Together, this guarantees consistent versioning without duplicate active records.

---

**Performance Considerations - Single-entity versioning**

For single-entity versioning operations, the impact of pessimistic locking is minimal.

- E.g. `POST /area`.

Lock characteristics:

- The lock is applied at **row level** (not table level)
- Only a single row is locked per transaction
- The lock is held for a very short time (~5 ms):
  - Read current version
  - Mark as ended
  - Insert new version
  - Commit transaction

Parallel processing:

- Locks are isolated per functional ID. For example:
- Locking `CompetentAuthority "0363"` does **not** block operations for other authorities
- Requests for different entities continue fully in parallel

Likelihood of contention - only occurs when:

- Two requests target the **same functional ID**, at nearly the **same moment**
- Since each Competent Authority manages only its own areas (scoped through the JWT `client_id`), this scenario is considered extremely unlikely

Expected impact:

- The expected performance impact is negligible
- The overhead of the row-level lock is significantly smaller than the database I/O cost of the query itself

**Performance Considerations - Bulk activity versioning**

Bulk versioning operations use the same locking strategy, but involve larger transactions.

- E.g. `POST /activities/bulk`

Lock characteristics:

- Locks remain **row-level**
- Up to 1000 rows may be locked in a single batch (maximum batch size)
- The transaction duration is longer because it includes:
  - Validation
  - Mark-as-ended operations
  - Bulk insert
  - Commit transaction

Typical transaction duration:

- ~50-200 ms, depending on batch size

Likelihood of contention - only occurs when:

- Two bulk requests originate from the **same platform**
- Both contain overlapping activity IDs
- Both are submitted simultaneously

Different platforms never block each other because queries are filtered by `platformId`.

Worst-case scenario:

- The same platform submits two overlapping 1000-item batches simultaneously
- The second transaction waits for the first to complete (~200 ms)

Even in this scenario:

- No requests fail
- No data corruption occurs
- Consistency is preserved

Expected impact:

- For the expected workload (periodic batch submissions, typically one platform at a time), the performance impact is effectively unnoticeable
- The locking overhead remains lightweight compared to the database cost of the bulk insert itself

---

### NULL-values

A client can say "no value" in three ways: an empty string (`""`), `null`, or by leaving the field out.

- Rule: for an optional field, all three mean "no value"
  - An optional text is trimmed first, so only spaces (`"  "`) also mean "no value", and `" Name "` is stored as `"Name"`
  - So a resend that says "no value" in another way, is still identical content (see also [Idempotency](#idempotency) above)
- Rule: for a required field, all three are NOK
- Best practice followed:
  - The same semantics for `null` and an absent field ([Zalando rule 123](https://opensource.zalando.com/restful-api-guidelines/#123))
  - An empty value read as "not set" ([Google AIP-149](https://google.aip.dev/149))

---

In request bodies and form fields:

| Kind of field                      | Examples                                                                                | Field value `""` results in | Field value `null` results in | Field omitted results in    | Stored as                   |
| ---------------------------------- | --------------------------------------------------------------------------------------- | --------------------------- | ----------------------------- | --------------------------- | --------------------------- |
| Optional functional ID             | `areaId`, `listingId`, `activityId`                                                     | Generated ID                | Generated ID                  | Generated ID                | The ID                      |
| Optional text                      | `areaName`, `listingName`, `activityName` **[1]**                                       | No value (also for `"  "`)  | No value                      | No value                    | `NULL`, or the trimmed text |
| Optional with a default (1/2)      | `regulation` (area)                                                                     | Default (`regulation=all`)  | n/a **[2]**                   | Default (`regulation=all`)  | `all`, or the value         |
| Optional with a default (2/2)      | `status` (activity)                                                                     | NOK **[3]**                 | NOK **[3]**                   | Default (`status=finished`) | `finished`, or the value    |
| Optional number                    | `locatorDesignatorNumber`                                                               | NOK (not a number)          | No value                      | No value                    | `NULL`, or the number       |
| Required text, min 1 character     | `url`, `postCode`, `registrationNumber` (activity)                                      | NOK                         | NOK                           | NOK                         | The value                   |
| Required text, no minimum length   | `thoroughfare`, `postName`, `fullAddress`                                               | Stored as `""` **[4]**      | NOK                           | NOK                         | The value, also `""`        |
| Required reference (functional ID) | `areaId` (listing, activity), `platformId` and `listingId` (screening, acknowledgement) | NOK                         | NOK                           | NOK                         | The value                   |
| Required number or yes/no          | `numberOfGuests`, `declaredAsShortTermRental`                                           | NOK                         | NOK                           | NOK                         | The value                   |
| Required timestamp                 | `startDatetime`, `endDatetime`, `createdAt` (version token)                             | NOK                         | NOK                           | NOK                         | The value                   |
| Required list                      | `countryOfGuests` (`[]` is NOK too), `flags` (`[]` means `clear`)                       | NOK                         | NOK                           | NOK                         | The value                   |

[1] Also `registrationNumber` of a listing, and the address fields `locatorDesignatorLetter` and `locatorDesignatorAddition`.

[2] `regulation` is a form field (multipart), which has no `null`.

[3] `status` is refused when it is `null` or `""`, instead of reading it as the default `finished`. This can still change later, in any version (also v1): requests that fail today would then succeed, and nothing that works today breaks.

[4] Known limitation: `thoroughfare` (street), `postName` (city) and `fullAddress` store `""` instead of refusing it (yet avoids a breaking change, v1).

---

In other places:

- Responses: an empty optional name is left out (`areaName`, `listingName`, `activityName`), an empty optional address field is shown as `null`
- Query filters: an empty filter value (e.g. `?areaId=`) is refused (HTTP 400), as empty parameter values are best avoided ([Zalando rule 136](https://opensource.zalando.com/restful-api-guidelines/#136))
- Arrays: an empty list is `[]`, never `null` (e.g. `flags`)
- Implementation: `empty_string_to_none`, `strip_to_none` and `OptionalText` in `app/schemas/common.py`

---

### Tenant isolation

Each tenant - a Competent Authority (CA) for areas, or a Platform (STR) for listings and activities - can only affect its own data. Isolation is enforced at multiple layers: JWT identity, service-layer scoping, CRUD-layer filtering, and database constraints.

Listings add a second dimension: several audiences read the same rows. There the read scope is fixed by the router per audience, never by a query parameter, so a caller cannot widen what it sees.

---

**Area operations (CA-scoped)**

- **Ownership:** an `areaId` belongs to one CA, recorded in `area_identity`. Another CA that submits it gets `409` (`duplicate_error`): it cannot version, take over or share the area, also not after a delete.
- **Create / update (versioning):** The `mark-as-ended` + `create-new-version` lookup is scoped to the authenticated CA via `get_by_area_id_and_competent_authority_id_str()` with `SELECT ... FOR UPDATE`, after the identity row is locked.
- **Delete (soft-delete):** Scoped lookup by `(areaId, competentAuthorityId)`. If the area belongs to a different CA, the operation returns 404.
- **Deactivation guard:** `exists_any_by_area_id()` is CA-scoped. The owner cannot recreate a deactivated `areaId`.
- **DB constraint:** the `area_identity` primary key on `area_id`, and one current row per `area_id`.

---

**Activity operations (platform-scoped)**

- **Ownership:** an `activityId` belongs to one platform, recorded in `activity_identity`. Another platform gets item NOK (`duplicate_error`).
- **Create / update (bulk versioning):** `get_current_by_activity_ids()` and `bulk_mark_as_ended()` both filter by the public `platformId`, across every version of that platform.
- **Delete:** No delete endpoint exists for activities.
- **DB constraint:** the `activity_identity` primary key on `activity_id`, and one current row per `activity_id`.
- **Deactivation guard:** `get_deactivated_activity_ids()` is platform-scoped, as the Area guard is CA-scoped, and is called on every bulk submission. However, no code path currently puts an activity into a deactivated state - there is no DELETE endpoint, and versioning always creates a new current version. The guard is defensive: if a DELETE endpoint is added in the future, it will prevent resurrection of deactivated activities. Compare with the equivalent Area guard (`exists_any_by_area_id`), which can trigger because areas can be soft-deleted via `DELETE /ca/areas/{areaId}`.

---

**Listing operations (platform-scoped write, audience-scoped read)**

- **Ownership:** a `listingId` belongs to one platform, recorded in `listing_identity`. Another platform gets item NOK (`duplicate_error`).
- **Create / update (bulk versioning):** `get_current_by_listing_ids()` and `bulk_mark_as_ended()` both filter by the public `platformId`, across every version of that platform.
- **Screening and acknowledgement:** both carry the `createdAt` of the version they refer to, checked on the locked current version. A stale token is refused per item (`conflict_error`), so one actor's write never lands on another actor's version.
- **Screening scope:** the LSA writes for any platform, but it names the platform in its payload; the lookup still resolves through `platform_id`, so a screening cannot cross to another platform's listing by `listingId` alone.
- **Read:** the router fixes the `ListingScope` from the bearer token - `platform_client_id` for STR, `competent_authority_client_id` for CA, neither for LSA/LMA/STA - plus a fixed lifecycle status per audience. The scope is keyword-only with no default, so an unscoped read has to be written out.
- **Delete:** no delete endpoint exists for listings.
- **DB constraint:** the `listing_identity` primary key on `listing_id`, and one current row per `listing_id`.

---

**Enforcement layers**

| Layer       | Area                                                       | Activity                                                   | Listing                                                           |
| :---------- | :--------------------------------------------------------- | :--------------------------------------------------------- | :---------------------------------------------------------------- |
| **JWT**     | `client_id` identifies the CA                              | `client_id` identifies the platform (STR)                  | `client_id` identifies the platform (STR) or the reading audience |
| **API**     | Passes `client.id` to service; not overridable by the body | Passes `client.id` to service; not overridable by the body | Router fixes the `ListingScope`; no filter can widen it           |
| **Service** | Scoped lookups via `competent_authority_id_str`            | Scoped lookups via `platform_id`                           | Scoped lookups via `platform_id`, plus the version token          |
| **CRUD**    | WHERE clauses include `competent_authority_id`             | WHERE clauses include `platform_id`                        | WHERE clauses include `platform_id` and/or the scope joins        |
| **DB**      | `area_identity` (one owner per id) + FK                    | `activity_identity` (one owner per id) + FK                | `listing_identity` (one owner per id) + FK                        |

---

### Lazy loading

- **Default lazy loading**

  - Relationships have no explicit `lazy=` parameter (uses SQLAlchemy defaults)

- **Custom eager loading** via `selectinload()` at query time

  - When relationships are needed, CRUD functions explicitly load them, e.g.:

    ```python
    stmt = select(Activity).options(
        selectinload(Activity.platform),
        selectinload(Activity.area).selectinload(Area.competent_authority),
    )
    ```

- **Benefits**

  - Eager-when-needed (loads relationships in bulk via `selectinload`)
  - Idiomatic (reduced boilerplate, less-verbose than manual queries)

`crud/listing.py` uses the same pattern, loading `Listing.platform` and
`Listing.area` (with its competent authority) at query time.

---

### Data flow

What each write does to the data, step by step and field by field, is documented per
resource, next to the rest of that resource's design:

- [Area](./AREA_TECH.md#data-flow) - `POST /areas` and `DELETE /areas/{areaId}`
- [Activity](./ACTIVITY_TECH.md#data-flow) - `POST /activities/bulk`
- [Listing](./LISTING_TECH.md#data-flow) - the three listing writes

All three follow the same shape, described above: validate, resolve references, version
under lock, commit at the API transaction boundary. The reads add nothing to the data;
they apply the scope and the filters, see [API](./API_TECH.md#filtering).

## Transactions

Two session factories handle different operation types:

| Dependency               | Session Type                | Transaction                                   | Used by                   |
| ------------------------ | --------------------------- | --------------------------------------------- | ------------------------- |
| `get_async_db`           | Write (autoflush=True)      | Auto-commit on success, rollback on exception | POST and DELETE endpoints |
| `get_async_db_read_only` | Read-only (autoflush=False) | No transaction overhead                       | GET endpoints             |

Write endpoints use `get_async_db`, which wraps the endpoint function in a single transaction. If any error occurs, the entire operation is rolled back. On success, the transaction is committed automatically.

The commit must happen before the response is sent, so a 2xx means the data is stored:

- Declare the session as `Depends(get_async_db, scope="function")`
- The FastAPI default (`scope="request"`) runs the commit after the response is sent. A client can then get `201`, read the resource back and get `404`, or get `201` for data that a failed commit never stored.
- The session is closed when the endpoint function returns, so build the response inside the function (`JSONResponse`, `Response`), not from ORM objects that need the session afterwards.
- `backend/tests/api/test_write_session_scope.py` fails the build for a route that uses the default scope.

## Validations

Validation is distributed across three layers, each with a distinct responsibility.

---

### Layers

| Layer                             | Responsibility                                              | Mechanism                                           | Example                                                              |
| --------------------------------- | ----------------------------------------------------------- | --------------------------------------------------- | -------------------------------------------------------------------- |
| **Schemas (Pydantic)**            | Syntax: types, formats, lengths, patterns                   | Pydantic `Field()` constraints and type annotations | `activityId` must match `^[A-Za-z0-9-]+$`, max 64 chars              |
| **Service**                       | Business rules: referential integrity, state checks         | Python logic, database lookups                      | Area must exist, deactivated entities cannot be resubmitted          |
| **Model (SQLAlchemy/PostgreSQL)** | Data integrity: uniqueness, foreign keys, check constraints | Database constraints, model defaults                | Unique constraint on `(area_id, competent_authority_id, created_at)` |

---

### Functional IDs (general)

All functional IDs conform to a single pattern defined in `app/schemas/common.py`:

```
^[A-Za-z0-9-]+$    (1–64 characters, alphanumeric with hyphens)
```

Functional IDs are case-sensitive, so that existing IDs that are not UUIDs stay as the client knows them: `ABC` and `abc` are two IDs. SDEP generates lowercase UUIDs, see [ID management](#id-management).

A new ID that the client supplies must also be a lowercase UUID, see [Functional IDs (user-supplied)](#functional-ids-user-supplied).

This pattern is expressed as two reusable types:

| Type                   | Base type     | Used for                                                                                         |
| ---------------------- | ------------- | ------------------------------------------------------------------------------------------------ |
| `FunctionalId`         | `str`         | IDs that **must** be present (references to existing entities, response fields, path parameters) |
| `OptionalFunctionalId` | `str \| None` | IDs that **may** be omitted (create inputs where the system generates a UUID if not provided)    |

---

### Functional IDs (user-supplied)

**Area, listing and activity functional IDs** can be user-supplied.

These IDs are submitted by the caller in the request body or form fields and validated **declaratively by Pydantic** before the endpoint function body runs:

| Endpoint                           | Field                 | Type                   | Pydantic validates?                                       | When omitted                                   |
| ---------------------------------- | --------------------- | ---------------------- | --------------------------------------------------------- | ---------------------------------------------- |
| `POST /api/ca/v1/areas`            | `areaId` (form field) | `OptionalFunctionalId` | Yes - `Annotated[OptionalFunctionalId, Form()]`           | Deterministic UUIDv8 (`generate_id()`) **[1]** |
| `POST /api/str/v2/listings/bulk`   | `listingId` per item  | `OptionalFunctionalId` | Yes - via `TypeAdapter(ListingRequest)` in service layer  | Deterministic UUIDv8 (`generate_id()`) **[1]** |
| `POST /api/str/v1/activities/bulk` | `activityId` per item | `OptionalFunctionalId` | Yes - via `TypeAdapter(ActivityRequest)` in service layer | Deterministic UUIDv8 (`generate_id()`) **[1]** |

[1] Before the insert, because the id is claimed first (see [Identity](./DATAMODEL_TECH.md#identity)): `services/area.py`, `services/listing_bulk.py`, `services/activity_bulk.py`, with `services/functional_id.py`. See **[2]** in [ID management](#id-management).

**UUID format of a new, supplied ID** (service layer):

- A new `areaId`, `listingId` or `activityId` must be a lowercase UUID, see "UUID format check in SDEP-NL" in [ID management](#id-management)
- The check runs in the service layer, right before the ID is claimed, because it needs the database: an existing ID of the same owner stays accepted
- Implementation: `refused_ids` in `services/functional_id.py`, with `FUNCTIONAL_ID_UUID_REQUIRED` as setting

**Why `POST /api/ca/v1/areas` uses `Form()` instead of a JSON body** (see implementation):

- `POST /api/ca/v1/areas` accepts **multipart/form-data** (required for file upload), so each field is an individual `Form()` parameter
  - The `Annotated[OptionalFunctionalId, Form()]` type annotation ensures Pydantic still validates the form field declaratively, just like JSON body fields
- `POST /api/str/v1/activities/bulk` accepts a JSON body; per-item validation is done via `TypeAdapter(ActivityRequest)` in the service layer

---

### Owner IDs and JWT client IDs

**Platform and Competent Authority public functional IDs** are generated UUID strings stored in `platform.platform_id` and `competent_authority.competent_authority_id`.

These public owner IDs are returned as `platformId` and `competentAuthorityId` in API responses. They are not supplied in request payloads and are not derived from JWT usernames or client identifiers.

The JWT token's `client_id` claim is stored separately in the private `client_id` column on `Platform` and `CompetentAuthority`. Service and CRUD code use this private value for lookup, ownership scoping, versioning, and deactivation checks.

| Endpoint                                         | Router                                    | JWT claim used for scoping   | Public owner ID exposed in responses |
| ------------------------------------------------ | ----------------------------------------- | ---------------------------- | ------------------------------------ |
| `POST /api/ca/v1/areas`                          | `areas.py`                                | `client_id`                  | `competentAuthorityId`               |
| `GET /api/ca/v1/areas`                           | `areas_list_v1.py`                        | `client_id`                  | `competentAuthorityId`               |
| `GET /api/ca/v2/areas`                           | `areas_list_v2.py`                        | `client_id`                  | `competentAuthorityId`               |
| `GET /api/ca/v1/areas/count`                     | `areas.py`                                | `client_id`                  | n/a                                  |
| `GET /api/ca/v1/areas/{areaId}`                  | `areas.py`                                | `client_id`                  | n/a                                  |
| `DELETE /api/ca/v1/areas/{areaId}`               | `areas.py`                                | `client_id`                  | n/a                                  |
| `POST /api/str/v2/listings/bulk`                 | `str/listings_bulk_v2.py`                 | `client_id`                  | `competentAuthorityId`, `platformId` |
| `GET /api/str/v2/listings`                       | `str/listings_v2.py`                      | `client_id`                  | `competentAuthorityId`, `platformId` |
| `POST /api/str/v2/listing-acknowledgements/bulk` | `str/listing_acknowledgements_bulk_v2.py` | `client_id`                  | `competentAuthorityId`, `platformId` |
| `GET /api/lsa/v2/listings`                       | `lsa/listings_v2.py`                      | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `POST /api/lsa/v2/listing-screenings/bulk`       | `lsa/listing_screenings_bulk_v2.py`       | none (`platformId` per item) | `competentAuthorityId`, `platformId` |
| `GET /api/ca/v2/listings`                        | `ca/listings_v2.py`                       | `client_id`                  | `competentAuthorityId`, `platformId` |
| `GET /api/lma/v2/listings`                       | `lma/listings_v2.py`                      | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `GET /api/sta/v2/listings`                       | `sta/listings_v2.py`                      | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `GET /api/ca/v1/activities`                      | `activities_v1.py`                        | `client_id`                  | `competentAuthorityId`, `platformId` |
| `GET /api/ca/v1/activities/count`                | `activities_v1.py`                        | `client_id`                  | n/a                                  |
| `GET /api/ca/v2/activities`                      | `activities_v2.py`                        | `client_id`                  | `competentAuthorityId`, `platformId` |
| `GET /api/ca/v2/activities/count`                | `activities_v2.py`                        | `client_id`                  | n/a                                  |
| `POST /api/str/v1/activities/bulk`               | `str/activities_bulk_v1.py`               | `client_id`                  | `competentAuthorityId`, `platformId` |
| `POST /api/str/v2/activities/bulk`               | `str/activities_bulk_v2.py`               | `client_id`                  | `competentAuthorityId`, `platformId` |
| `GET /api/sta/v1/activities`                     | `sta/activities_v1.py`                    | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `GET /api/sta/v1/activities/count`               | `sta/activities_v1.py`                    | none (roles only, unscoped)  | n/a                                  |
| `GET /api/sta/v2/activities`                     | `sta/activities_v1.py`                    | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `GET /api/sta/v2/activities/count`               | `sta/activities_v1.py`                    | none (roles only, unscoped)  | n/a                                  |
| `GET /api/ama/v1/activities`                     | `ama/activities_v1.py`                    | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `GET /api/ama/v1/activities/count`               | `ama/activities_v1.py`                    | none (roles only, unscoped)  | n/a                                  |
| `GET /api/ama/v2/activities`                     | `ama/activities_v1.py`                    | none (roles only, unscoped)  | `competentAuthorityId`, `platformId` |
| `GET /api/ama/v2/activities/count`               | `ama/activities_v1.py`                    | none (roles only, unscoped)  | n/a                                  |

The private `client_id` is never serialized in public API responses, OpenAPI examples, or public documentation as an owner ID.

## Exceptions

All exceptions are handled by global exception handlers:

- Defined in `app/exceptions/handlers.py`, and
- Registered in `app/api/common/exception_handlers.py`

The table below maps **application exceptions** to **HTTP status codes**:

| Application Exception                 | Description                                                                                                                                            | HTTP Status Code                  |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------- |
| `RequestValidationError`              | Invalid query parameters on a GET request (e.g. `offset=-1` or `limit=abc`)                                                                            | 400                               |
| `HTTPException`                       | Missing/invalid token claims, missing roles, missing credentials, inline input validation, resource not found, oversized upload (see `upload_size.py`) | 400 / 401 / 403 / 404 / 413 / 422 |
| `InvalidTokenError`                   | Invalid token (subtype of AuthenticationError)                                                                                                         | 401                               |
| `AuthenticationError`                 | Invalid or expired token                                                                                                                               | 401                               |
| `AuthorizationError`                  | Insufficient permissions                                                                                                                               | 403                               |
| `ResourceNotFoundError`               | Resource not found                                                                                                                                     | 404                               |
| `DuplicateResourceError`              | Functional id of another owner (`duplicate_error`), do not retry                                                                                       | 409                               |
| `IntegrityError` (unique violation)   | A concurrent request wrote the same current row first; other integrity errors are 500                                                                  | 409                               |
| `RequestValidationError`              | Invalid request body on a POST request (e.g. missing required field or wrong value type)                                                               | 422                               |
| `ApplicationValidationError`          | Business rule violations (e.g. start time later than end time is NOK )                                                                                 | 422                               |
| `Exception`                           | Catch-all (unexpected code failure)                                                                                                                    | 500                               |
| `DatabaseOperationalError`            | Database temporarily unavailable                                                                                                                       | 503                               |
| `AuthorizationServerOperationalError` | Authorization server temporarily unavailable (also a Keycloak 5xx on `/token`)                                                                         | 503                               |
| `MalwareScannerOperationalError`      | Malware scanner (ClamAV) could not complete the scan of an upload                                                                                      | 503                               |

*For the complete list of HTTP status codes used by the API, see [HTTP status codes](API_TECH.md#http-status-codes).*

## Bulk

The bulk endpoint `POST /api/str/v1/activities/bulk` is the single entry point for all STR activity submissions. The three listing bulk endpoints (`POST /listings/bulk`, `POST /listing-screenings/bulk`, `POST /listing-acknowledgements/bulk`, see [Listing (technical)](./LISTING_TECH.md)) follow the same design; where they differ (state preconditions, the `createdAt` version token, `conflict_error`) is described there.

---

### Approach

At high volumes (500K-4M records/day, ~6-46 records/second average), PostgreSQL is not the bottleneck - a standard Postgres instance can process thousands of transactions per second. The actual bottlenecks are:

1. **Network latency** - solved by batching 500-1000 items per API call
2. **Disk I/O (WAL pressure)** - solved by multi-row `INSERT ... VALUES` instead of individual inserts

Five implementation strategies were evaluated:

| Option | Strategy              | Validation   | Mechanism                                                                  | Verdict                      |
| :----- | :-------------------- | :----------- | :------------------------------------------------------------------------- | :--------------------------- |
| **1**  | Single, Sync          | Direct       | 1 request = 1 insert. Enormous network overhead.                           | Not recommended              |
| **2**  | Single, Async         | Direct       | `await session.add()`. No bulk advantage, high WAL pressure.               | N/A                          |
| **3**  | **Bulk, Sync**        | Direct (App) | API validates batch in Python. Writes "clean" data to DB in one go.        | **Best for direct feedback** |
| **4a** | Bulk, Async (Staging) | Deferred     | API writes raw JSON to an unlogged Postgres table. Worker validates later. | Best without extra infra     |
| **4b** | Bulk, Async (Queue)   | Deferred     | API puts batch on Redis/Kafka. Workers validate and write.                 | Best for scalability         |

**Option 3 (Bulk, Sync) is the chosen approach.** At this volume, the two async alternatives solve problems that do not apply here:

- **Async with staging table (4a):** defers validation to a background worker, which means the client does not get per-item OK/NOK feedback in the HTTP response. Adds operational complexity (worker process, polling/callback for results) without a performance need.
- **Async with queue (4b):** introduces additional infrastructure (Redis/Kafka + consumer workers). Justified only for extreme peak-absorption or cross-service fan-out, neither of which applies at this volume.

Synchronous bulk gives the client **immediate, per-item feedback** (OK/NOK with error reasons) in the same HTTP response, requires **no extra infrastructure** beyond the API and database, and keeps the architecture simple - validation and insert happen in one transaction with no background workers or message brokers.

---

### Validation flow

Every bulk endpoint validates in the application layer, not in the database. Instead of
having the database check each record via savepoints:

- Application-level Pydantic validation is **many times faster** than database savepoints
- **Horizontally scalable**: add more API nodes under load
- **Single reference query per batch** (not per record)
- Only "clean" (validated) data reaches the database
- No savepoints or nested transactions needed, which avoids the overhead of extra database round-trips

The four steps, the same for the activity write and the three listing writes:

| Step                               | What                                                                                       | How                                                                   |
| ---------------------------------- | ------------------------------------------------------------------------------------------ | --------------------------------------------------------------------- |
| **1. Pydantic check**              | Validate each item against its request schema; a failed item is NOK with the error reason  | `TypeAdapter(<Item>Request).validate_python()` per item               |
| **2. Referential integrity check** | Fetch every referenced ID in one query into a `dict` (O(1) lookup); an unknown ID is NOK   | one `SELECT ... WHERE ... IN (...)` per batch                         |
| **3. Versioning under lock**       | Lock the current version, check the preconditions on it, mark it ended and insert the next | `SELECT ... FOR UPDATE`, then one `UPDATE` and one multi-row `INSERT` |
| **4. Feedback**                    | Per-item OK/NOK response in the original order **[1]**                                     | JSON response with summary counts                                     |

[1] Each item carries the batch-item `status` and either the embedded resource (OK) or an `errors` object (NOK). An embedded activity or listing also carries its own lifecycle `status`.

**Why step 2 after step 1:** it prevents unvalidated (untrusted) data from being used in
database operations.

**Why the step-3 checks must run on the locked row:** a state change creates a new version,
so a value read before the lock would be stale. Activities have no precondition beyond the
deactivation guard; listings check the state and the version token there, see
[Concurrency](./LISTING_TECH.md#concurrency).

What each write does per field is in the resource documents:
[Area](./AREA_TECH.md#data-flow), [Activity](./ACTIVITY_TECH.md#data-flow),
[Listing](./LISTING_TECH.md#data-flow).

---

**Contract versus runtime**

The wire contract (OpenAPI) and the runtime validation behaviour are deliberately decoupled.
`ActivityBulkRequest` is the worked example below; `ListingBulkRequest`,
`ListingScreeningBulkRequest` and `ListingAcknowledgementBulkRequest` work identically.

- **Contract (OpenAPI)** - `ActivityBulkRequest.activities` is typed concretely as `list[ActivityRequest]`, so the spec documents the full item shape instead of an untyped object.
- **Runtime** - items are *not* validated at request-parse time. If Pydantic validated the whole list eagerly, one bad item would return HTTP 422 for the entire batch and the per-item OK/NOK flow would be unreachable.

Implementation:

- The field is declared as `list[SkipValidation[ActivityRequest]]`
  - `SkipValidation` keeps the declared type for JSON-schema generation but replaces the runtime validator with a pass-through
  - So items arrive at the service layer as raw dicts
  - Exactly what step 1 (`TypeAdapter(ActivityRequest).validate_python()` per item) expects
- Because `SkipValidation` makes FastAPI's model-discovery pass treat the field as a leaf, `ActivityRequest` is **not** auto-registered in `components.schemas`
  - FastAPI inlines its schema into `items`
  - A post-processing hook in `app/api/common/openapi.py` (`extract_bulk_item_schemas`, one table row per bulk request) lifts the inlined schema out and replaces the inline with a `$ref` to `#/components/schemas/ActivityRequest`, restoring it as a reusable named component
  - This follows the same pattern already used in that file for renaming `Body_*` schemas

Result:

- The contract is schema-concrete and reusable, for every bulk request
- Runtime behaviour preserves per-item NOK feedback unchanged

---

### Status codes

| HTTP Status                   | When                                                                |
| ----------------------------- | ------------------------------------------------------------------- |
| **201 Created**               | All items created successfully (`failed == 0`)                      |
| **200 OK**                    | Partial success: some OK, some NOK (`succeeded > 0 AND failed > 0`) |
| **422 Unprocessable Content** | All items failed validation (`succeeded == 0`)                      |

---

### Design decisions

| #       | Decision                                                                                                                                   | Rationale                                                                                            |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------- |
| **D1**  | **Per-item Pydantic validation** - the request accepts raw dicts, each validated individually in the service layer                         | One invalid item must not block the other (999) items in the batch                                   |
| **D2**  | **Intra-batch duplicates: last-wins** - of a repeated functional ID in one batch only the last is processed, the others are NOK            | Deterministic for clients, no ambiguity about which version wins; extends across requests **[1]**    |
| **D3**  | **Versioning: batch UPDATE before INSERT** - current versions are ended with one `UPDATE ... WHERE <id> IN (...)` first                    | Same semantics as single-endpoint versioning, with 1 UPDATE + 1 INSERT instead of per-item queries   |
| **D4**  | **Platform resolution: version only on name change** - resolved once per platform-owned batch, a new version only if `client_name` changed | No versioning churn when one platform submits many batches with unchanged credentials                |
| **D5**  | **Deactivated entities rejected** - a functional ID whose versions all have `endedAt` set is NOK when submitted again                      | No "resurrecting" of soft-deleted entities; consistent with the single endpoint                      |
| **D6**  | **No `ON CONFLICT DO NOTHING`** - explicit versioning (mark-as-ended + new insert) instead of a database-level upsert                      | The upsert is a common idempotency practice, but the data model needs explicit `endedAt` versioning  |
| **D7**  | **Single transaction scope** - the whole bulk operation is one transaction; a failed INSERT rolls everything back                          | No partial database state; consistent with the `get_async_db` auto-commit/rollback model             |
| **D8**  | **SQLite compatibility** - the bulk INSERT and all queries work on PostgreSQL and SQLite                                                   | Unit tests run on in-memory SQLite; the `StringArray` TypeDecorator handles dialect differences      |
| **D9**  | **Lifecycle status on activities** - `status` is `finished` (default) or `cancelled`; resubmitting as `cancelled` adds a version           | Platforms correct previously submitted stays without a change to the versioning model                |
| **D10** | **State precondition and version token on listing writes** - refused per item on a wrong state or a stale `createdAt` **[2]**              | Several actors write the same listing asynchronously; one version's flags must never land on another |
| **D11** | **Resend detection: field comparison, no stored hash** - a resend is compared field by field with the current version **[3]**              | Always normalized the same way on both sides; no migration or backfill                               |
| **D12** | **Generated ID from a key** - an activity or listing without an ID gets an ID from its key fields, not from all fields **[4]**             | Corrections become versions, new fields leave IDs unchanged                                          |

[1] Combined with pessimistic locking ([Locking](#locking)): when two concurrent batches contain the same `activityId`, `SELECT ... FOR UPDATE` serializes them, so the second batch waits for the first to commit and then overwrites it. Last-wins holds within a batch and across requests.

[2] The check runs on the locked current version: the state must be the one the write expects, and the submitted `createdAt` must still be current. D1 to D8 hold unchanged for the three listing bulk endpoints. D9 has no listing equivalent: a listing's `status` is not set by the caller but derived from the write, see [Transitions](./LISTING_TECH.md#transitions). D10 is the one concept activities do not have, because an activity has a single writer (the platform) while a listing has three (platform, LSA, platform again).

[3] Holds for areas, listings and activities, on the single and the bulk endpoints. Rationale and when to look at it again: [Idempotency](#idempotency), "Recomputation".

[4] Key fields and motivation: "Functional IDs created by SDEP" in [ID management](#id-management). An area keeps all its fields as key.
