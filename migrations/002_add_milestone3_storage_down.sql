-- Rollback for 002_add_milestone3_storage.sql.
-- This removes only persisted Milestone 3 results.
BEGIN;

DROP TABLE IF EXISTS milestone3_ai_results;

COMMIT;
