"""Team handoff: Assessment V2 migration and Milestone 3 LangGraph integration.

Target state: Assessment V2 is the only active assessment implementation.
Assessment V1 application code is retired only after every consumer migrates.
Historical V1 database records and the project_assessments table are preserved.

PURPOSE
=======

Complete the Assessment V1 to V2 migration, connect the completed LangGraph
workflow to the application, and then retire V1 application code safely.

CURRENT REPOSITORY FACTS
========================

- The V1 assessment endpoints are currently POST/GET
  /projects/{project_id}/assessment in routers/assessments.py.
- V2 assessment endpoints currently use
  /v2/projects/{project_id}/assessment in routers/assessments.py.
- services/assessment_service.py contains create_assessment (V1) and
  build_assessment_v2 (V2).
- models.ProjectAssessment stores historical V1 rows in project_assessments.
- models.ProjectAssessmentV2 stores V2 snapshots in project_assessments_v2,
  with the full validated result in result_json and a market_analysis_id.
- The frontend risk view in frontend/views/risk.py currently calls the V1
  assessment path and reads the V1 result shape.
- routers/milestone3.py currently queries ProjectAssessment and builds V1-shaped
  assessment context for recommendation and mitigation generation.
- The existing Milestone 3 API is POST /milestone3/projects/{project_id}/ai-analysis;
  it currently generates recommendations and mitigations, not LangGraph answers.
- No current frontend view calls the LangGraph workflow.

These are current-state observations. The V2 route names above are existing
routes, not a decision that they must remain the final public paths.

============================================================
A. LANGGRAPH / AI INTEGRATION — COMPLETED
============================================================

Location: services/milestone3_agents/

The package contains finance_agent.py, research_agent.py, what_if_agent.py,
shared.py, graph.py and __init__.py.

- Finance, Research and What-If agents are implemented.
- shared.py provides the common state and output contracts, deterministic
  routing, context preparation and output validation guard.
- graph.py builds the graph. The package exports the common run_agent_graph
  entry point through __init__.py.
- Research first reuses relevant source-backed MarketAnalysisV2 evidence. If that evidence is insufficient, it uses ordinary Gemini generation and returns an explicitly ungrounded answer with no fabricated sources or citations.
- Market Analysis V2 uses ordinary Gemini generation and returns an explicitly ungrounded qualitative summary. It does not claim external verification.
- Recommendations, mitigations and SWOT use ordinary Gemini generation; Finance and What-If use deterministic calculations.
- Ungrounded output must not be presented as externally verified. Market-derived scoring requires sourced evidence; missing evidence remains unavailable.
- Finance uses deterministic calculations when the supplied inputs support them.
- What-If applies supported changes to copied context and reuses the existing
  deterministic risk, feasibility and heuristic success-index calculations.
- The graph receives Project, MarketAnalysisV2 and AssessmentV2 context from its
  caller. It does not load database records, authenticate users, expose an API,
  or persist results.
- The caller must supply Assessment V2 context. Do not pass V1 data or add a V1
  compatibility path to the graph.

PENDING AI CORRECTION BEFORE RELYING ON AFFECTED FINANCE ANSWERS:
services/milestone3_agents/finance_agent.py can produce wording that says
runway covers launch when a funding-gap or break-even result exists but no
runway comparison was calculated. Correct the answer selection and add a test.
This is the only identified LangGraph implementation correction; backend owns
invoking the graph after that correction is verified.

============================================================
B. BACKEND TEAM — ASSESSMENT MIGRATION AND LANGGRAPH INTEGRATION
============================================================

OWNER: Backend

1. Make Assessment V2 the standard assessment path.
   - Use build_assessment_v2 in services/assessment_service.py, the existing
     AssessmentV2 validation model in services/ai_models.py, the existing V2
     API response model in schemas.py, and models.ProjectAssessmentV2.
   - Make active assessment creation, retrieval and persistence use V2.
   - Review the current V2 contract for all active consumers; do not duplicate
     scoring or SWOT generation.
   - Choose the standard public route using repository conventions. Existing V2
     routes are prefixed /v2; update callers if that remains the public contract.

2. Migrate Milestone 3 consumers.
   - Replace the ProjectAssessment query and V1 field mapping in
     routers/milestone3.py with ProjectAssessmentV2.result_json.
   - Prepare recommendation and mitigation context from V2 fields, including
     risk_assessment, feasibility, success_prediction, swot_analysis,
     missing_information and assumptions as relevant.
   - Review services/recommendation_service.py,
     services/mitigation_service.py and their prompt builders for assumptions
     about V1 assessment keys. Preserve their current behavior and validation.
   - Return a controlled missing-assessment response when no V2 result exists.

3. Connect LangGraph to FastAPI.
   - Inspect existing routes before selecting whether to extend the current
     recommendations/mitigations route or add a separate route. Do not assume
     POST /milestone3/projects/{project_id}/ai-analysis is a question-answer API.
   - Define the request/response contract from the actual graph state and output
     contracts in services/milestone3_agents/shared.py. Do not invent a route or
     wire fields before reviewing those contracts.
   - Authenticate the caller and check project ownership using existing
     application conventions.
   - Load Project, the latest compatible MarketAnalysisV2 JSON from the existing
     MarketAnalysis persistence, and the latest ProjectAssessmentV2 result_json.
   - Convert records to graph context and call
     services.milestone3_agents.run_agent_graph.
   - Map status, answer, calculations or sources, missing information,
     limitations and errors into the agreed API response. Do not duplicate
     agent routing, scoring or Gemini research in the backend.

============================================================
C. FRONTEND TEAM — ASSESSMENT V2 AND LANGGRAPH UI
============================================================

OWNER: Frontend

1. Migrate assessment views.
   - frontend/views/risk.py currently calls
     /projects/{id}/assessment and reads V1 keys risk, swot and feasibility.
   - Replace V1 assessment calls with the standard V2 route selected by Backend.
   - Render the V2 risk categories and aggregate, four feasibility metrics and
     aggregate, success_prediction, swot_analysis, missing information and
     assumptions using the actual V2 response model.
   - Search the rest of frontend/ for assessment consumers and migrate any that
     depend on V1. Preserve existing behavior and show null/partial states safely.

2. Add LangGraph interaction.
   - Provide project question input and support What-If questions.
   - Call the backend API only; never call LangGraph directly or reimplement
     its routing, scoring or research.
   - Display the answer, calculations or scenario comparison, research claims
     and sources, missing information, limitations, ambiguous status and errors.
   - Follow the request/response contract Backend defines and show loading and
     failure states.

============================================================
D. DATABASE TEAM — V2 STORAGE AND V1 HISTORY
============================================================

OWNER: Database

- Verify models.ProjectAssessmentV2 and migration
  migrations/001_add_assessment_v2_storage.sql support active V2 creation,
  retrieval and relationships to Project and MarketAnalysis.
- Confirm backend can persist and retrieve the complete versioned result_json
  and its market_analysis_id reference for Milestone 3 and LangGraph.
- Support only necessary V2 storage changes identified by Backend; avoid
  unrelated Project schema changes.
- Preserve the existing project_assessments table and all historical V1 rows.
- Do not drop V1 storage, delete V1 records or add another assessment table for
  LangGraph. Conversation persistence is not required by the current graph.

============================================================
E. V1 APPLICATION CODE RETIREMENT — AFTER MIGRATION
============================================================

Backend and Frontend must first verify that no active consumer uses V1. Then:

- Remove V1 assessment API handlers from routers/assessments.py.
- Remove V1-only create_assessment, assess_risk, assess_feasibility and
  generate_swot code only after confirming no other active caller uses them.
- Remove V1-only RiskAssessment, SWOTAnalysis, FeasibilityAssessment,
  AssessmentResult and AssessmentResponse contracts and imports when unused.
- Remove V1 frontend endpoint calls and V1 response mapping.
- Remove tests exclusively covering retired V1 application behavior; retain V2
  route, persistence and consumer tests.
- Keep models.ProjectAssessment, its historical table, migration history and
  records available for preservation. Application-code retirement does not
  authorize database deletion or data migration.

============================================================
F. IMPLEMENTATION ORDER AND ACCEPTANCE CHECKS
============================================================

PHASE 1 — Assessment V2 standardization (Backend + Database)
- Confirm V2 calculation, response and storage contracts.
- Make assessment creation and retrieval use V2 as the standard path.

PHASE 2 — Backend Milestone 3 migration
- Use ProjectAssessmentV2 data in recommendation and mitigation context.
- Verify existing recommendation and mitigation outputs and missing-data errors.

PHASE 3 — Frontend assessment migration
- Use the standard V2 assessment API and render its actual fields.
- Verify risk, SWOT, feasibility, success index, nulls and partial results.

PHASE 4 — LangGraph backend integration
- Load Project, compatible MarketAnalysisV2 and ProjectAssessmentV2.
- Invoke run_agent_graph and expose the agreed question/What-If API contract.

PHASE 5 — LangGraph frontend integration
- Connect question and What-If UI to the backend contract and display results.

PHASE 6 — Integration verification
- Assessment creation and retrieval use V2.
- Milestone 3 recommendations and mitigations consume V2.
- Finance, Research and What-If execute through the backend API with V2 context.
- Missing V2 context and agent errors are handled safely.
- Historical V1 database records remain intact.
- Run focused tests and the full application test suite.

PHASE 7 — V1 application-code retirement
- Confirm there are no active V1 backend or frontend imports, calls or queries.
- Remove obsolete V1 application code and V1-only tests.
- Preserve V1 database table, rows and migration history.

============================================================
G. OWNERSHIP AND STATUS
============================================================

| Team | Responsibility | Status |
|---|---|---|
| AI Integration / LangGraph | Agent workflow is implemented; fix the Finance wording defect above. | Workflow complete; one correction pending |
| Backend | Standardize V2, migrate Milestone 3, load V2 graph context, expose API, then retire V1 backend code. | Pending |
| Frontend | Migrate assessment/Milestone 3 views to V2, add LangGraph UI, then remove V1 calls. | Pending |
| Database | Verify V2 storage and relationships; preserve V1 historical records. | Verification pending; preserve existing storage |

V2 is the only target for active and future assessment functionality. V1 is
pending retirement, not an active compatibility target. Retire its application
code only after migration and verification; preserve its historical database
records and table.
"""
