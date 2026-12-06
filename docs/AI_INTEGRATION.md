# AI Integration and Team Handoff

This guide describes the V2 AI services and the integration contract used by Milestones 1-3. Exact scoring behavior is in [`SCORING_RUBRIC_V1.md`](SCORING_RUBRIC_V1.md).

## A. AI files I implemented

### `services/ai_models.py`

- Defines internal Pydantic models for MarketAnalysisV2 and AssessmentV2 outputs.
- Validates fields, score bounds, evidence statuses, URLs, and source references before service results are used.
- These are internal validation models; backend still needs shared API schemas.

### `services/gemini_service.py`

- `generate_market_analysis_v2(project, project_id)` receives project information and returns validated MarketAnalysisV2.
- Uses ordinary Gemini generation to create a qualitative summary from submitted project information and marks the result `ungrounded`.
- Unsupported market figures, sources, external research, and evidence confidence remain null, unknown, or empty; submitted competitors remain separate from verified competitors.
- Unsupported market figures are nulled; non-USD values are not converted because no FX provider is configured.

### `services/feasibility.py`

- `calculate_risk_v2` maps supported project and market evidence to five risk categories and an aggregate.
- `calculate_feasibility_v2` calculates four feasibility metrics; `calculate_success_prediction` calculates the bounded success heuristic.
- Missing fields or evidence are reported and excluded rather than scored as zero. The exact rules are in the rubric.

### `services/swot.py`

- `generate_swot_v2(project, market_analysis)` asks Gemini for four evidence-referenced SWOT quadrants.
- Checks each quadrant has 3–5 nonblank points and validates evidence statuses and source IDs.
- Also retains the legacy V1 SWOT function used by the current assessment API.
- Both SWOT paths use ordinary Gemini generation; ungrounded content must not be represented as externally verified.

### `services/assessment_service.py`

- `build_assessment_v2(project, market_analysis)` validates the supplied MarketAnalysisV2, coordinates scoring and SWOT, and returns AssessmentV2.
- It expects the backend to retrieve the analysis and pass its JSON; the V2 builder does not read or write the database.
- The legacy `create_assessment(project, db)` still performs database work for the current V1 API path.

### `routers/analysis.py` — AI integration changes only

- The AI integration changed the POST workflow to call `generate_market_analysis_v2` and preserve the complete validated V2 JSON result.
- It removed the unconditional replacement of competitor findings with an insufficient result.
- The route stores the result through the existing MarketAnalysis JSON field. API lifecycle and persistence remain backend responsibilities.

### `tests/test_ai_integration_v2.py`

- Mocks Gemini responses and checks source validation, ungrounded MarketAnalysisV2 output, scoring, missing inputs, and V2 SWOT references.
- These tests do not verify live Gemini API access or end-to-end API behavior.

### `tests/test_assessment_workflow.py`

- Covers the current V1 assessment workflow, SWOT validation/failure, persistence rollback, and POST/GET behavior.
- `tests/test_backend_v2.py` covers the V2 assessment POST/GET persistence path.

## B. Current AI pipeline

### Milestone 1 — Market Analysis

The analysis POST calls ordinary Gemini generation with project information and validates a qualitative MarketAnalysisV2 summary. It marks the result `ungrounded`, carries an explicit unverified limitation, and leaves unsupported figures, sources, competitors, and research confidence unavailable. The existing route saves the complete JSON in `MarketAnalysis.analysis_json` and its GET returns the latest stored JSON.

The Research Agent first uses relevant source-backed MarketAnalysisV2 evidence and preserves valid source references. If evidence is insufficient, it uses ordinary Gemini generation and returns `ungrounded`, with no source IDs or citations and a clear unverified limitation. Ungrounded output is not treated as external evidence. Market-derived assessment scores require source-backed evidence; unsupported dimensions remain unknown or unscored. Recommendations, mitigations, and SWOT use ordinary Gemini generation, while Finance and What-If remain deterministic.

### Milestone 2 — Assessment

