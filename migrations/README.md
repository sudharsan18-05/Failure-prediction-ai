# Database migrations

This repository does not use Alembic. The AssessmentV2 migration is therefore kept as a version-controlled PostgreSQL SQL migration.

Apply the additive migration to a development database first:

```powershell
psql "$env:DEV_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_add_assessment_v2_storage.sql
```

Verify the schema and preservation of V1 rows before applying the same migration to Neon:

```sql
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_name = 'projects'
  AND column_name IN ('current_stage', 'team_size', 'team_roles_covered',
                      'founder_commitment', 'target_launch_months')
ORDER BY column_name;

SELECT table_name
FROM information_schema.tables
WHERE table_name IN ('project_assessments', 'project_assessments_v2')
ORDER BY table_name;

SELECT COUNT(*) AS v1_rows_before_or_after FROM project_assessments;
SELECT COUNT(*) AS v2_rows FROM project_assessments_v2;

SELECT data_type
FROM information_schema.columns
WHERE table_name = 'project_assessments_v2'
  AND column_name = 'result_json';
```

For Neon, run the same SQL in the Neon SQL Editor or with the connection string for the target branch. Capture the V1 row count before migration and confirm it is unchanged afterward. No data backfill is performed: existing projects get NULL V2 inputs and existing V1 assessment rows remain untouched.

Rollback, only after confirming that deleting V2 snapshots is acceptable:

```powershell
psql "$env:DEV_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_add_assessment_v2_storage_down.sql
```

The down migration drops only `project_assessments_v2` and the five nullable V2 input columns. It does not modify `project_assessments`, `market_analysis`, or existing V1 data.

## Milestone 3 result storage

Apply the Milestone 3 migration after the AssessmentV2 migration:

```powershell
psql "$env:DEV_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/002_add_milestone3_storage.sql
```

This creates `milestone3_ai_results`, which stores the latest generated recommendations and mitigations for each project. The Milestone 3 GET endpoint reads this table and does not call Gemini again.

Rollback, only when deleting saved Milestone 3 results is acceptable:

```powershell
psql "$env:DEV_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/002_add_milestone3_storage_down.sql
```