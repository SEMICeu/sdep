-- Show the versions of one activity, and per version the fields that changed against the one before.
-- psql variable: activity_id (functional ID). See make postgres-activities-diff.
-- Read-only: SELECT statements only.

\set ON_ERROR_STOP on

\echo 'Versions (oldest first):'
SELECT row_number() OVER (ORDER BY a.created_at, a.id) AS version,
       a.activity_id, a.status, a.created_at, a.ended_at
FROM activity a
WHERE a.activity_id = :'activity_id'
ORDER BY version;

SELECT count(*) > 1 AS has_versions_to_compare
FROM activity
WHERE activity_id = :'activity_id' \gset

\if :has_versions_to_compare
\echo 'Differences (per version, against the version before):'
-- Each row becomes a JSON object, so all columns compare in one go, also new ones.
-- id, created_at and ended_at differ per version by design, so they are left out.
-- platform_id and area_id become the functional IDs, so a new platform or area version is no change.
WITH versions AS (
  SELECT row_number() OVER (ORDER BY a.created_at, a.id) AS version,
         to_jsonb(a) - 'id' - 'created_at' - 'ended_at'
           || jsonb_build_object('platform_id', p.platform_id, 'area_id', ar.area_id) AS doc
  FROM activity a
  JOIN platform p ON p.id = a.platform_id
  JOIN area ar ON ar.id = a.area_id
  WHERE a.activity_id = :'activity_id'
), pairs AS (
  SELECT version, doc, LAG(doc) OVER (ORDER BY version) AS prev_doc
  FROM versions
)
SELECT p.version - 1 AS from_version,
       p.version AS to_version,
       f.key AS field,
       p.prev_doc -> f.key AS old_value,
       f.value AS new_value
FROM pairs p
CROSS JOIN LATERAL jsonb_each(p.doc) AS f
WHERE p.prev_doc IS NOT NULL
  AND p.prev_doc -> f.key IS DISTINCT FROM f.value
ORDER BY to_version, field;
\else
\echo 'No differences: the activity has at most one version.'
\endif
