SHELL := /bin/bash

# Every target is phony (none produces a file of its own name). Keep this list in
# definition order, one line per "##@" section, so it doubles as a table of contents
# and any drift from the file layout is visible in review.
.PHONY: .build .clean-stale \
        postgres-up postgres-down \
        postgres-login postgres-status postgres-status-full .drop-database .migrate-database .load-test-data postgres-drop postgres-migrate postgres-load postgres-drop-migrate postgres-drop-migrate-load postgres-size \
        postgres-auditlog postgres-auditlog-unknown postgres-areas postgres-areas-count postgres-platforms postgres-activities postgres-activities-count postgres-activities-diff postgres-activities-delete-dry postgres-activities-delete postgres-count \
        postgres-prep-areas postgres-clean-testrun \
        dbgate-up dbgate-down dbgate-recreate dbgate-status \
        keycloak-up keycloak-down .keycloak-wait .keycloak-realm .keycloak-admin .keycloak-roles keycloak-generate-machine-clients keycloak-configure keycloak-show-client-public-key keycloak-match-client-public-keys .get-client-credentials \
        .authenticate client-signed-jwt bearer ping \
        backend-up backend-down backend-recreate \
        up down recreate status urls \
        .is-up .ensure-up test-smoke test-full test-full-keep test-full-verbose test-suites test-ca test-str test-sta test-lsa test-lma test-ama test-tenant test-security \
        .postgres-up-unless-ci test-migrations \
        test-perf test-perf-keep test-perf-verbose \
        test-malware test-upload test-cve test-cve-offline \
        test test-keep \
        md-lint md-format md-validate-links \
        spell-check \
        all ci-gate dod dod-continue \
        postgres-logs keycloak-logs backend-logs dbgate-logs fullstack-logs \
        help

.DEFAULT_GOAL := help

ifndef CI
-include .env
-include .env.extra
endif

POSTGRES_HOST ?= localhost
export POSTGRES_HOST POSTGRES_PORT POSTGRES_DB_NAME POSTGRES_DB_USER POSTGRES_DB_PASSWORD

# Development runs the production image with the backend source bind-mounted over it
# and uvicorn in reload mode (docker-compose.yml), so code changes need no rebuild.
DOCKER_COMPOSE := docker compose --env-file .env $(if $(wildcard .env.extra),--env-file .env.extra,)
# Client-signed JWT test clients. The generator emits one client per role (CA,
# STR, STA, LSA, LMA, AMA) into KEYCLOAK_JWT_CLIENT_DIR, named
# "<client-id>.private.pem" and "<client-id>.public.yaml", so any client's key
# path follows from its id and needs no variable of its own. Keep MACHINE_CLIENTS_EXTENDED_YAML in sync with
# KC_APP_REALM_MACHINE_CLIENT_YAML in .env - both name the same file.
KEYCLOAK_JWT_CLIENT_DIR ?= tmp
MACHINE_CLIENTS_EXTENDED_YAML ?= tmp/machine-clients-extended.yaml

# Disable BuildKit provenance/SBOM attestations. With the containerd image store,
# attestations wrap the image in a manifest list and embed build timestamps, so
# every build — even a fully cached one — yields a new image digest. That makes
# `docker compose up -d` needlessly recreate the backend container on each `make up`.
export BUILDX_NO_DEFAULT_ATTESTATIONS := 1

DBGATE_PID_FILE := /tmp/dbgate.pid
DBGATE_PROCESS_PATTERN := /tmp/.mount_[d]bgate.*/dbgate|dbgate-7\.1\.2-linux_x86_64\.AppImage

# Progress messages follow the target they belong to: the opening line restates the
# target's "##" help text as "<verb>ing ...", the closing line as "✅ <verb>ed ...!".
# Emoji carry the action, so a scrolling log stays scannable:
#   🚀 start   🛑 stop   🗑️ drop   🔄 change/configure   📥 load   🐳 build image
#   🔍 show    🧪 test   🔒 scan   📝 format   📜 logs    🔐 login
#   ✅ done    ❌ failed  ⚠️ warning  ℹ️ hint

# Common helpers

.build: ## Build
	@echo "🐳 Building fullstack..."
	$(DOCKER_COMPOSE) build
	@echo "✅ Fullstack built!"
	@echo "📊 Images:"
	@set -a && source .env && set +a && docker images | grep $$APP_PREFIX

.clean-stale: ## Remove stale containers
	@echo "🧹 Cleaning stale containers..."
	@set -a && source .env && set +a && \
	docker ps -a --filter "name=$$APP_PREFIX" --filter "status=exited" -q | xargs -r docker rm -f || true
	@$(DOCKER_COMPOSE) rm -f initdb 2>/dev/null || true
	@echo "✅ Stale containers cleaned!"

##@ Postgres (server)

postgres-up: .clean-stale ## Start postgres
	@echo "🚀 Starting postgres..."
	$(DOCKER_COMPOSE) up -d --wait postgres
	@echo "✅ Postgres started!"

postgres-down: ## Stop and remove postgres (including volumes)
	@echo "🛑 Stopping and removing postgres (including volumes)..."
	$(DOCKER_COMPOSE) stop postgres
	$(DOCKER_COMPOSE) rm -f -v postgres
	@docker volume rm $$(docker volume ls -q | grep postgres_data) 2>/dev/null || true
	@echo "✅ Postgres stopped, removed, and volumes cleaned!"

##@ Postgres (database)

postgres-login: ## Login to postgres
	@echo "🔐 Logging in to postgres..."
	docker exec -it $$($(DOCKER_COMPOSE) ps -q postgres) psql -U postgres -d sdep-data

postgres-status: ## Show postgres tables
	@set -a && source .env && set +a && \
	echo "🔍 Showing tables for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c "\\dt"
	@echo ""
	@echo "🔍 Showing structure of each table..."
	@set -a && source .env && set +a && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -t -c "SELECT tablename FROM pg_tables WHERE schemaname='public'" | \
	while read -r table; do \
		if [ -n "$$table" ]; then \
			echo ""; \
			echo "=== Table: $$table ==="; \
			docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c "SELECT column_name, data_type, is_nullable FROM information_schema.columns WHERE table_schema='public' AND table_name='$$table' ORDER BY ordinal_position"; \
		fi; \
	done

postgres-status-full: postgres-status ## Show postgres tables with full details
	@echo ""
	@echo "🔍 Showing full structure of each table..."
	@set -a && source .env && set +a && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -t -c "SELECT tablename FROM pg_tables WHERE schemaname='public'" | \
	while read -r table; do \
		if [ -n "$$table" ]; then \
			echo ""; \
			echo "=== Table: $$table (full details) ==="; \
			docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c "\\d+ $$table"; \
		fi; \
	done

.drop-database: ## Drop and recreate database (empty)
	@set -a && source .env && set +a && \
	echo "🗑️ Dropping and recreating database $$POSTGRES_DB_NAME..." && \
	docker exec -i sdep-postgres psql -U $$POSTGRES_SUPER_USER -d postgres < postgres/clean-app.sql
	@echo "✅ Database dropped and recreated!"

.migrate-database: ## Migrate database (create/update tables)
	@echo "🔄 Running database migrations..."
	@docker exec -i $$($(DOCKER_COMPOSE) ps -q backend) alembic upgrade head
	@echo "✅ Database migrations completed!"

