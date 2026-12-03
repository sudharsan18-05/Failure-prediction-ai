# Scoring Rubric v1.0

This documents the current deterministic implementation in `services/feasibility.py`. Scores are heuristics, not validated predictions. Higher risk scores mean more risk; higher feasibility scores mean more feasibility. Round factor averages and aggregates with `int(value + 0.5)`. Missing or unsupported inputs are excluded, never scored as zero.

## Risk

### Category factors

Each category is the arithmetic mean of its available factors. A category is `insufficient_information` when no factor is available, `partially_assessed` when some factors or required inputs are missing, and otherwise `assessed`.

| Category | Implemented factors and mappings |
|---|---|
| Financial | Runway / target-launch-month ratio: `>= 2.0` → 25; `>= 1.0` → 45; `>= 0.5` → 70; `< 0.5` → 90. Both values must be positive integers. Budget is not treated as secured funds. Secured funding, burn rate, and operating costs are uncollected, so this remains a proxy/partial assessment. |
| Market | Sourced market saturation: low 20, moderate 45, high 70, oversaturated 90. The V2 analysis must be found/partial and have verified competitor findings with source IDs. Sourced growth direction: declining 75, stagnant 60, moderate growth 40, high growth 25; the yearly series must provide source IDs. If the user reports no competitors and verified sourced competitors exist, add a 75 conflict factor. Available factors are averaged. |
| Technical | Milestone 1 technical complexity with accepted evidence status maps low 20, medium 50, high 80. Unknown/unsupported evidence is excluded. |
| Operational | Mean of supported regulatory exposure and operational complexity signals, each mapped low 20, medium 50, high 80. |
| Execution | Mean of available factors: stage Idea 80, Prototype 65, MVP 45, Live 30, Revenue 20; commitment Full-time 25, Part-time 55, Student 65; team size 1 → 75, 2 → 55, 3–4 → 40, 5+ → 30; inverse problem clarity low → 80, medium → 50, high → 20. Skills and relevant experience are not inferred. |

Risk aggregate weights: Financial 25%, Market 25%, Technical 20%, Operational 15%, Execution 15%. Include only scored categories and renormalize their weights. Return a null aggregate unless at least three categories are scored and represented weight is at least 70%. `scoring_coverage_pct` is the sum of scored category weights.

Risk bands: 0–34 Low, 35–59 Moderate, 60–79 High, 80–100 Critical. A null score has level `unknown`.

## Feasibility

Each metric is the arithmetic mean of its available factors. Missing factors do not become zero. Incomplete proxies or information produce `partially_assessed`; no usable factors produce a null score and `insufficient_information`.

| Metric | Implemented factors and mappings |
|---|---|
| Financial Sustainability | Invert the runway/launch risk factor (`100 - risk factor`). Budget alone contributes no score. Funding, burn rate, and operating costs are uncollected, so this is partial. |
| Team Capability | Mean of available proxies: team size `min(size × 25, 100)`; role coverage `round(100 × distinct recognized roles / 4)` for Engineering, Domain, Sales/Marketing, Operations; commitment Full-time 90, Part-time 60, Student 45. Skills and experience are not assessed. |
| Competitive Advantage | Sourced differentiation when competitor status is found/partial and source IDs exist: weak 25, moderate 55, strong 80. Unknown/unsupported differentiation is null. |
| Resource Availability | Mean of available runway/launch inverse-risk factor and role-coverage percentage. Budget is not available cash; requirements and secured funding are not collected, so this is partial. |

Feasibility aggregate weights: Financial Sustainability 30%, Team Capability 25%, Competitive Advantage 25%, Resource Availability 20%. Include only scored metrics and renormalize their weights. Return a null aggregate unless at least three metrics are scored and represented weight is at least 75%. Therefore, the three other metrics can qualify with 80% coverage when each is assessable. `scoring_coverage_pct` is the sum of scored metric weights.

Feasibility bands: 75–100 `high_feasibility`, 55–74 `feasible_with_minor_adjustments`, 35–54 `moderate_feasibility`, 0–34 `low_feasibility`. A null score has level `unknown`.

## Success index

Calculate only when both risk and feasibility aggregates meet their coverage gates:

`round(0.50 × feasibility_score + 0.50 × (100 - overall_risk_score))`, clamped to 5–95.

Labels: 5–39 Low, 40–69 Moderate, 70–95 High. Otherwise return null with label `unknown` and `insufficient_information` coverage. When either aggregate is partial, the prediction coverage is partial. The output interpretation is `heuristic_not_calibrated_probability` and `calibrated` is false; no historical outcome calibration exists.

## Evidence and missing inputs

- Market risk/feasibility uses only compatible `schema_version="2.0"` context. Source-based signals require the source references checked by the V2 models.
- A risk signal is usable when its evidence status is `source_verified`, `user_provided`, or `estimate`; `source_verified` also requires source IDs.
- The Project model currently lacks `current_stage`, `team_size`, `team_roles_covered`, `founder_commitment`, and `target_launch_months`. Safe attribute reads leave these unavailable until the backend adds them. Runway or target launch missing/nonpositive means no runway proxy.
- MarketAnalysis quality limitations, missing information, and assumptions are propagated by assessment orchestration. They do not become numerical penalties by themselves.
- The runway/launch ratio is only a timing proxy; it does not estimate cash needs, burn, costs, or funding. Team measures are capacity proxies, not skill assessments. Competitor and market classifications depend on sourced research. None of these heuristic mappings is statistically calibrated.
