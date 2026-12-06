# Failure Prediction AI - VentureAnalyzer

Failure Prediction AI is a project analyzer. It collects a structured project profile, saves it to PostgreSQL, and uses Gemini for market analysis and SWOT generation. The Streamlit dashboard presents the results and lets teammates revisit saved projects and assessments.

Market Analysis V2 uses ordinary Gemini generation and returns an explicitly `ungrounded` qualitative summary based on submitted project information. It does not provide externally verified market figures or researched competitors. User-entered competitors remain separate from verified findings. Assessment V2 and Milestone 3 consume the saved versioned results without treating ungrounded output as evidence.

## How the app works

1. A user fills out the project form in Streamlit and submits it.
2. Streamlit sends the project fields to FastAPI at `POST /projects`.
3. FastAPI validates the request with Pydantic and stores the project in PostgreSQL.
4. Streamlit requests `POST /projects/{project_id}/market-analysis`.
5. The API loads the saved project. Gemini generates a qualitative MarketAnalysisV2 summary from project inputs using ordinary generation; the result is labelled `ungrounded`, and unsupported market claims remain unavailable.
6. The analysis route stores the complete versioned JSON in PostgreSQL and returns it.
7. Later, the **My Projects** page loads saved projects and retrieves the latest analysis with `GET /projects/{project_id}/market-analysis`.
8. The **Risk Assessment** page sends `POST /projects/{project_id}/assessment`; the backend combines project data with the latest completed market analysis when available, generates a SWOT analysis, and saves the assessment.
9. The page can retrieve the latest saved assessment with `GET /projects/{project_id}/assessment`.

Gemini uses `gemini-3.5-flash-lite` and API version `v1beta`. Application Gemini calls use ordinary generation without Google Search grounding. Failed analyses can be manually retried from **My Projects**.

The Research Agent first uses relevant source-backed evidence saved in MarketAnalysisV2. If that evidence is insufficient, it uses ordinary Gemini generation and returns an `ungrounded` answer with an explicit limitation. Recommendations, mitigations, and SWOT also use ordinary Gemini generation. Finance and What-If calculations are deterministic. Ungrounded AI output is not externally verified, and market-derived scoring requires source-backed evidence.

## Milestone 2 — AI assessment

The AI service layer includes deterministic V2 risk and feasibility scoring, an uncalibrated success index, and evidence-referenced SWOT generation. V2 assessment is exposed through `/v2/projects/{project_id}/assessment` and is stored separately from V1. Milestone 3 uses the latest V2 assessment for strategic recommendations and risk mitigations.

## Assessment architecture

- `routers/assessments.py` exposes V1 and V2 POST and GET endpoints.
- `services/assessment_service.py` retains the V1 database-backed workflow and provides `build_assessment_v2`, which accepts project data and already-retrieved V2 JSON without database access.
- `services/feasibility.py` contains V1 null-score behavior and deterministic V2 risk, feasibility, and success-index calculations.
- `services/swot.py` generates and validates V1 SWOT strings and V2 evidence-referenced points.
- `services/gemini_service.py` performs ordinary Gemini generation for MarketAnalysisV2 and question-specific Research answers.
- `services/ai_models.py` contains internal V2 validation models; shared API schemas remain backend-owned.

## Project layout

```text
failure-prediction-ai/
|-- main.py                      # FastAPI app, startup, health checks, router registration
|-- database.py                  # PostgreSQL engine and sessions
|-- models.py                    # SQLAlchemy tables
|-- schemas.py                   # Pydantic request and response schemas
|-- routers/
|   |-- projects.py              # Project submission and retrieval
|   |-- analysis.py              # Market-analysis generation and retrieval
|   `-- assessments.py           # Assessment generation and retrieval
|-- services/
|   |-- ai_models.py             # Internal V2 output validation
|   |-- assessment_service.py    # V1 persistence path and V2 orchestration builder
|   |-- feasibility.py           # V1 and deterministic V2 scoring
|   |-- gemini_service.py        # Ordinary Gemini generation for analysis and research answers
|   `-- swot.py                  # Gemini SWOT generation and validation
|-- frontend/
|   |-- app.py                   # Streamlit navigation
|   |-- utils.py                 # API client and shared analysis display
|   `-- views/
|       |-- submit.py            # Project form and analysis generation flow
|       |-- projects.py          # Saved projects and analysis retrieval
|       |-- risk.py              # Risk, SWOT, and feasibility assessment view
|       `-- status.py            # Backend and database status
|-- requirements.txt
|-- .env.example
`-- tests/
    `-- test_assessment_workflow.py
```

