-- Rollback for 001_add_assessment_v2_storage.sql.
-- WARNING: dropping project_assessments_v2 permanently deletes V2 snapshots.
BEGIN;

DROP TABLE IF EXISTS project_assessments_v2;

ALTER TABLE projects
    DROP COLUMN IF EXISTS current_stage,
    DROP COLUMN IF EXISTS team_size,
    DROP COLUMN IF EXISTS team_roles_covered,
    DROP COLUMN IF EXISTS founder_commitment,
    DROP COLUMN IF EXISTS target_launch_months;

COMMIT;