.load-test-data: ## Load test data into database
	@echo "📥 Loading test data..."
	@set -a && source .env && set +a && \
	echo "Using PostgreSQL user: $$POSTGRES_SUPER_USER" && \
	echo "Connecting to database: $$POSTGRES_DB_NAME" && \
	echo "Executing SQL files..." && \
	for sql_file in $$(ls test-data/*.sql 2>/dev/null | sort); do \
		echo "  Executing: $$sql_file"; \
		docker exec -i sdep-postgres psql -U $$POSTGRES_SUPER_USER -d $$POSTGRES_DB_NAME -v ON_ERROR_STOP=1 < "$$sql_file"; \
	done
	@echo "✅ Test data loaded!"

# The drop targets ask first on the command line, confirm.sh skips the question in CI.
# make up calls the hidden steps (.drop-database etc.) directly, so it runs unattended.
postgres-drop: .clean-stale ## Drop tables (recreate empty database)
	@set -a && source .env && set +a && \
	$(CURDIR)/scripts/confirm.sh postgres-drop "drop all tables" "Database=$$POSTGRES_DB_NAME"
	@echo "🗑️ Dropping sdep-database tables..."
	@$(MAKE) --no-print-directory .drop-database
	@echo "✅ SDEP database tables dropped!"

postgres-migrate: ## Migrate tables (create/update)
	@echo "🔄 Migrating sdep-database..."
	@$(MAKE) --no-print-directory .migrate-database
	@echo "✅ SDEP database migrated!"

postgres-load: .clean-stale ## Load test data (01-competent-authority.sql + 02-area-generated.sql)
	@echo "📥 Loading test data into sdep-database..."
	@$(MAKE) --no-print-directory .load-test-data
	@echo "✅ SDEP test data loaded!"

postgres-drop-migrate: .clean-stale ## Drop + migrate
	@set -a && source .env && set +a && \
	$(CURDIR)/scripts/confirm.sh postgres-drop-migrate "drop all tables and migrate" "Database=$$POSTGRES_DB_NAME"
	@echo "🔄 Dropping and migrating sdep-database..."
	@$(MAKE) --no-print-directory .drop-database .migrate-database
	@echo "✅ SDEP database dropped and migrated!"

postgres-drop-migrate-load: .clean-stale ## Drop + migrate + load
	@set -a && source .env && set +a && \
	$(CURDIR)/scripts/confirm.sh postgres-drop-migrate-load "drop all tables, migrate and load test data" "Database=$$POSTGRES_DB_NAME"
	@echo "🔄 Dropping, migrating and loading sdep-database..."
	@$(MAKE) --no-print-directory .drop-database .migrate-database .load-test-data
	@echo "✅ SDEP database dropped, migrated and loaded!"

postgres-size: ## Show database size
	@set -a && source .env && set +a && \
	echo "🔍 Showing size of database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c "SELECT pg_size_pretty(pg_database_size(current_database()));"

##@ Postgres (data)

# Sorted by timestamp, oldest first. SORT=latest shows the latest rows first.
# id breaks ties between rows with the same timestamp.
AUDITLOG_ORDER = $(if $(filter latest,$(SORT)),DESC,ASC)
postgres-auditlog: ## Show audit log (SORT=latest, default oldest first)
	@set -a && source .env && set +a && \
	echo "🔍 Showing audit log for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT * FROM audit_log ORDER BY timestamp $(AUDITLOG_ORDER), id $(AUDITLOG_ORDER)"

# Requests to paths that match no API route (action 'unknown'), grouped per path.
# Shows whether they come from scanners (e.g. /.env) or a client using a wrong URL.
postgres-auditlog-unknown: ## Show audit log requests to unknown paths, grouped per path
	@set -a && source .env && set +a && \
	echo "🔍 Showing audit log requests to unknown paths for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT http_method, path, COUNT(*), MIN(timestamp), MAX(timestamp) FROM audit_log \
	    WHERE action = 'unknown' GROUP BY http_method, path ORDER BY COUNT(*) DESC"
	@echo "Columns:"
	@echo "  http_method  HTTP method of the request (e.g. GET)"
	@echo "  path         requested URL path, which matches no API route (e.g. /.env)"
	@echo "  count        number of requests to this method + path"
	@echo "  min          timestamp of the first request"
	@echo "  max          timestamp of the last request (not a duration, see duration_ms per request)"
	@set -a && source .env && set +a && \
	echo "Rows older than $${AUDITLOG_RETENTION:-1} day(s) are deleted (AUDITLOG_RETENTION, default 1)," && \
	echo "so min and max lie within the last $${AUDITLOG_RETENTION:-1} day(s)."

# All columns except filedata (binary, up to 1 MiB).
postgres-areas: ## Show areas
	@set -a && source .env && set +a && \
	echo "🔍 Showing areas for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT id, area_id, area_name, regulation, competent_authority_id, filename, created_at, ended_at \
	    FROM area ORDER BY competent_authority_id, id"

# Counts current areas only (ended_at is empty), per functional competent authority ID,
# plus a total row. A new upload ends the previous version, see postgres-areas for all.
postgres-areas-count: ## Count current areas, in total and per competent authority
	@set -a && source .env && set +a && \
	echo "🔍 Counting current areas for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT CASE WHEN GROUPING(ca.competent_authority_id) = 1 THEN '(total)' ELSE ca.competent_authority_id END \
	    AS competent_authority_id, c.competent_authority_name, COUNT(*) AS areas \
	    FROM area a JOIN competent_authority ca ON ca.id = a.competent_authority_id \
	    LEFT JOIN competent_authority c ON c.competent_authority_id = ca.competent_authority_id AND c.ended_at IS NULL \
	    WHERE a.ended_at IS NULL \
	    GROUP BY ROLLUP ((ca.competent_authority_id, c.competent_authority_name)) \
	    ORDER BY GROUPING(ca.competent_authority_id), areas DESC"
	@echo "Columns:"
	@echo "  competent_authority_id    functional ID of the competent authority, (total) for all"
	@echo "  competent_authority_name  name of the current competent authority version"
	@echo "  areas                     areas that are not ended (ended_at is empty)"

# All versions, ended_at marks a replaced version (e.g. after a name change).
postgres-platforms: ## Show platforms
	@set -a && source .env && set +a && \
	echo "🔍 Showing platforms for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT id, platform_id, platform_name, created_at, ended_at FROM platform ORDER BY platform_id, id"

# Key columns only (address and country_of_guests left out), newest first.
# N limits the rows, as the activity table grows large (default 100, N=ALL for all).
# PLATFORM_ID is the functional ID (platform.platform_id), it matches all platform versions.
# activity.platform_id holds the technical key (platform.id), shown as platform_pk.
# DATE limits the rows to those created on that day (Europe/Amsterdam), created_at is in UTC.
# Both values go into the SQL, so CHECK_ACTIVITIES_FILTER allows only a safe charset.
ACTIVITIES_DATE_FILTER = a.created_at >= '$(DATE)'::date::timestamp AT TIME ZONE 'Europe/Amsterdam' \
	AND a.created_at < ('$(DATE)'::date + 1)::timestamp AT TIME ZONE 'Europe/Amsterdam'
ACTIVITIES_WHERE = $(if $(PLATFORM_ID)$(DATE),WHERE $(if $(PLATFORM_ID),p.platform_id = '$(PLATFORM_ID)') \
	$(if $(and $(PLATFORM_ID),$(DATE)),AND) $(if $(DATE),$(ACTIVITIES_DATE_FILTER)))
ACTIVITIES_SCOPE = $(if $(PLATFORM_ID), for platform $(PLATFORM_ID))$(if $(DATE), created on $(DATE))
CHECK_ACTIVITIES_FILTER = @if ! [[ "$(PLATFORM_ID)" =~ ^([A-Za-z0-9._:-]{1,64})?$$ ]] || ! [[ "$(DATE)" =~ ^([0-9]{4}-[0-9]{2}-[0-9]{2})?$$ ]]; then \
	echo "❌ Usage: make $@ [PLATFORM_ID=<functional id>] [DATE=<yyyy-mm-dd>] (id: max 64 of A-Z a-z 0-9 . _ : -)"; exit 1; fi
postgres-activities: ## Show activities (N=<rows>|ALL, default 100, PLATFORM_ID=<functional id>, DATE=<yyyy-mm-dd>)
	$(CHECK_ACTIVITIES_FILTER)
	@if [ -n "$(N)" ] && ! [[ "$(N)" =~ ^([0-9]+|ALL)$$ ]]; then echo "❌ Usage: make postgres-activities N=<rows>|ALL"; exit 1; fi
	@set -a && source .env && set +a && \
	echo "🔍 Showing activities$(ACTIVITIES_SCOPE) for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT a.id, a.activity_id, a.activity_name, a.status, a.platform_id AS platform_pk, p.platform_id, \
	    a.area_id, a.registration_number, a.number_of_guests, a.temporal_start_date_time, a.temporal_end_date_time, \
	    a.created_at, a.ended_at \
	    FROM activity a JOIN platform p ON p.id = a.platform_id $(ACTIVITIES_WHERE) ORDER BY a.id DESC LIMIT $(or $(N),100)"

# Counts per functional platform ID (all platform versions together), plus a total row.
# Every delivery adds a row, an update ends the previous version (ended_at), so
# delivered counts all versions and current only the rows that are not ended.
# PLATFORM_ID and DATE limit the count, see postgres-activities.
postgres-activities-count: ## Count activities, in total and per platform (PLATFORM_ID=<functional id>, DATE=<yyyy-mm-dd>)
	$(CHECK_ACTIVITIES_FILTER)
	@set -a && source .env && set +a && \
	echo "🔍 Counting activities$(ACTIVITIES_SCOPE) for database $$POSTGRES_DB_NAME..." && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c \
	    "SELECT CASE WHEN GROUPING(p.platform_id) = 1 THEN '(total)' ELSE p.platform_id END AS platform_id, \
	    c.platform_name, COUNT(*) AS \"delivered (=incl all versions)\", \
	    COUNT(*) FILTER (WHERE a.ended_at IS NULL) AS \"current (=latest version only)\", \
	    COUNT(*) FILTER (WHERE a.ended_at IS NULL AND a.status = 'cancelled') AS current_cancelled \
	    FROM activity a JOIN platform p ON p.id = a.platform_id \
	    LEFT JOIN platform c ON c.platform_id = p.platform_id AND c.ended_at IS NULL $(ACTIVITIES_WHERE) \
	    GROUP BY ROLLUP ((p.platform_id, c.platform_name)) \
	    ORDER BY GROUPING(p.platform_id), COUNT(*) DESC"
	@echo "Columns:"
	@echo "  platform_id        functional ID of the platform, (total) for all platforms"
	@echo "  platform_name      name of the current platform version"
	@echo "  delivered          all activity rows, every version counts (with DATE: the rows sent that day)"
	@echo "  current            activity rows that are not ended (ended_at is empty), the latest version"
	@echo "  current_cancelled  current rows with status cancelled"

# Shows the versions of one activity, and per version the fields that changed, see postgres/diff-activity.sql.
# The ID goes into the SQL, so the check allows only the charset of activity.activity_id.
CHECK_ACTIVITY_ID = @if ! [[ "$(ACTIVITY_ID)" =~ ^[A-Za-z0-9-]{1,64}$$ ]]; then \
	echo "❌ Usage: make $@ ACTIVITY_ID=<functional id> (max 64 of A-Z a-z 0-9 -)"; exit 1; fi
postgres-activities-diff: ## Show differences between the versions of an activity (ACTIVITY_ID=<functional id>)
	$(CHECK_ACTIVITY_ID)
	@set -a && source .env && set +a && \
	echo "🔍 Comparing versions of activity $(ACTIVITY_ID) for database $$POSTGRES_DB_NAME..." && \
	docker exec -i sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME \
	    -v activity_id='$(ACTIVITY_ID)' < postgres/diff-activity.sql

# Deletes the activities of one platform that have a version created on DATE (Europe/Amsterdam),
# or all its activities when DATE is omitted, with all versions (also ended ones) and identities.
# See postgres/delete-activities.sql. Both values go into the SQL, so CHECK_DELETE_ACTIVITIES allows only a safe charset.
CHECK_DELETE_ACTIVITIES = @if ! [[ "$(PLATFORM_ID)" =~ ^[A-Za-z0-9._:-]{1,64}$$ ]] || ! [[ "$(DATE)" =~ ^([0-9]{4}-[0-9]{2}-[0-9]{2})?$$ ]]; then \
	echo "❌ Usage: make $@ PLATFORM_ID=<functional id> [DATE=<yyyy-mm-dd>]"; exit 1; fi
DELETE_ACTIVITIES_SCOPE = platform $(PLATFORM_ID), $(if $(DATE),created on $(DATE),ALL DATES)
PSQL_DELETE_ACTIVITIES = set -a && source .env && set +a && \
	docker exec -i sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME \
	    -v platform_id='$(PLATFORM_ID)' -v day='$(DATE)' -v commit=$(1) < postgres/delete-activities.sql
postgres-activities-delete-dry: ## Dry run of postgres-activities-delete, deletes nothing (PLATFORM_ID=<functional id> [DATE=<yyyy-mm-dd>])
	$(CHECK_DELETE_ACTIVITIES)
	@set -a && source .env && set +a && \
	$(CURDIR)/scripts/confirm.sh postgres-activities-delete-dry "dry run of delete activities" "Database=$$POSTGRES_DB_NAME" "Platform=$(PLATFORM_ID)" "Date=$(or $(DATE),ALL DATES)"
	@echo "🔍 Dry run: activities of $(DELETE_ACTIVITIES_SCOPE)..."
	@$(call PSQL_DELETE_ACTIVITIES,false)

# Shows the dry run first, then asks to type yes, as the delete cannot be undone.
postgres-activities-delete: ## Delete activities of a platform, created on a date (default all), with all versions (PLATFORM_ID=<functional id> [DATE=<yyyy-mm-dd>])
	$(CHECK_DELETE_ACTIVITIES)
	@set -a && source .env && set +a && \
	$(CURDIR)/scripts/confirm.sh postgres-activities-delete "delete activities" "Database=$$POSTGRES_DB_NAME" "Platform=$(PLATFORM_ID)" "Date=$(or $(DATE),ALL DATES)"
	@echo "🔍 Dry run: activities of $(DELETE_ACTIVITIES_SCOPE)..."
	@$(call PSQL_DELETE_ACTIVITIES,false)
	@read -p "⚠️  Delete these activities of $(DELETE_ACTIVITIES_SCOPE)? This cannot be undone. Type yes to continue: " answer; \
	if [ "$$answer" != "yes" ]; then echo "Aborted."; exit 1; fi
	@echo "🗑️ Deleting activities of $(DELETE_ACTIVITIES_SCOPE)..."
	@$(call PSQL_DELETE_ACTIVITIES,true)

postgres-count: ## Count rows in all tables
	@echo "🔍 Counting rows in all tables..."
	@set -a && source .env && set +a && \
	docker exec sdep-postgres psql -U $$POSTGRES_DB_USER -d $$POSTGRES_DB_NAME -c " \
	  SELECT \
	    (SELECT COUNT(*) FROM activity) AS activity, \
	    (SELECT COUNT(*) FROM activity_identity) AS activity_identity, \
	    (SELECT COUNT(*) FROM area) AS area, \
	    (SELECT COUNT(*) FROM area_identity) AS area_identity, \
	    (SELECT COUNT(*) FROM audit_log) AS audit_log, \
	    (SELECT COUNT(*) FROM competent_authority) AS competent_authority, \
	    (SELECT COUNT(*) FROM competent_authority_identity) AS competent_authority_identity, \
	    (SELECT COUNT(*) FROM listing) AS listing, \
	    (SELECT COUNT(*) FROM listing_identity) AS listing_identity, \
	    (SELECT COUNT(*) FROM platform) AS platform, \
	    (SELECT COUNT(*) FROM platform_identity) AS platform_identity;"

##@ Postgres (misc)

postgres-prep-areas: ## Generate static test-data (02-area-generated.sql, only invoke when shapefiles changed)
	@echo "🔄 Generating area SQL file with embedded shapefile data..."
	@./test-data/postgres-prep-area-sql.sh
	@echo "✅ Area SQL file generated!"

# Recovery target: a test run cleans up after itself, so this is for the exceptions -
# inspecting data kept by a "keep" run and wanting it gone now, or a run that was
# aborted (Ctrl-C, timeout) before its cleanup. Removes sdep-test-* rows only, so
# predefined test data survives; postgres-drop is the blunt alternative.
postgres-clean-testrun: ## Clean test-run data (sdep-test-* rows only; keeps predefined test data)
	@echo "🧹 Cleaning test-run data..."
	@set -a && source .env && set +a && \
	docker exec -i sdep-postgres psql -U $$POSTGRES_SUPER_USER -d $$POSTGRES_DB_NAME \
	  -v ON_ERROR_STOP=1 < postgres/clean-testrun.sql
	@echo "✅ Test-run data cleaned!"

##@ DBGate (optional)

dbgate-up: ## Start dbgate
	@DBGATE_PIDS=$$(pgrep -f "$(DBGATE_PROCESS_PATTERN)" || true); \
	if [ -n "$$DBGATE_PIDS" ]; then \
		echo "⚠️  DBGate is already running (PID(s): $$DBGATE_PIDS)."; \
		echo "   Use: make dbgate-status"; \
		echo "   Use: make dbgate-recreate"; \
		exit 1; \
	fi
	@set -a && source .env && set +a && \
	POSTGRES_STATUS=$$(docker inspect --format='{{.State.Health.Status}}' $$POSTGRES_CONTAINER_NAME 2>&1 | grep -v "^Error" || echo "not-running"); \
	if [ "$$POSTGRES_STATUS" != "healthy" ]; then \
		echo "⚠️  PostgreSQL container '$$POSTGRES_CONTAINER_NAME' is '$$POSTGRES_STATUS' (expected healthy)."; \
		echo "   Start it with: make postgres-up"; \
	fi; \
	echo "🚀 Starting DBGate..." && \
	echo "Use these PostgreSQL connections:" && \
	echo "" && \
	echo "SDEP app database:" && \
	printf "  %-12s %s\n" "Host:" "localhost" && \
	printf "  %-12s %s\n" "Port:" "$$POSTGRES_PORT" && \
	printf "  %-12s %s\n" "Database:" "$$POSTGRES_DB_NAME" && \
	printf "  %-12s %s\n" "User:" "$$POSTGRES_DB_USER" && \
	printf "  %-12s %s\n" "Password:" "$$POSTGRES_DB_PASSWORD" && \
	printf "  %-12s %s\n" "URL (opt):" "postgresql://$$POSTGRES_DB_USER:$$POSTGRES_DB_PASSWORD@localhost:$$POSTGRES_PORT/$$POSTGRES_DB_NAME" && \
	echo "" && \
	echo "Keycloak database:" && \
	printf "  %-12s %s\n" "Host:" "localhost" && \
	printf "  %-12s %s\n" "Port:" "$$POSTGRES_PORT" && \
	printf "  %-12s %s\n" "Database:" "keycloak" && \
	printf "  %-12s %s\n" "User:" "$$KC_DB_USERNAME" && \
	printf "  %-12s %s\n" "Password:" "$$KC_DB_PASSWORD" && \
	printf "  %-12s %s\n" "URL (opt):" "postgresql://$$KC_DB_USERNAME:$$KC_DB_PASSWORD@localhost:$$POSTGRES_PORT/keycloak" && \
	echo "" && \
	echo "Tip: save 2 DBGate connections (local-sdep + local-keycloak)." && \
	echo "Then click the target DB node (sdep-data or keycloak) and Refresh."
	@set -a && source .env && set +a && nohup dbgate "postgresql://$$POSTGRES_DB_USER:$$POSTGRES_DB_PASSWORD@localhost:$$POSTGRES_PORT/$$POSTGRES_DB_NAME" >/tmp/dbgate.log 2>&1 & echo $$! > "$(DBGATE_PID_FILE)"
	@echo "✅ DBGate started in background (logs: /tmp/dbgate.log)"
	@echo "🌐 DBGate web UI: http://localhost:3000"

dbgate-down: ## Stop dbgate
	@PIDS=""; \
	if [ -f "$(DBGATE_PID_FILE)" ]; then \
		PID_FROM_FILE=$$(cat "$(DBGATE_PID_FILE)" 2>/dev/null || true); \
		if [ -n "$$PID_FROM_FILE" ] && kill -0 "$$PID_FROM_FILE" 2>/dev/null; then \
			PIDS="$$PID_FROM_FILE"; \
		fi; \
	fi; \
	if [ -z "$$PIDS" ]; then \
		PIDS=$$(pgrep -f "$(DBGATE_PROCESS_PATTERN)" || true); \
	fi; \
	if [ -n "$$PIDS" ]; then \
		echo "🛑 Stopping DBGate..."; \
		kill $$PIDS; \
		rm -f "$(DBGATE_PID_FILE)"; \
		echo "✅ DBGate stopped!"; \
	else \
		rm -f "$(DBGATE_PID_FILE)"; \
		echo "ℹ️  DBGate is not running"; \
	fi

dbgate-recreate: dbgate-down dbgate-up ## Stop and start dbgate again

dbgate-status: ## Show dbgate status and database connection details
	@set -a && source .env && set +a && \
	POSTGRES_STATUS=$$(docker inspect --format='{{.State.Health.Status}}' $$POSTGRES_CONTAINER_NAME 2>&1 | grep -v "^Error" || echo "not-running"); \
	DBGATE_PS=$$(pgrep -af "$(DBGATE_PROCESS_PATTERN)" || true); \
	PID_FILE_INFO="missing"; \
	if [ -f "$(DBGATE_PID_FILE)" ]; then PID_FILE_INFO=$$(cat "$(DBGATE_PID_FILE)" 2>/dev/null || echo "invalid"); fi; \
	echo "🔍 Postgres status"; \
	printf "  %-12s %s\n" "Postgres:" "$$POSTGRES_STATUS"; \
	echo ""; \
	echo "🔍 DBGate status (optional)"; \
	printf "  %-16s %s\n" "DBGate pid file:" "$$PID_FILE_INFO"; \
	if [ -n "$$DBGATE_PS" ]; then \
		printf "  %-16s %s\n" "DBGate:" "running"; \
		echo "  Processes:"; \
		echo "$$DBGATE_PS"; \
	else \
		printf "  %-16s %s\n" "DBGate:" "stopped"; \
	fi; \
	printf "  %-16s %s\n" "DBGate UI:" "http://localhost:3000"; \
	printf "  %-16s %s\n" "Postgres SDEP:" "postgresql://$$POSTGRES_DB_USER:$$POSTGRES_DB_PASSWORD@localhost:$$POSTGRES_PORT/$$POSTGRES_DB_NAME"; \
	printf "  %-16s %s\n" "Postgres KC:" "postgresql://$$KC_DB_USERNAME:$$KC_DB_PASSWORD@localhost:$$POSTGRES_PORT/keycloak"

##@ Keycloak

keycloak-up: postgres-up ## Start keycloak + generate machine clients + configure
	@echo "🚀 Starting Keycloak..."
	# --build: rebuild when keycloak/Dockerfile changed; a cache hit otherwise (<1s)
	$(DOCKER_COMPOSE) up -d --build keycloak
	@echo "✅ Keycloak started!"
	@echo "🔄 Configuring Keycloak..."
	@$(MAKE) --no-print-directory keycloak-configure
	@echo "✅ Keycloak configured!"

keycloak-down: ## Stop and remove keycloak (including volumes)
	@echo "🛑 Stopping and removing Keycloak (including volumes)..."
	$(DOCKER_COMPOSE) stop keycloak
	$(DOCKER_COMPOSE) rm -f -v keycloak
	@echo "✅ Keycloak stopped, removed, and volumes cleaned!"

.keycloak-wait: ## Wait until keycloak allows to authenticate
	@./keycloak/wait.sh
	@set -a && source .env && set +a && echo "✅ Keycloak ready at $$KC_BASE_URL"

.keycloak-realm: .keycloak-wait ## Create realm
	@set -a && source .env && set +a && ./keycloak/add-realm.sh

.keycloak-admin: .keycloak-realm ## Create (CI/CD) admin account in realm
	@mkdir -p ./tmp
	@set -a && source .env && set +a && \
	KC_APP_REALM_ADMIN_SECRET=$$(bash keycloak/add-realm-admin.sh | grep "Client Secret:" | cut -d' ' -f3) && \
	echo "$$KC_APP_REALM_ADMIN_SECRET" > ./tmp/KC_APP_REALM_ADMIN_SECRET.txt

.keycloak-roles: .keycloak-admin ## Create roles in realm (keycloak/roles.yaml)
	@set -a && source .env && set +a && \
	export KC_APP_REALM_ADMIN_SECRET=$$(cat ./tmp/KC_APP_REALM_ADMIN_SECRET.txt) && \
	./keycloak/add-realm-roles.sh

keycloak-generate-machine-clients: ## Generate machine clients (from keycloak/machine-clients.yaml, adding client-signed JWT key pairs for CA, STR, STA, LSA, LMA, AMA)
	@uv run --script scripts/generate-keycloak-machine-clients.py \
		--output-dir "$(KEYCLOAK_JWT_CLIENT_DIR)" \
		--static-clients-file keycloak/machine-clients.yaml \
		--extended-clients-file "$(MACHINE_CLIENTS_EXTENDED_YAML)"

keycloak-configure: .keycloak-roles keycloak-generate-machine-clients ## Configure keycloak (realm, roles, machine clients)
	@set -a && source .env && set +a && \
	export KC_APP_REALM_ADMIN_SECRET=$$(cat ./tmp/KC_APP_REALM_ADMIN_SECRET.txt) && \
	export KC_APP_REALM_MACHINE_CLIENT_YAML="$(MACHINE_CLIENTS_EXTENDED_YAML)" && \
	echo "Machine client configuration: $$KC_APP_REALM_MACHINE_CLIENT_YAML" && \
	./keycloak/add-realm-machine-clients.sh

# CLIENT_ID has no default on purpose: the generator creates one client per role,
# so the client to inspect is always an explicit choice. KC_ENV defaults to
# "local" via .env; re-exporting it after sourcing .env lets an explicit
# "make <target> KC_ENV=tst" win over that default.
keycloak-show-client-public-key: ## Show client-signed JWT public key (retrieve from keycloak)
	@if [ -z "$(CLIENT_ID)" ]; then \
		echo "❌ Error: CLIENT_ID is not set"; \
		echo "   Example: make keycloak-show-client-public-key CLIENT_ID=sdep-test-str.jwt"; \
		exit 1; \
	fi
	@set -a && source .env && set +a && \
	export KC_ENV="$(KC_ENV)" && \
	export KC_APP_REALM_ADMIN_SECRET=$$(cat ./tmp/KC_APP_REALM_ADMIN_SECRET.txt) && \
	uv run scripts/show-keycloak-client-jwks.py --client-id "$(CLIENT_ID)"

keycloak-match-client-public-keys: ## Match client public keys to private keys (client-signed JWT test-clients)
	@echo "🔍 Matching client public keys to private keys..."
	@if ! ls $(KEYCLOAK_JWT_CLIENT_DIR)/*.public.yaml >/dev/null 2>&1; then \
		echo "❌ Error: no client-signed JWT clients in $(KEYCLOAK_JWT_CLIENT_DIR)"; \
		echo "   ℹ️ Hint: run 'make keycloak-generate-machine-clients' first"; \
		exit 1; \
	fi
	@set -a && source .env && set +a && \
	export KC_ENV="$(KC_ENV)" && \
	export KC_APP_REALM_ADMIN_SECRET=$$(cat ./tmp/KC_APP_REALM_ADMIN_SECRET.txt) && \
	for public_yaml in $(KEYCLOAK_JWT_CLIENT_DIR)/*.public.yaml; do \
		client_id=$$(basename "$$public_yaml" .public.yaml); \
		echo ""; \
		echo "=== $$client_id ==="; \
		uv run scripts/show-keycloak-client-jwks.py --client-id "$$client_id" && \
		uv run scripts/validate-client-key-pair.py \
			--clients-file "$(MACHINE_CLIENTS_EXTENDED_YAML)" \
			--client-id "$$client_id" \
			--key-file "$(KEYCLOAK_JWT_CLIENT_DIR)/$$client_id.private.pem" \
			--kid "$$client_id" || exit 1; \
	done
	@echo ""
	@echo "✅ Client public keys matched to private keys!"

.get-client-credentials: ## Retrieve client credentials from Keycloak
	@set -a && source .env && set +a && \
	export KC_APP_REALM_ADMIN_SECRET=$$(cat ./tmp/KC_APP_REALM_ADMIN_SECRET.txt) && \
	source ./keycloak/get-client-secret.sh && \
	CA1_CLIENT_ID=sdep-test-ca.01 && KC_APP_REALM_CLIENT_ID=$$CA1_CLIENT_ID && get_client_secret && CA1_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	CA2_CLIENT_ID=sdep-test-ca.02 && KC_APP_REALM_CLIENT_ID=$$CA2_CLIENT_ID && get_client_secret && CA2_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	STR_CLIENT_ID=sdep-test-str.01 && KC_APP_REALM_CLIENT_ID=$$STR_CLIENT_ID && get_client_secret && STR_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	STR2_CLIENT_ID=sdep-test-str.02 && KC_APP_REALM_CLIENT_ID=$$STR2_CLIENT_ID && get_client_secret && STR2_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	STA_CLIENT_ID=sdep-test-sta.01 && KC_APP_REALM_CLIENT_ID=$$STA_CLIENT_ID && get_client_secret && STA_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	LSA_CLIENT_ID=sdep-test-lsa.01 && KC_APP_REALM_CLIENT_ID=$$LSA_CLIENT_ID && get_client_secret && LSA_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	LMA_CLIENT_ID=sdep-test-lma.01 && KC_APP_REALM_CLIENT_ID=$$LMA_CLIENT_ID && get_client_secret && LMA_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	AMA_CLIENT_ID=sdep-test-ama.01 && KC_APP_REALM_CLIENT_ID=$$AMA_CLIENT_ID && get_client_secret && AMA_CLIENT_SECRET=$$KC_APP_REALM_CLIENT_SECRET && \
	echo "export CA1_CLIENT_ID=$$CA1_CLIENT_ID" > ./tmp/.credentials && \
	echo "export CA1_CLIENT_SECRET=$$CA1_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export CA2_CLIENT_ID=$$CA2_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export CA2_CLIENT_SECRET=$$CA2_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export STR_CLIENT_ID=$$STR_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export STR_CLIENT_SECRET=$$STR_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export STR2_CLIENT_ID=$$STR2_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export STR2_CLIENT_SECRET=$$STR2_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export STA_CLIENT_ID=$$STA_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export STA_CLIENT_SECRET=$$STA_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export LSA_CLIENT_ID=$$LSA_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export LSA_CLIENT_SECRET=$$LSA_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export LMA_CLIENT_ID=$$LMA_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export LMA_CLIENT_SECRET=$$LMA_CLIENT_SECRET" >> ./tmp/.credentials && \
	echo "export AMA_CLIENT_ID=$$AMA_CLIENT_ID" >> ./tmp/.credentials && \
	echo "export AMA_CLIENT_SECRET=$$AMA_CLIENT_SECRET" >> ./tmp/.credentials

##@ App

backend-up: .build .clean-stale ## Start backend (hot reload) + database migration
	@echo "🚀 Starting backend..."
	$(DOCKER_COMPOSE) up -d backend
	@echo "✅ Backend started!"
	@echo "ℹ️  Run 'make urls' to explore URLs"

backend-down: ## Stop and remove backend (including volumes)
	@echo "🛑 Stopping and removing backend (including volumes)..."
	$(DOCKER_COMPOSE) stop backend
	$(DOCKER_COMPOSE) rm -f -v backend
	@echo "✅ Backend stopped, removed, and volumes cleaned!"

backend-recreate: backend-down backend-up ## Stop, remove and start backend again

##@ Fullstack

up: .build .clean-stale ## Start postgres + keycloak + backend (hot reload) + load testdata
	@echo "🚀 Starting fullstack..."
	$(DOCKER_COMPOSE) up -d
	@echo "✅ Fullstack started!"

	@echo "🔄 Configuring Keycloak..."
	@$(MAKE) --no-print-directory keycloak-configure
	@echo "✅ Keycloak configured!"

	@echo "🔄 Initializing database..."
	@$(MAKE) --no-print-directory .drop-database .migrate-database .load-test-data
	@echo "✅ Database initialized!"

	@$(MAKE) --no-print-directory status
	@$(MAKE) --no-print-directory urls

down: ## Stop and remove (including volumes)
	@echo "🛑 Stopping and removing fullstack (including volumes)..."
	$(DOCKER_COMPOSE) down -v # Includes volume deletion
	@echo "✅ Fullstack stopped and removed!"

recreate: down up ## Stop, remove and start again (fresh containers and volumes)

status: ## Show status
	@echo ""
	@echo "🔍 Containers:"
	@$(DOCKER_COMPOSE) ps
	@echo ""

urls: ## Show URLs
	@echo "🔍 Use these URLs when containers are running:"
	@set -a && source .env && set +a && \
	printf "  %-42s %s\n" "Backend API docs (version independent):" "$$BACKEND_BASE_URL/api/docs" && \
	printf "  %-42s %s\n" "Backend API docs (auth):" "$$BACKEND_BASE_URL/api/auth/v1/docs" && \
	printf "  %-42s %s\n" "Backend API docs (ca v1, v2):" "$$BACKEND_BASE_URL/api/ca/v1/docs $$BACKEND_BASE_URL/api/ca/v2/docs" && \
	printf "  %-42s %s\n" "Backend API docs (str v1, v2):" "$$BACKEND_BASE_URL/api/str/v1/docs $$BACKEND_BASE_URL/api/str/v2/docs" && \
	printf "  %-42s %s\n" "Backend API docs (lsa v2):" "$$BACKEND_BASE_URL/api/lsa/v2/docs" && \
	printf "  %-42s %s\n" "Backend API docs (lma v2):" "$$BACKEND_BASE_URL/api/lma/v2/docs" && \
	printf "  %-42s %s\n" "Backend API docs (ama v1):" "$$BACKEND_BASE_URL/api/ama/v1/docs" && \
	printf "  %-42s %s\n" "Backend API docs (sta v1, v2):" "$$BACKEND_BASE_URL/api/sta/v1/docs $$BACKEND_BASE_URL/api/sta/v2/docs" && \
	printf "  %-42s %s\n" "Backend health:" "$$BACKEND_BASE_URL/api/health" && \
	printf "  %-42s %s\n" "Keycloak:" "$$KC_BASE_URL/admin"
	@echo ""

# Test data and idempotency. A plain test run cleans up after itself, so it is
# idempotent: everything it creates is named sdep-test-* (perf activities are
# sdep-test-perf-*) and postgres/clean-testrun.sql removes it afterwards. The "keep"
# variants are marked "not idempotent" because both leave their rows behind, so
# repeated keep-runs add up; the next run WITHOUT "keep" pre-cleans them.
#
# No keep variant survives beyond that next run, and none can: the perf fixtures hang
# off the sdep-test-ca.01 competent authority and the sdep-test-str.01 platform, and
# clean-testrun.sql deletes those accounts themselves. The foreign keys then take
# everything they own with them, whatever the rows are named. Use KEEP_TEST_DATA=true
# to inspect a run's data before the next test run, not as long-term storage.
#
# The correctness SLI does not depend on this: it samples during the run and verifies
# in the same run's summary hook (tests/performance/locustfile.py).
# See docs/PERFORMANCE_TESTS.md for the cleanup query itself.

##@ API

# Client-signed JWT login for a test client of the local stack, step by step as a real client
# does (docs/GET_STARTED_CLIENT_SIGNED_JWT.md, steps 4-7). The script matches the private key
# in KEYCLOAK_JWT_CLIENT_DIR to the public key in the YAML. Override with CLIENT_NAME=...
CLIENT_NAME ?= Test STR-JWT

# A fresh tmp/ has no test clients. keycloak-configure generates them and registers their
# public keys: generating alone gives keys that Keycloak does not know.
.authenticate: ## Run one step of scripts/authenticate.py (STEP=...)
	@if [ ! -f "$(MACHINE_CLIENTS_EXTENDED_YAML)" ]; then \
		echo "ℹ️  No test clients yet ($(MACHINE_CLIENTS_EXTENDED_YAML) is missing)."; \
		echo "   First running keycloak-configure, in order to generate the test clients with"; \
		echo "   their key pairs, and to register the public keys in Keycloak (must be running)."; \
		read -r -p "   Press Enter to continue, Ctrl+C to cancel: " _ || { echo; echo "❌ Cancelled: run 'make keycloak-configure' first"; exit 1; }; \
		$(MAKE) --no-print-directory keycloak-configure; \
	fi
	@set -a && source .env && set +a && \
	export SDEP_BASE_URL="$$BACKEND_BASE_URL" && \
	export SDEP_TOKEN_URL="$${BACKEND_BASE_URL%/}/api/auth/v1/token" && \
	export CLIENT_SIGNED_JWT_AUDIENCE="$${BACKEND_KC_BASE_URL%/}/realms/sdep/protocol/openid-connect/token" && \
	CLIENT_NAME="$(CLIENT_NAME)" uv run --script scripts/authenticate.py $(STEP) \
		--clients-file "$(MACHINE_CLIENTS_EXTENDED_YAML)" --key-dir "$(KEYCLOAK_JWT_CLIENT_DIR)" --env-label local

client-signed-jwt: ## Create a client-signed JWT (asks client name, default Test STR-JWT) into tmp/
	@$(MAKE) --no-print-directory .authenticate STEP=client-signed-jwt

bearer: ## Get a bearer at /token with a client-signed JWT (new one when needed) into tmp/
	@$(MAKE) --no-print-directory .authenticate STEP=bearer

ping: ## Call the authenticated ping with the bearer (new one when needed)
	@$(MAKE) --no-print-directory .authenticate STEP=ping

##@ Test (fullstack, integration)

.is-up: ## Check if services are running
	@echo "🔍 Checking if services are up..." && \
	set -a && source .env && set +a && \
	POSTGRES_STATUS=$$(docker inspect --format='{{.State.Health.Status}}' $$POSTGRES_CONTAINER_NAME 2>&1 | grep -v "^Error" || echo "not-running"); \
	KC_STATUS=$$(docker inspect --format='{{.State.Status}}' $$KC_CONTAINER_NAME 2>&1 | grep -v "^Error" || echo "not-running"); \
	BACKEND_STATUS=$$(docker inspect --format='{{.State.Health.Status}}' $$BACKEND_CONTAINER_NAME 2>&1 | grep -v "^Error" || echo "not-running"); \
	ALL_UP=true; \
	echo ""; \
	printf "  %-15s %s\n" "Postgres:" "$$POSTGRES_STATUS"; \
	if [ "$$POSTGRES_STATUS" != "healthy" ]; then ALL_UP=false; fi; \
	printf "  %-15s %s\n" "Keycloak:" "$$KC_STATUS"; \
	if [ "$$KC_STATUS" != "running" ]; then ALL_UP=false; fi; \
	printf "  %-15s %s\n" "Backend:" "$$BACKEND_STATUS"; \
	if [ "$$BACKEND_STATUS" != "healthy" ]; then ALL_UP=false; fi; \
	echo ""; \
	if [ "$$ALL_UP" = "true" ]; then \
		echo "✅ All services are up and healthy!"; \
		exit 0; \
	else \
		echo "❌ Some services are not healthy!"; \
		echo ""; \
		echo "Please start all services first with:"; \
		echo "  make up"; \
		echo ""; \
		exit 1; \
	fi

.ensure-up: ## Start the stack only if it is not already running and healthy
	@$(MAKE) --no-print-directory .is-up >/dev/null 2>&1 || $(MAKE) --no-print-directory up

# The test-<suite> targets run one suite of tests/suites.txt (DEV column), see scripts/run-suite.sh.
test-smoke: .ensure-up ## Test smoke (audit-excluded, no auth needed; no test data created)
	@set -a && source ./.env && set +a && \
	scripts/run-suite.sh smoke

# Quiet: one 📋 line per suite as it finishes (see run_suite in scripts/run-tests.sh), then the summary.
test-full: .ensure-up ## Test fullstack (quiet)
	@set -a && source ./.env && set +a && \
	set -o pipefail && \
	$(MAKE) --no-print-directory test-full-verbose 2>&1 | sed -un '/^📋 /p; /^══ TEST RESULTS/,$$p'

test-full-keep: .ensure-up .get-client-credentials ## Test fullstack (quiet, keep generated test-data; not idempotent, adds up until a test run without "keep", or until postgres-clean-testrun)
	@set -a && source ./.env && set +a && \
	set -o pipefail && \
	KEEP_TEST_DATA=true $(CURDIR)/scripts/run-tests.sh 2>&1 | sed -un '/^📋 /p; /^══ TEST RESULTS/,$$p'

test-full-verbose: .ensure-up .get-client-credentials ## Test fullstack (verbose)
	@$(CURDIR)/scripts/run-tests.sh

# Every runner reads tests/suites.txt, so a test that is missing there never runs.
test-suites: ## Test that tests/suites.txt lists every test and is well-formed (offline)
	@echo "🧪 Checking tests/suites.txt..."
	@uv run --script tests/test_suites.py

test-ca: .ensure-up .get-client-credentials # Helper - Test only CA endpoints
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh ca

test-str: .ensure-up .get-client-credentials # Helper - Test only STR endpoints
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh str

test-sta: .ensure-up .get-client-credentials # Helper - Test only STA endpoints
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh sta

test-lsa: .ensure-up .get-client-credentials # Helper - Test only LSA endpoints (incl. the listing lifecycle)
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh lsa

test-lma: .ensure-up .get-client-credentials # Helper - Test only LMA endpoints
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh lma

test-ama: .ensure-up .get-client-credentials # Helper - Test only AMA endpoints
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh ama

test-tenant: .ensure-up .get-client-credentials # Helper - Test only tenant isolation (two CAs, two platforms, role per API)
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh tenant

# test_auth_client_jwt is not in a suite: it provisions its own client-jwt clients here.
test-security: .ensure-up .get-client-credentials # Helper - Test only security (headers, unauthorized, credentials)
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh security && \
	echo "Testing client-signed-JWT credentials..." && \
	JWT_PROVISION_CLIENTS=true uv run --script tests/test_auth_client_jwt.py && \
	echo "✅ Security tested!"

##@ Test (migrations)

.postgres-up-unless-ci: ## Start postgres, unless running in CI (which provides it as a service)
	@if [ -z "$$CI" ]; then \
		$(MAKE) --no-print-directory postgres-up; \
	fi

# The last step runs the backend tests that need PostgreSQL row locks; `make test`
# (SQLite) skips them. The backend conftest.py creates and drops <db>_pytest itself, as
# the superuser when set (locally the app user may not create databases; CI has none).
test-migrations: export POSTGRES_SUPER_USER := $(POSTGRES_SUPER_USER)
test-migrations: export POSTGRES_SUPER_PASSWORD := $(POSTGRES_SUPER_PASSWORD)
test-migrations: .postgres-up-unless-ci ## Test alembic migrations in postgresql, plus the backend tests that need postgresql
	@echo "🧪 Running migration tests..."
	@cd backend && uv run python scripts/wait_for_postgres.py
	@$(MAKE) -C backend --no-print-directory upgrade
	@cd backend && PYTHONPATH=. uv run python scripts/check_db_matches_models.py
	@uv run --script tests/test_postgres_check_constraints.py
	@cd backend && DATABASE_URL="$$(uv run python -c 'import os; from sqlalchemy import URL; e = os.environ; print(URL.create("postgresql+asyncpg", username=e.get("POSTGRES_SUPER_USER") or e["POSTGRES_DB_USER"], password=e.get("POSTGRES_SUPER_PASSWORD") or e["POSTGRES_DB_PASSWORD"], host=e.get("POSTGRES_HOST") or "localhost", port=int(e.get("POSTGRES_PORT") or 5432), database=e["POSTGRES_DB_NAME"] + "_pytest").render_as_string(hide_password=False))')" \
	  uv run pytest -q -n 0 tests/services/test_concurrent_rename.py
	@echo "✅ Migration tests completed!"

##@ Test (performance)

PERF_ACTIVITIES_TARGET ?= 5000
PERF_MAX_DURATION_SECONDS ?= 300
PERF_BATCH_SIZE ?= 1000
PERF_USERS ?= 10
PERF_RAMP_UP ?= 1
KEEP_TEST_DATA ?= false
PERF_STOP_ON_TARGET ?= true
PERF_AUTO_CONFIRM ?= false

PERF_ENV = PERF_ACTIVITIES_TARGET=$(PERF_ACTIVITIES_TARGET) \
           PERF_USERS=$(PERF_USERS) \
           PERF_RAMP_UP=$(PERF_RAMP_UP) \
           PERF_MAX_DURATION_SECONDS=$(PERF_MAX_DURATION_SECONDS) \
           PERF_BATCH_SIZE=$(PERF_BATCH_SIZE) \
           KEEP_TEST_DATA=$(KEEP_TEST_DATA) \
           PERF_STOP_ON_TARGET=$(PERF_STOP_ON_TARGET) \
           PERF_AUTO_CONFIRM=$(PERF_AUTO_CONFIRM)

test-perf: .ensure-up .get-client-credentials ## Test performance (STR activities)
	@$(PERF_ENV) $(CURDIR)/scripts/run-tests-perf.sh
	@$(MAKE) --no-print-directory postgres-count

test-perf-keep: .ensure-up .get-client-credentials ## Same as test-perf, keep generated test-data (not idempotent, adds up until a test run without "keep", or until postgres-clean-testrun)
	@$(PERF_ENV) KEEP_TEST_DATA=true $(CURDIR)/scripts/run-tests-perf.sh
	@$(MAKE) --no-print-directory postgres-count

test-perf-verbose: .ensure-up .get-client-credentials ## Same as test-perf, with periodic Locust stats
	@$(PERF_ENV) PERF_VERBOSE=true $(CURDIR)/scripts/run-tests-perf.sh

##@ Test (security)

# No .ensure-up here on purpose: the malware test talks directly to ClamAV (not the
# backend API), so it only needs its own clamav container, started below (idempotent
# if `make up` already started it). Bringing up the full stack would run a compose
# build/up that fails where there is no compose stack — this keeps test-malware able
# to run standalone in a CI/CD environment (which provides ClamAV as a service).
test-malware: ## Test malware
	@echo "🧪 Running malware scanning tests..."
	@if [ -z "$$CI" ]; then \
		$(DOCKER_COMPOSE) up -d clamav; \
		CLAMAV_CONTAINER_ID="$$($(DOCKER_COMPOSE) ps -q clamav)"; \
		CLAMAV_HEALTH="$$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}unknown{{end}}' "$$CLAMAV_CONTAINER_ID")"; \
		if [ "$$CLAMAV_HEALTH" = "unhealthy" ]; then \
			echo "❌ ClamAV container is unhealthy; malware scan tests cannot run."; \
			echo ""; \
			echo "Docker healthcheck output:"; \
			docker inspect --format '{{range .State.Health.Log}}{{println .Output}}{{end}}' "$$CLAMAV_CONTAINER_ID"; \
			echo "Recent ClamAV logs:"; \
			$(DOCKER_COMPOSE) logs --tail=40 clamav; \
			exit 1; \
		fi; \
	fi
	uv run --script tests/malware/test_malware_scan.py
	@echo "✅ Malware scanning tests completed!"

test-upload: .ensure-up .get-client-credentials ## Test malware scan through the API (uploads a clean file and a test virus)
	@set -a && source ./.env && source ./tmp/.credentials && set +a && \
	scripts/run-suite.sh upload

test-cve: export DOCKER_DEFAULT_PLATFORM := linux/amd64
# Scan a throwaway tag (local/sdep-backend:trivy-scan) instead of the dev image.
# The fresh --no-cache build below otherwise replaces local/sdep-backend:latest,
# which would make the next `make up` needlessly recreate the backend container.
test-cve: export BACKEND_IMAGE_VERSION := trivy-scan
test-cve: ## Test the CVE allowlist by really scanning the SDEP backend image (fails on failure > fix or explain in docs/CVE_EXPLAINS.md, your own allowlist, not published)
	@echo "🔒 Scanning backend image for CVEs..."
	@echo ""
	@# Always build fresh (--pull --no-cache) so apt-get upgrade fetches current
	@# Debian security patches; a cached layer would mask already-fixed CVEs.
	@$(DOCKER_COMPOSE) build --pull --no-cache backend
	@mkdir -p tmp/trivy-scan
	@docker save "$(BACKEND_IMAGE_NAME):$(if $(BACKEND_IMAGE_VERSION),$(BACKEND_IMAGE_VERSION),latest)" -o tmp/trivy-scan/backend-image.tar
	@# Stage 1 - scan in the Trivy image (writes tmp/trivy-scan/trivy-results.json).
	@# Pass host UID/GID so the container restores ownership of its report.
	@$(DOCKER_COMPOSE) run --rm \
		-e TRIVY_INPUT=tmp/trivy-scan/backend-image.tar \
		-e HOST_UID=$$(id -u) -e HOST_GID=$$(id -g) \
		run-trivy-scan
	@# Stage 2 - reconcile the report against the allowlist (plain Python, on the host).
	@uv run --script scripts/check_cve_allowlist.py tmp/trivy-scan/trivy-results.json
	@echo ""
	@echo "✅ CVE scan completed!"

# Smoketest for scripts/check_cve_allowlist.py itself, plus an offline plausible-year sanity
# check for CVE ids. Feeds the script fake scan reports, so it runs without Docker or an image.
test-cve-offline: ## Test the CVE allowlist script with fake reports, check CVE ids in the docs
	@echo "🧪 Testing the CVE allowlist script with fake reports (no image scan)..."
	@uv run --script tests/test_cve_ids.py
	@uv run --script tests/test_trivy_allowlist.py
	@echo "✅ CVE allowlist script tests completed!"

##@ Test (all)

test: ## Test fullstack + migrations + performance + security (malware)
	@echo "🧪 Running: test-full + test-migrations + test-perf + test-malware"
	@echo ""
	@$(MAKE) --no-print-directory test-full
	@$(MAKE) --no-print-directory test-migrations
	@$(MAKE) --no-print-directory test-perf PERF_AUTO_CONFIRM=true
	@$(MAKE) --no-print-directory test-malware
	@echo ""
	@echo "✅ Completed"
	@echo ""
	@$(MAKE) --no-print-directory postgres-count

test-keep: ## Test fullstack + migrations + performance + security (malware); keep generated test-data (not idempotent, similar to test-full-keep and test-perf-keep)
	@echo "🧪 Running (keep test-data): test-full-keep + test-migrations + test-perf-keep + test-malware"
	@echo ""
	@$(MAKE) --no-print-directory test-full-keep
	@$(MAKE) --no-print-directory test-migrations
	@$(MAKE) --no-print-directory test-perf-keep PERF_AUTO_CONFIRM=true
	@$(MAKE) --no-print-directory test-malware
	@echo ""
	@echo "✅ Completed (test-data kept)"
	@echo ""
	@$(MAKE) --no-print-directory postgres-count

##@ Markdown

# Three tools do the work, each from its own ecosystem:
#   - markdownlint-cli2 (Node)  checks the house rules; run on demand via npx
#   - mdformat (Python)         rewrites the file; run on demand via uvx, with
#                               mdformat-gfm for table alignment, mdformat-frontmatter
#                               to leave YAML front matter ("---" block at the top of a
#                               file) untouched, and the
#                               local mdformat-house plugin for thematic breaks as "---"
#   - format_tree_visualizations.py (Python, in the repo) aligns the `# comment`
#                               column in directory-tree code blocks (--check to lint)
# The first two are not vendored or installed into the repo: npx and uvx fetch the pinned
# versions below on first use and cache them. All shared config lives under docs/markdown-tooling/:
#   - .markdownlint-cli2.jsonc : markdownlint config (loaded via --config)
#   - markdownlint-rules/      : custom .cjs house rules
#   - mdformat/                : local mdformat plugin (thematic breaks as "---")
#   - format_tree_visualizations.py : tree comment alignment
# Both are ordinary processes, so `make md-lint` works locally and could equally run as a
# CI/CD pipeline gate: it only needs Node/npm and Python/uv on PATH (a toolbox image with
# both is enough) and, unlike the container-based checks, no Docker daemon or service.
MARKDOWN_TOOLING := docs/markdown-tooling
MARKDOWNLINT_VERSION := 0.18.1
MARKDOWNLINT := npx --yes markdownlint-cli2@$(MARKDOWNLINT_VERSION) --config $(MARKDOWN_TOOLING)/.markdownlint-cli2.jsonc
MARKDOWNLINT_FIX := $(MARKDOWNLINT) --fix
MDFORMAT := uvx --from mdformat==1.0.0 --with mdformat-gfm==1.0.0 --with mdformat-frontmatter==2.1.2 --with ./$(MARKDOWN_TOOLING)/mdformat mdformat --number
TREEFORMAT := python3 $(MARKDOWN_TOOLING)/format_tree_visualizations.py
# Every public *.md in the repo (scripts/public_files.sh: git-known, minus the private
# paths marked export-ignore in .gitattributes), minus the "ignores" of
# .markdownlint-cli2.jsonc (single source for both tools). "=" so the shell commands
# only run for the md-* targets.
MD_FILES = $(shell ./scripts/public_files.sh '*.md')
MDFORMAT_EXCLUDES = $(shell $(MARKDOWN_TOOLING)/mdformat-excludes.sh)

md-lint: ## Lint markdown
	@echo "🔍 Linting Markdown..."
	@$(MARKDOWNLINT) $(MD_FILES)
	@$(MDFORMAT) --check $(MDFORMAT_EXCLUDES) $(MD_FILES)
	@$(TREEFORMAT) --check $(MD_FILES)
	@echo "✅ Markdown lint passed!"

md-format: ## Format markdown
	@echo "📝 Formatting Markdown..."
	@$(MARKDOWNLINT_FIX) $(MD_FILES) || true
	@$(MDFORMAT) $(MDFORMAT_EXCLUDES) $(MD_FILES)
	@$(TREEFORMAT) $(MD_FILES)
	@echo "✅ Markdown formatted!"

# Scans the whole docs/ directory, not the public MD_FILES of md-lint: a dead link
# in a private document is just as broken. Shared with sdep-app's sibling repositories.
md-validate-links: ## Check that every relative Markdown link and heading anchor resolves
	@echo "🔍 Checking dead links..."
	@python3 scripts/check_dead_links.py --quiet docs README.md CHANGELOG.md
	@echo "✅ No dead links!"

##@ Spelling

# codespell (Python, run on demand via uvx like mdformat): common typos plus British English,
# Oxford spelling. For config, skipped files and accepted words, see .codespellrc.
# Checks every file git knows (private paths too), binary files are skipped.
# Fix with `codespell -w <file>`.
CODESPELL := uvx codespell@2.4.3

spell-check: ## Check spelling in src and doc (typos + British English, Oxford spelling)
	@echo "🔍 Checking spelling..."
	@git ls-files --cached --others --exclude-standard -z | xargs -0 $(CODESPELL)
	@echo "✅ Spelling check passed!"

##@ All

# Gate order, shared by all, ci-gate and dod: cheap and Docker-only steps first (markdown,
# backend test, CVE), the stack-bound suites last, so a failure that needs a docs or allowlist
# fix costs seconds, not the full cycle.
all: ## Markdown format/lint + spell-check + backend test + CVE offline + suites + CVE scan + migrations + fullstack + performance + malware
	@echo "🧪 Running: md-format + md-lint + spell-check + backend test + test-cve-offline + test-suites + test-cve + test-migrations + test-full + test-perf + test-malware"
	@echo ""
	@$(MAKE) --no-print-directory md-format
	@$(MAKE) --no-print-directory md-lint
	@$(MAKE) --no-print-directory spell-check
	@$(MAKE) -C backend --no-print-directory fix
	@$(MAKE) -C backend --no-print-directory test
	@$(MAKE) --no-print-directory test-cve-offline
	@$(MAKE) --no-print-directory test-suites
	@$(MAKE) --no-print-directory test-cve
	@$(MAKE) --no-print-directory test-migrations
	@$(MAKE) --no-print-directory test-full
	@$(MAKE) --no-print-directory test-perf PERF_AUTO_CONFIRM=true
	@$(MAKE) --no-print-directory test-malware
	@echo ""
	@echo "✅ Completed"

# Mirrors the required continuous integration checks on push
#   test:backend             -> make -C backend test (pytest + coverage)
#   test:database-migrations -> test-migrations
#   test:malware             -> test-malware
#   test:suites              -> test-suites
#   trivy:scan + trivy:gate  -> test-cve            (scan the image, then check the report against the allowlist)
#   markdown:lint            -> md-lint
#   spelling:check           -> spell-check
# Split by cost, not by pipeline shape: the image scan is the slow check and lives here, while
# the offline smoketest of the allowlist script lives in `make all`. The pipeline's
# test:cve-offline job therefore has no counterpart in this target - run `make all` (or
# `make test-cve-offline`) when touching scripts/check_cve_allowlist.py or the CVE documents.
# Note: CI does NOT run the fullstack (test-full) suite on push; that lives in `make all`/`make test`.
# test-perf is included here by choice, so a local run exercises the bulk path before pushing,
# even though the pipeline does not. Consider to keep this target in sync with continuous integration (pipeline) jobs.
ci-gate: ## Markdown        lint + spell-check + backend test               + suites + CVE scan + migrations             + performance + malware
	@echo "🧪 Running CI checks (mirrors pipeline gates): md-lint + spell-check + backend test + test-suites + test-cve + test-migrations + test-perf + test-malware"
	@echo ""
	@$(MAKE) --no-print-directory md-lint
	@$(MAKE) --no-print-directory spell-check
	@$(MAKE) -C backend --no-print-directory test
	@$(MAKE) --no-print-directory test-suites
	@$(MAKE) --no-print-directory test-cve
	@$(MAKE) --no-print-directory test-migrations
	@$(MAKE) --no-print-directory test-perf PERF_AUTO_CONFIRM=true
	@$(MAKE) --no-print-directory test-malware
	@echo ""
	@echo "✅ CI checks completed"

# Definition of Done = docs checks + API snapshots/diff + `all` (with the keep sequences):
#   docs checks -> forbidden references, dead links, architecture tree, docs consistency, test suites, changelog
#   API         -> api-snapshot-update + api-diff-update (before the backend test that freezes them)
#   all         -> as the `all` target, with the stack started and Keycloak provisioned before the
#                  suites, and the fullstack and performance suites each run clean, keep, keep, clean:
#                  a keep run must not break the next clean run, and a clean run must remove what two
#                  keep runs left
# One line per step on the terminal, full output in tmp/dod/<step>.log, stops at the first
# failure. The manual review items stay in the developer tooling (private, see .gitattributes).
dod: ## Docs checks (e.g. dead links, architecture tree) + API snapshots + API diffs + All/all (with fullstack and performance tests running a clean/keep/keep/clean sequence)
	@./scripts/run-dod.sh

# Resume after a failed dod: the cheap steps rerun, the stack-bound steps that passed are skipped
# (see scripts/run-dod.sh for the markers and the refusal when backend/ changed since).
dod-continue: ## Continue a failed dod from its failed step (cheap steps rerun, passed stack-bound steps are skipped)
	@DOD_CONTINUE=1 ./scripts/run-dod.sh

##@ Logs

postgres-logs: ## Show postgres logs
	$(DOCKER_COMPOSE) logs -f postgres

keycloak-logs: ## Show keycloak logs
	$(DOCKER_COMPOSE) logs -f keycloak

backend-logs: ## Show backend logs
	$(DOCKER_COMPOSE) logs -f backend

dbgate-logs: ## Show dbgate logs (optional)
	@touch /tmp/dbgate.log
	@echo "📜 Tailing /tmp/dbgate.log (Ctrl+C to stop)"
	@tail -f /tmp/dbgate.log

fullstack-logs: ## Show fullstack logs (postgres + keycloak + backend + dbgate/optional)
	$(DOCKER_COMPOSE) logs -f

##@ Help

help: ## Show help
	@echo "Make"
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n\n  💡 All targets are idempotent (unless stated otherwise)\n"} /^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[36m%-40s\033[0m  %s\n", $$1, $$2 } /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } ' $(MAKEFILE_LIST)
