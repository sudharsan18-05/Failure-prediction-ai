-- Rollback for migration 003.
-- WARNING: This permanently deletes saved project roadmaps.
-- Run only if removing those saved roadmaps is intended.
BEGIN;
DROP TABLE IF EXISTS project_roadmaps;
COMMIT;
