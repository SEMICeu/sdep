-- Delete the activities of one platform that have a version created on one date (all when
-- day is empty), with their full history (also ended versions from other days) and identities.
-- psql variables: platform_id (functional ID), day (yyyy-mm-dd, Europe/Amsterdam, or empty),
-- commit (true deletes, false is a dry run that rolls back). See make postgres-activities-delete.

\set ON_ERROR_STOP on

BEGIN;

-- Functional activity IDs of the platform (all platform versions), with a version created on that day (any day when empty).
-- NULLIF turns an empty day into NULL, as ''::date fails, so an empty day matches every row.
CREATE TEMP TABLE doomed_ids ON COMMIT DROP AS
SELECT DISTINCT a.activity_id
FROM activity a
JOIN platform p ON p.id = a.platform_id
WHERE p.platform_id = :'platform_id'
  AND (NULLIF(:'day', '') IS NULL
       OR (a.created_at >= (NULLIF(:'day', '')::date)::timestamp AT TIME ZONE 'Europe/Amsterdam'
           AND a.created_at < (NULLIF(:'day', '')::date + 1)::timestamp AT TIME ZONE 'Europe/Amsterdam'));

-- Every version of those IDs, current and ended
CREATE TEMP TABLE doomed ON COMMIT DROP AS
SELECT a.id, a.activity_id, a.status, a.registration_number, a.created_at, a.ended_at
FROM activity a
WHERE a.activity_id IN (SELECT activity_id FROM doomed_ids);

SELECT count(*) AS rows_to_delete,
       count(DISTINCT activity_id) AS activity_ids,
       count(*) FILTER (WHERE ended_at IS NULL) AS current_versions,
       count(*) FILTER (WHERE ended_at IS NOT NULL) AS ended_versions
FROM doomed;

\echo 'Sample (first 20 rows):'
SELECT * FROM doomed ORDER BY activity_id, created_at LIMIT 20;

DELETE FROM activity
WHERE id IN (SELECT id FROM doomed);

-- activity.activity_id references the identity, so it goes after the activity rows
DELETE FROM activity_identity
WHERE activity_id IN (SELECT activity_id FROM doomed_ids);

\if :commit
COMMIT;
\echo '✅ Deleted.'
\else
ROLLBACK;
\echo 'Dry run: rolled back, nothing deleted.'
\endif