The V2 builder accepts project data and MarketAnalysisV2 JSON supplied by the backend. It calculates risk and feasibility deterministically, calculates a success index only when both aggregates meet coverage requirements, and asks Gemini for validated SWOT points using ordinary generation. Ungrounded MarketAnalysisV2 summaries are not treated as verified evidence. Missing fields and insufficient evidence remain missing or null.

The V2 assessment API is connected through `POST /v2/projects/{project_id}/assessment` and `GET /v2/projects/{project_id}/assessment`. It stores immutable `AssessmentV2` snapshots in `project_assessments_v2`. The V1 POST/GET API remains available for existing records.

## C. Backend work required

1. Add `current_stage`, `team_size`, `team_roles_covered`, `founder_commitment`, and `target_launch_months` to Project handling.
2. Update Project request/response schemas and API handling to accept and return these values.
3. Finish the Market Analysis API contract: its POST already calls the V2 generator; expose the complete V2 response without converting it to V1.
4. Keep the complete versioned MarketAnalysisV2 in the existing JSON result field and preserve it through GET. Add explicit V1/V2 handling without reinterpreting legacy records.
5. Keep the V2 assessment API and its migration applied in each environment.
6. Return risk, feasibility, success index, SWOT, evidence, source references, missing information, assumptions, and other output metadata.
7. Handle missing, failed, legacy, or incompatible Market Analysis safely; preserve existing V1 records and behavior during transition.
8. Connect Milestone 3 to the latest V2 assessment snapshot; do not flatten V2 category evidence into V1 risk strings.

## D. Database work required

- Add the five new fields to the existing Project SQLAlchemy model and create/apply the required migration.
- The existing MarketAnalysis JSON result field already stores the complete V2 payload. Keep using it and preserve the full payload through retrieval; a new table is not needed for this result.
- Use `ProjectAssessmentV2` for complete versioned AssessmentV2 snapshots; `ProjectAssessment` remains the V1 storage path.
- Preserve existing records and V1 compatibility. Use the current JSON-based structure where suitable; separate tables for nested results are not required by the AI service.

## E. Frontend work required

1. Add the five Project inputs.
2. Display Market Analysis results.
3. Display overall risk and its five categories.
4. Display overall feasibility and its four metrics.
5. Display the success index as an uncalibrated heuristic.
6. Display Strengths, Weaknesses, Opportunities, and Threats.
7. Show evidence, sources, missing information, and unavailable values. Handle null and partial results without showing a zero score.

## F. Minimum requirements to start Milestone 3

The team can start Milestone 3 when this basic flow works end to end:

- A user submits a project; the backend saves and retrieves its information, including the five new fields.
- Market Analysis runs, saves the complete MarketAnalysisV2, and returns the saved result.
- Assessment uses that saved V2 analysis and generates risk, feasibility, success index, and SWOT.
- The complete AssessmentV2 is saved and can be retrieved.
- The frontend displays the results and handles missing inputs, null scores, and basic API errors without crashing.

Perfect scoring accuracy, polished UI, extra infrastructure, and architectural redesign are not prerequisites.

## G. Final conclusion and ownership

| Area | Owner | Status |
|---|---|---|
| AI integration | Me | MarketAnalysisV2 and Research fallback use ordinary Gemini generation; source-backed Research answers preserve their citations. Live Gemini API access is not covered by mocked tests. |
| Backend/API | Backend teammate | Add the five Project fields, shared V2 schemas, and connect V2 analysis and assessment POST/GET workflows. |
| Database | Backend teammate | Migrate Project fields and persist/retrieve complete versioned MarketAnalysisV2 and AssessmentV2 while retaining V1 records. |
| Frontend | Frontend teammate | Add the five inputs and display saved V2 analysis/assessment, including null and partial results. |
| Full integration testing | Team | Test project submission through saved-result retrieval, including basic failure and missing-input cases. Mocked tests do not verify live Gemini API access. |

The V2 AI and backend path is connected. Milestone 3 now consumes the latest V2 assessment and passes the complete category-level scores, statuses, evidence references, and missing information into recommendation and mitigation generation. Frontend V2 rendering and full live end-to-end verification remain team integration work.