## Prerequisites

- Windows with PowerShell
- Python 3.10 or newer
- PostgreSQL running locally or reachable from your machine
- A Gemini API key with access to `gemini-3.5-flash-lite`

## Set up a local environment

Open PowerShell in the repository folder and create the virtual environment:

```powershell
py -3 -m venv .venv
```

Install the project dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set:

```dotenv
DATABASE_URL=postgresql+psycopg2://<username>:<password>@localhost:5432/<database>
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=<your-gemini-api-key>
```

Replace the placeholders with your PostgreSQL credentials and API key. If your password contains URL-reserved characters, URL-encode it in `DATABASE_URL`. Keep `.env` private; it is ignored by Git. Do not paste credentials into source files or commit them.

Create the PostgreSQL database and user before starting the API. On startup, the API creates its application tables and adds missing non-primary-key columns where needed. It does not reset the database.

## Run the application

Open two PowerShell terminals from the repository root.

**Terminal 1 - FastAPI backend:**

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Interactive API documentation is at `http://127.0.0.1:8000/docs`.

**Terminal 2 - Streamlit frontend:**

```powershell
.\.venv\Scripts\python.exe -m streamlit run frontend/app.py
```

Streamlit prints the local URL when it starts, typically `http://localhost:8501`. The frontend uses `http://127.0.0.1:8000` by default. To use another backend address, set `API_URL` in the environment before starting Streamlit.

## Using the app

- **Submit Project:** enter the project details you know, mark unknowns where offered, and submit. The app saves the project first, then asks Gemini to generate its analysis.
- **My Projects:** browse saved project records, view their latest analysis, or manually request analysis again.
- **Risk Assessment:** generate a risk, SWOT, and feasibility assessment, or load the latest saved assessment.
- **System Status:** check the backend and PostgreSQL health endpoints.

The form preserves separate statuses for unknown budget, runway, and competitor information. Competitor names and URLs entered by the user are retained with the project, but they are not independently verified by the current backend.

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Basic backend response |
| `GET` | `/health` | Backend health |
| `GET` | `/health/db` | PostgreSQL connectivity |
| `GET` | `/ready` | Database readiness |
| `POST` | `/projects` | Validate and save a project |
| `GET` | `/projects` | List saved projects |
| `GET` | `/projects/{project_id}` | Retrieve one project |
| `POST` | `/projects/{project_id}/market-analysis` | Generate and save an analysis |
| `GET` | `/projects/{project_id}/market-analysis` | Retrieve the latest saved analysis |
| `POST` | `/projects/{project_id}/assessment` | Generate and save an assessment |
| `GET` | `/projects/{project_id}/assessment` | Retrieve the latest saved assessment |
| `POST` | `/v2/projects/{project_id}/assessment` | Generate and save an AssessmentV2 snapshot |
| `GET` | `/v2/projects/{project_id}/assessment` | Retrieve the latest AssessmentV2 snapshot |
| `POST` | `/milestone3/projects/{project_id}/recommendations-mitigations` | Generate V2-based recommendations and mitigations |

## Tests and checks

Run the basic test suite from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The assessment workflow tests use a temporary SQLite database and mock Gemini calls; they do not require PostgreSQL or a Gemini API key.

## Troubleshooting

- **Backend fails at startup:** confirm PostgreSQL is running and `DATABASE_URL` is correct.
- **`/health` works but `/health/db` fails:** check PostgreSQL availability and credentials.
- **Gemini returns 502 or 504:** check that the API key is valid and the upstream Gemini service is available. The project remains saved if analysis generation fails; retry manually from **My Projects**.
- **Streamlit cannot reach FastAPI:** start the backend and confirm `API_URL` points to it.

