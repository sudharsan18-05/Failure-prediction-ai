from types import SimpleNamespace

import pytest
from google.genai.errors import APIError
from models import Project
from services import assessment_service, feasibility, gemini_service
from services.ai_models import MarketAnalysisV2


def test_grounding_metadata_becomes_source_records_and_queries():
    response = SimpleNamespace(
        text="Energy storage market grew",
        candidates=[
            SimpleNamespace(
                grounding_metadata=SimpleNamespace(
                    web_search_queries=["energy storage market"],
                    grounding_chunks=[
                        SimpleNamespace(
                            web=SimpleNamespace(
                                title="Market report",
                                uri="https://example.org/report",
                                domain="Example",
                            )
                        )
                    ],
                    grounding_supports=[
                        SimpleNamespace(
                            grounding_chunk_indices=[0],
                            segment=SimpleNamespace(
                                text="Annual market growth was reported."
                            ),
                        )
                    ],
                )
            )
        ],
    )

    sources, queries = gemini_service.extract_grounding_sources(response)

    assert sources[0]["url"] == "https://example.org/report"
    assert sources[0]["supporting_excerpt"] == (
        "Annual market growth was reported."
    )
    assert sources[0]["publisher"] == "Example"
    assert queries == ["energy storage market"]


def test_v2_research_timeout_is_reported_as_timeout(monkeypatch):
    class Models:
        def generate_content(self, **kwargs):
            raise TimeoutError("research timed out")

    monkeypatch.setattr(
        gemini_service,
        "get_research_client",
        lambda: SimpleNamespace(models=Models()),
    )

    with pytest.raises(
        TimeoutError,
        match="market research timed out",
    ):
        gemini_service.generate_market_analysis_v2(
            SimpleNamespace(industry="Energy"),
            8,
        )


def test_market_v2_rejects_unknown_source_references():
    payload = {
        "schema_version": "2.0", "project_id": 1, "generated_at": "2026-12-01T00:00:00Z",
        "model": "test", "research_status": "partial",
    }
    payload["market_analysis"] = {
        "summary": "", "target_market_description": "",
        "market_size": {"tam": None, "sam": None, "som": None, "cagr_pct": None},
        "growth_trends": {"trend_direction": "unknown", "yearly_series": [], "summary": ""},
        "opportunities": [], "challenges": [], "data_date_range": {"start_year": None, "end_year": None},
    }
    payload["competitor_analysis"] = {
        "status": "unavailable", "status_reason": "No research", "saturation_level": "unknown",
        "competitors": [], "comparisons": [], "differentiation_assessment": {
            "level": "unknown", "rationale": "", "source_ids": ["missing"], "evidence_status": "insufficient_information"
        },
    }
    payload["domain_signals"] = {name: {"level": "unknown", "rationale": "", "evidence_status": "insufficient_information", "source_ids": []}
                                 for name in ("technical_complexity", "regulatory_exposure", "operational_complexity", "problem_clarity")}
    payload["quality_metadata"] = {"overall_confidence_level": "unknown", "evidence_coverage": "unknown",
                                    "missing_information": [], "assumptions": [], "research_limitations": [], "sources": []}
    with pytest.raises(ValueError, match="source"):
        MarketAnalysisV2.model_validate(payload)


def test_market_v2_rejects_unsourced_numeric_growth():
    payload = _valid_market_payload()
    payload.update({"schema_version": "2.0", "project_id": 1, "generated_at": "2026-12-01T00:00:00Z",
                    "model": "test", "research_status": "partial"})
    payload["market_analysis"]["growth_trends"]["yearly_series"] = [{
        "year": 2024, "classification": "historical_actual", "market_size": 100,
        "currency": "USD", "growth_rate_pct": 5, "source_ids": [],
    }]
    with pytest.raises(ValueError, match="Numeric growth observations require source references"):
        MarketAnalysisV2.model_validate(payload)


def _valid_market_payload():
    return {
        "market_analysis": {"summary": "", "target_market_description": "",
            "market_size": {"tam": None, "sam": None, "som": None, "cagr_pct": None},
            "growth_trends": {"trend_direction": "unknown", "yearly_series": [], "summary": ""},
            "opportunities": [], "challenges": [], "data_date_range": {"start_year": None, "end_year": None}},
        "competitor_analysis": {"status": "partial", "status_reason": "Limited evidence", "saturation_level": "unknown",
            "competitors": [], "comparisons": [], "differentiation_assessment": {"level": "unknown", "rationale": "",
                "source_ids": [], "evidence_status": "insufficient_information"}},
        "domain_signals": {name: {"level": "unknown", "rationale": "", "evidence_status": "insufficient_information", "source_ids": []}
            for name in ("technical_complexity", "regulatory_exposure", "operational_complexity", "problem_clarity")},
        "quality_metadata": {"overall_confidence_level": "low", "evidence_coverage": "low", "missing_information": [],
            "assumptions": [], "research_limitations": [], "sources": [{"source_id": "S1", "title": "Report",
                "publisher": "Example", "url": "https://example.org/report", "accessed_at": "2026-12-01T00:00:00Z",
                "supporting_excerpt": "Market evidence."}]},
    }


def test_market_generation_uses_actual_grounding_sources(monkeypatch):
    retrieval = SimpleNamespace(text="grounded text", candidates=[SimpleNamespace(grounding_metadata=SimpleNamespace(
        web_search_queries=["query"], grounding_chunks=[SimpleNamespace(web=SimpleNamespace(
            title="Report", uri="https://example.org/report", domain="Example"))],
        grounding_supports=[SimpleNamespace(grounding_chunk_indices=[0], segment=SimpleNamespace(text="Evidence"))]))])
    structured = _valid_market_payload()
    structured["market_analysis"]["market_size"]["tam"] = {"value": 10, "currency": "EUR", "methodology": "Published market estimate", "evidence_status": "source_verified", "source_ids": ["S1"]}
    class Models:
        def __init__(self): self.calls = 0
        def generate_content(self, **kwargs):
            self.calls += 1
            return retrieval if self.calls == 1 else SimpleNamespace(text=__import__("json").dumps(structured))
    models = Models()
    monkeypatch.setattr(gemini_service, "get_research_client", lambda: SimpleNamespace(models=models))
    result = gemini_service.generate_market_analysis_v2(SimpleNamespace(industry="Energy", known_competitors=["Submitted Co"]), 8)
    assert models.calls == 2
    assert str(result.quality_metadata.sources[0].url) == "https://example.org/report"
    assert result.market_analysis.market_size.tam.value_usd is None
    assert any("USD conversion unavailable" in item for item in result.market_analysis.market_size.tam.limitations)
    assert result.competitor_analysis.user_provided_competitors == ["Submitted Co"]
    assert result.market_analysis.market_size.sam is None
    assert result.market_analysis.market_size.som is None


def _grounded_retrieval(source_count):
    chunks = [SimpleNamespace(web=SimpleNamespace(
        title=f"Report {index}", uri=f"https://example.org/report-{index}", domain="Example"
    )) for index in range(source_count)]
    supports = [SimpleNamespace(
        grounding_chunk_indices=[index],
        segment=SimpleNamespace(text=f"Grounded evidence excerpt {index}."),
    ) for index in range(source_count)]
    return SimpleNamespace(text="Grounded evidence", candidates=[SimpleNamespace(
        grounding_metadata=SimpleNamespace(
            web_search_queries=["market research"], grounding_chunks=chunks, grounding_supports=supports
        )
    )])


def _generate_market_with_payload(monkeypatch, structured, source_count):
    retrieval = _grounded_retrieval(source_count)
    class Models:
        def __init__(self):
            self.calls = 0
        def generate_content(self, **_kwargs):
            self.calls += 1
            return retrieval if self.calls == 1 else SimpleNamespace(text=__import__("json").dumps(structured))
    monkeypatch.setattr(gemini_service, "get_research_client", lambda: SimpleNamespace(models=Models()))
    return gemini_service.generate_market_analysis_v2(SimpleNamespace(industry="Energy"), 8)


def _complete_research_payload():
    payload = _valid_market_payload()
    payload["market_analysis"]["market_size"]["tam"] = {
        "value": 100, "currency": "USD", "methodology": "Published market report",
        "evidence_status": "source_verified", "source_ids": ["S1"],
    }
    payload["market_analysis"]["growth_trends"] = {
        "trend_direction": "moderate_growth", "summary": "Sourced growth",
        "yearly_series": [{"year": 2024, "classification": "historical_actual",
                           "growth_rate_pct": 8, "source_ids": ["S1"]}],
    }
    for key in ("opportunities", "challenges"):
        payload["market_analysis"][key] = [{
            "title": f"Sourced {key}", "description": f"Evidence-backed {key}",
            "evidence_status": "source_verified", "source_ids": ["S1"],
        }]
    payload["competitor_analysis"].update({
        "status": "found", "competitors": [{"name": "Research Co", "competitor_type": "DIRECT",
            "positioning": "Sourced positioning", "source_ids": ["S2"], "verification_status": "verified"}],
        "differentiation_assessment": {"level": "moderate", "rationale": "Compared evidence",
            "source_ids": ["S2"], "evidence_status": "source_verified"},
    })
    payload["domain_signals"] = {
        name: {"level": "medium", "rationale": f"Sourced {name}",
               "evidence_status": "source_verified", "source_ids": ["S3"]}
        for name in ("technical_complexity", "regulatory_exposure", "operational_complexity", "problem_clarity")
    }
    return payload


def test_three_or_more_sources_with_no_section_evidence_are_not_complete(monkeypatch):
    result = _generate_market_with_payload(monkeypatch, _valid_market_payload(), 3)
    assert result.research_status == "unavailable"
    assert result.quality_metadata.evidence_coverage == "low"
    assert result.quality_metadata.missing_information


def test_adequate_section_evidence_marks_research_complete(monkeypatch):
    result = _generate_market_with_payload(monkeypatch, _complete_research_payload(), 3)
    assert result.research_status == "complete"
    assert result.quality_metadata.evidence_coverage == "high"


def test_partial_section_evidence_marks_research_partial(monkeypatch):
    payload = _valid_market_payload()
    payload["market_analysis"]["market_size"]["tam"] = {
        "value": 100, "currency": "USD", "methodology": "Published report",
        "evidence_status": "source_verified", "source_ids": ["S1"],
    }
    result = _generate_market_with_payload(monkeypatch, payload, 3)
    assert result.research_status == "partial"
    assert result.quality_metadata.evidence_coverage == "low"
    assert any("growth" in item.lower() for item in result.quality_metadata.missing_information)


def test_majority_section_evidence_marks_partial_research_medium(monkeypatch):
    payload = _valid_market_payload()
    payload["market_analysis"]["market_size"]["tam"] = {
        "value": 100, "currency": "USD", "methodology": "Published report",
        "evidence_status": "source_verified", "source_ids": ["S1"],
    }
    payload["market_analysis"]["growth_trends"] = {
        "trend_direction": "moderate_growth", "summary": "Sourced growth",
        "yearly_series": [{"year": 2024, "classification": "historical_actual",
                            "growth_rate_pct": 8, "source_ids": ["S1"]}],
    }
    payload["market_analysis"]["opportunities"] = [{
        "title": "Sourced opportunity", "description": "Evidence-backed opportunity",
        "evidence_status": "source_verified", "source_ids": ["S1"],
    }]
    payload["market_analysis"]["challenges"] = [{
        "title": "Sourced challenge", "description": "Evidence-backed challenge",
        "evidence_status": "source_verified", "source_ids": ["S1"],
    }]
    payload["competitor_analysis"].update({
        "status": "found", "competitors": [{"name": "Research Co", "competitor_type": "DIRECT",
            "source_ids": ["S2"], "verification_status": "verified"}],
    })
    result = _generate_market_with_payload(monkeypatch, payload, 3)
    assert result.research_status == "partial"
    assert result.quality_metadata.evidence_coverage == "medium"


def test_unsupported_numeric_growth_is_nulled_with_a_limitation(monkeypatch):
    payload = _valid_market_payload()
    payload["market_analysis"]["growth_trends"]["yearly_series"] = [{
        "year": 2024, "classification": "historical_estimate", "market_size": 50,
        "growth_rate_pct": 9, "source_ids": [],
    }]
    result = _generate_market_with_payload(monkeypatch, payload, 3)
    assert result.market_analysis.growth_trends.yearly_series == []
    assert any("Unsupported yearly" in item for item in result.quality_metadata.research_limitations)


def test_generated_growth_usd_value_is_deterministic(monkeypatch):
    payload = _valid_market_payload()
    payload["market_analysis"]["growth_trends"]["yearly_series"] = [{
        "year": 2024, "classification": "historical_actual", "market_size": 50,
        "currency": "EUR", "market_size_usd": 100, "growth_rate_pct": 9, "source_ids": ["S1"],
    }]
    result = _generate_market_with_payload(monkeypatch, payload, 1)
    observation = result.market_analysis.growth_trends.yearly_series[0]
    assert observation.market_size == 50
    assert observation.market_size_usd is None


def test_generator_downgrades_unsupported_qualitative_claims(monkeypatch):
    payload = _valid_market_payload()
    payload["market_analysis"]["opportunities"] = [{
        "title": "Unsupported opportunity", "description": "No supporting source was returned.",
        "evidence_status": "source_verified", "source_ids": [],
    }]
    payload["domain_signals"]["technical_complexity"] = {
        "level": "high", "rationale": "Generated but unsourced classification.",
        "evidence_status": "estimate", "source_ids": [],
    }
    result = _generate_market_with_payload(monkeypatch, payload, 3)
    finding = result.market_analysis.opportunities[0]
    signal = result.domain_signals.technical_complexity
    assert finding.evidence_status == "insufficient_information"
    assert finding.source_ids == []
    assert signal.level == "unknown"
    assert signal.evidence_status == "insufficient_information"
    assert signal.source_ids == []


def test_generator_rejects_nonexistent_source_ids(monkeypatch):
    payload = _valid_market_payload()
    payload["domain_signals"]["technical_complexity"] = {
        "level": "high", "rationale": "Sourced classification.",
        "evidence_status": "source_verified", "source_ids": ["NOT-IN-RESULT"],
    }
    with pytest.raises(RuntimeError, match="Market Analysis V2 generation failed"):
        _generate_market_with_payload(monkeypatch, payload, 3)


def test_grounding_excerpts_are_assigned_to_their_candidate_source():
    response = SimpleNamespace(candidates=[
        SimpleNamespace(grounding_metadata=SimpleNamespace(
            grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri="https://example.org/one", title="One"))],
            grounding_supports=[SimpleNamespace(grounding_chunk_indices=[0], segment=SimpleNamespace(text="Evidence for one"))],
        )),
        SimpleNamespace(grounding_metadata=SimpleNamespace(
            grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri="https://example.org/two", title="Two"))],
            grounding_supports=[SimpleNamespace(grounding_chunk_indices=[0], segment=SimpleNamespace(text="Evidence for two"))],
        )),
    ])
    sources, _ = gemini_service.extract_grounding_sources(response)
    by_url = {source["url"]: source["supporting_excerpt"] for source in sources}
    assert by_url["https://example.org/one"] == "Evidence for one"
    assert by_url["https://example.org/two"] == "Evidence for two"


def test_evidence_findings_require_real_sources_when_marked_supported():
    from services.ai_models import CompetitorComparison, EvidenceFinding

    with pytest.raises(ValueError, match="source"):
        EvidenceFinding(title="Market opportunity", description="External estimate", evidence_status="source_verified")
    with pytest.raises(ValueError, match="source"):
        EvidenceFinding(title="Market opportunity", description="External estimate", evidence_status="estimate")
    unsupported = EvidenceFinding(title="Market opportunity", description="Not established",
                                  evidence_status="insufficient_information")
    assert unsupported.source_ids == []
    with pytest.raises(ValueError, match="source"):
        CompetitorComparison(dimension="price", description="Sourced comparison")


def test_domain_signal_validation_accepts_supported_and_evidence_free_unknown():
    from services.ai_models import DomainSignal

    supported = DomainSignal(level="medium", rationale="Source describes technical integration.",
                             evidence_status="source_verified", source_ids=["S1"])
    unknown = DomainSignal(level="unknown", evidence_status="insufficient_information")
    assert supported.level == "medium"
    assert unknown.rationale == "" and unknown.source_ids == []


@pytest.mark.parametrize("rationale", [None, "", "   "])
def test_classified_domain_signal_requires_a_rationale(rationale):
    from services.ai_models import DomainSignal

    kwargs = {"level": "high", "evidence_status": "user_provided"}
    if rationale is not None:
        kwargs["rationale"] = rationale
    with pytest.raises(ValueError, match="rationale"):
        DomainSignal(**kwargs)


def test_domain_signal_rejects_invalid_level_and_unsourced_verified_status():
    from services.ai_models import DomainSignal

    with pytest.raises(ValueError):
        DomainSignal(level="extreme", rationale="Unsupported level", evidence_status="user_provided")
    with pytest.raises(ValueError, match="source"):
        DomainSignal(level="high", rationale="Sourced claim", evidence_status="source_verified")


def test_domain_signal_unknown_partial_state_allows_other_signals_to_be_verified():
    payload = _valid_market_payload()
    payload.update({"schema_version": "2.0", "project_id": 1, "generated_at": "2026-12-01T00:00:00Z",
                    "model": "test", "research_status": "partial"})
    payload["domain_signals"]["technical_complexity"] = {
        "level": "high", "rationale": "Source describes high integration complexity.",
        "evidence_status": "source_verified", "source_ids": ["S1"],
    }
    result = MarketAnalysisV2.model_validate(payload)
    assert result.domain_signals.technical_complexity.level == "high"
    assert result.domain_signals.regulatory_exposure.level == "unknown"
    assert result.market_analysis.market_size.tam is None


def test_sourced_qualitative_estimate_is_preserved_with_its_registry_reference():
    payload = _valid_market_payload()
    payload.update({"schema_version": "2.0", "project_id": 1, "generated_at": "2026-12-01T00:00:00Z",
                    "model": "test", "research_status": "partial"})
    payload["market_analysis"]["opportunities"] = [{
        "title": "Potential opportunity", "description": "Estimated demand signal",
        "evidence_status": "estimate", "source_ids": ["S1"],
    }]
    result = MarketAnalysisV2.model_validate(payload)
    assert result.market_analysis.opportunities[0].evidence_status == "estimate"
    assert result.market_analysis.opportunities[0].source_ids == ["S1"]


def test_growth_direction_and_saturation_require_sourced_context():
    from services.ai_models import CompetitorAnalysisV2, GrowthTrendsV2

    with pytest.raises(ValueError, match="growth trends require source references"):
        GrowthTrendsV2(trend_direction="high_growth")
    with pytest.raises(ValueError, match="Saturation classifications require sourced competitor evidence"):
        CompetitorAnalysisV2(status="found", saturation_level="high")


def test_estimated_domain_signal_requires_a_valid_registered_source():
    from services.ai_models import DomainSignal

    with pytest.raises(ValueError, match="source"):
        DomainSignal(level="medium", rationale="Estimated regulatory exposure.", evidence_status="estimate")
    payload = _valid_market_payload()
    payload.update({"schema_version": "2.0", "project_id": 1, "generated_at": "2026-12-01T00:00:00Z",
                    "model": "test", "research_status": "partial"})
    payload["domain_signals"]["technical_complexity"] = {
        "level": "medium", "rationale": "Estimated from retrieved evidence.",
        "evidence_status": "estimate", "source_ids": ["MISSING"],
    }
    with pytest.raises(ValueError, match="Unknown source reference"):
        MarketAnalysisV2.model_validate(payload)


def test_supported_historical_and_forecast_observations_remain_distinct():
    from services.ai_models import GrowthObservation

    actual = GrowthObservation(year=2023, classification="historical_actual", source_ids=["S1"])
    forecast = GrowthObservation(year=2026, classification="forecast", source_ids=["S1"])
    assert actual.classification == "historical_actual"
    assert forecast.classification == "forecast"


def test_empty_grounding_returns_unavailable_without_fabricated_sources(monkeypatch):
    class Models:
        def generate_content(self, **kwargs):
            return SimpleNamespace(text="Narrative without grounding metadata", candidates=[])
    monkeypatch.setattr(gemini_service, "get_research_client", lambda: SimpleNamespace(models=Models()))
    result = gemini_service.generate_market_analysis_v2(SimpleNamespace(industry="Energy"), 2)
    assert result.research_status == "unavailable"
    assert result.quality_metadata.sources == []
    assert result.competitor_analysis.status == "unavailable"


@pytest.mark.parametrize("bad_response", [SimpleNamespace(text="not json"), APIError(503, {"status": "UNAVAILABLE"})])
def test_market_generation_handles_malformed_and_failed_extraction(monkeypatch, bad_response):
    retrieval = SimpleNamespace(text="Grounded result", candidates=[SimpleNamespace(grounding_metadata=SimpleNamespace(
        grounding_chunks=[SimpleNamespace(web=SimpleNamespace(title="Report", uri="https://example.org", domain="Example"))],
        grounding_supports=[SimpleNamespace(grounding_chunk_indices=[0], segment=SimpleNamespace(text="Evidence"))],
        web_search_queries=["query"],
    ))])
    class Models:
        def __init__(self): self.calls = 0
        def generate_content(self, **_kwargs):
            self.calls += 1
            return retrieval if self.calls == 1 else bad_response
    monkeypatch.setattr(gemini_service, "get_research_client", lambda: SimpleNamespace(models=Models()))
    with pytest.raises((RuntimeError, APIError)):
        gemini_service.generate_market_analysis_v2(SimpleNamespace(industry="Energy"), 1)


def test_market_estimates_are_independently_nullable_and_usd_only_is_deterministic():
    evidence = {"methodology": "Published estimate", "evidence_status": "source_verified", "source_ids": ["S1"]}
    estimate = gemini_service.normalize_market_estimate({"value": 10, "currency": "EUR", **evidence})
    usd = gemini_service.normalize_market_estimate({"value": 10, "currency": "USD", **evidence})
    assert estimate.value == 10 and estimate.value_usd is None
    assert usd.value_usd == 10
    unsupported = gemini_service.normalize_market_estimate({"value": 10, "currency": "USD"})
    assert unsupported.value is None and unsupported.value_usd is None
    assert MarketAnalysisV2 is not None


def test_scoring_missing_new_inputs_stays_unknown():
    project = SimpleNamespace(project_type="Startup", budget=1000, budget_currency="USD", runway_months=None)
    result = feasibility.calculate_risk_v2(project, None)
    feasible = feasibility.calculate_feasibility_v2(project, None)
    assert result.overall_risk_score is None
    assert result.categories["financial"].score is None
    assert "target_launch_months" in result.categories["financial"].missing_information
    assert {"current_stage", "team_size", "founder_commitment"} <= set(result.categories["execution"].missing_information)
    assert {"team_size", "team_roles_covered", "founder_commitment"} <= set(
        feasible.assessment_metrics["team_capability"].missing_information
    )


def test_missing_runway_and_launch_fields_are_reported_individually():
    project = SimpleNamespace(runway_months=12, target_launch_months=None)
    risk = feasibility.calculate_risk_v2(project, None)
    feasible = feasibility.calculate_feasibility_v2(project, None)
    assert risk.categories["financial"].missing_information == [
        "target_launch_months", "secured funding / operating-cost evidence"
    ]
    assert feasible.assessment_metrics["financial_sustainability"].missing_information == [
        "target_launch_months", "secured funding, burn rate and costs"
    ]
    assert feasible.assessment_metrics["resource_availability"].missing_information[0] == "target_launch_months"


def test_risk_output_does_not_add_contract_external_aggregate_fields():
    result = feasibility.calculate_risk_v2(SimpleNamespace(), None)
    assert "aggregation_note" not in result.model_dump()


def test_risk_and_feasibility_aggregate_when_contract_inputs_support_coverage():
    project = SimpleNamespace(
        project_type="Startup", budget=5000, budget_currency="USD", runway_months=18,
        target_launch_months=6, current_stage="MVP", team_size=4,
        team_roles_covered=["Engineering", "Domain", "Sales/Marketing", "Operations"],
        founder_commitment="Full-time", business_model="SaaS",
        problem_being_solved="A clear customer problem", proposed_solution="A described solution",
    )
    market = {
        "schema_version": "2.0",
        "competitor_analysis": {"status": "found", "saturation_level": "moderate",
                                "competitors": [{"verification_status": "verified", "source_ids": ["s1"]}],
                                "differentiation_assessment": {"level": "strong", "source_ids": ["s1"]}},
        "domain_signals": {
            "technical_complexity": {"level": "medium", "evidence_status": "source_verified", "source_ids": ["s1"]},
            "regulatory_exposure": {"level": "low", "evidence_status": "source_verified", "source_ids": ["s1"]},
            "operational_complexity": {"level": "medium", "evidence_status": "source_verified", "source_ids": ["s1"]},
            "problem_clarity": {"level": "high", "evidence_status": "user_provided", "source_ids": []},
        },
        "market_analysis": {"growth_trends": {"trend_direction": "moderate_growth"}},
    }
    risk = feasibility.calculate_risk_v2(project, market)
    feasible = feasibility.calculate_feasibility_v2(project, market)
    assert risk.overall_risk_score is not None
    assert risk.scoring_coverage_pct >= 70
    assert feasible.feasibility_score is not None
    assert feasible.scoring_coverage_pct >= 75
    prediction = feasibility.calculate_success_prediction(risk, feasible)
    assert 5 <= prediction.success_probability <= 95
    assert prediction.calibrated is False


def test_market_queries_use_available_project_context():
    project = SimpleNamespace(industry="Energy", target_customers="B2B", geographic_scope="National",
                              location="India", problem_being_solved="Storage", proposed_solution="Battery",
                              business_model="Hardware")
    queries = gemini_service.build_research_queries(project)
    assert len(queries) >= 2
    assert any("India" in query for query in queries)


def test_assessment_requires_completed_compatible_v2():
    project = Project(project_name="Needs analysis")
    with pytest.raises(assessment_service.MarketAnalysisPrerequisiteError, match="completed MarketAnalysisV2"):
        assessment_service.build_assessment_v2(project, None)


def test_assessment_rejects_legacy_v1_market_row():
    project = Project(project_name="Legacy")
    with pytest.raises(assessment_service.MarketAnalysisPrerequisiteError, match="not compatible with schema version 2.0"):
        assessment_service.build_assessment_v2(project, {"market_analysis": {}})


def test_three_feasibility_metrics_can_pass_coverage_without_team(monkeypatch):
    project = SimpleNamespace(
        id=4, project_type="Startup", runway_months=18, target_launch_months=6,
        team_size=None, team_roles_covered=None, founder_commitment=None,
        competitors_status="unknown", known_competitors=[],
    )
    # Market retrieval contract supplies a sourced differentiator. Team is the only omitted metric.
    monkeypatch.setattr(assessment_service, "generate_swot_v2", lambda *_: {"strengths": [], "weaknesses": [], "opportunities": [], "threats": []})
    market = _valid_market_payload()
    market.update({"schema_version": "2.0", "project_id": 4, "generated_at": "2026-12-01T12:00:00Z", "model": "mock", "research_status": "partial"})
    market["competitor_analysis"].update({"status": "found", "differentiation_assessment": {"level": "moderate", "rationale": "Sourced", "source_ids": ["S1"], "evidence_status": "source_verified"}})
    result = assessment_service.build_assessment_v2(project, market)
    assert result.feasibility.feasibility_score is not None
    assert result.feasibility.scoring_coverage_pct == 75
    assert result.feasibility.assessment_metrics["team_capability"].score is None
    assert "team_capability" in result.feasibility.aggregation_note


def test_success_index_stays_null_when_aggregate_coverage_fails():
    project = SimpleNamespace(project_type="Startup")
    risk = feasibility.calculate_risk_v2(project, None)
    feasible = feasibility.calculate_feasibility_v2(project, None)
    result = feasibility.calculate_success_prediction(risk, feasible)
    assert result.success_probability is None
    assert result.interpretation == "heuristic_not_calibrated_probability"


def test_execution_does_not_score_unverified_problem_clarity():
    project = SimpleNamespace(current_stage="MVP", team_size=2, founder_commitment="Full-time")
    market = {"schema_version": "2.0", "domain_signals": {
        "problem_clarity": {"level": "high", "evidence_status": "insufficient_information", "source_ids": []}
    }}
    result = feasibility.calculate_risk_v2(project, market)
    assert result.categories["execution"].score == 42
    assert "problem_clarity signal" in result.categories["execution"].missing_information
    assert result.categories["execution"].status == "partially_assessed"


def test_all_risk_categories_use_documented_deterministic_mappings():
    project = SimpleNamespace(
        runway_months=12, target_launch_months=6, current_stage="Idea",
        founder_commitment="Full-time", team_size=1,
    )
    market = {"schema_version": "2.0",
        "competitor_analysis": {"status": "found", "saturation_level": "low",
            "competitors": [{"verification_status": "verified", "source_ids": ["s1"]}]},
        "market_analysis": {"growth_trends": {"trend_direction": "high_growth", "yearly_series": [{"source_ids": ["s1"]}]}},
        "domain_signals": {
            "technical_complexity": {"level": "high", "evidence_status": "source_verified", "source_ids": ["s1"]},
            "regulatory_exposure": {"level": "low", "evidence_status": "source_verified", "source_ids": ["s1"]},
            "operational_complexity": {"level": "high", "evidence_status": "source_verified", "source_ids": ["s1"]},
            "problem_clarity": {"level": "high", "evidence_status": "user_provided", "source_ids": []},
        }}
    result = feasibility.calculate_risk_v2(project, market)
    assert {key: item.score for key, item in result.categories.items()} == {
        "financial": 25, "market": 23, "technical": 80, "operational": 50, "execution": 50,
    }


def test_feasibility_metric_mappings_and_below_threshold_aggregate():
    project = SimpleNamespace(runway_months=12, target_launch_months=6, team_size=2,
                              team_roles_covered=["Engineering", "Domain"], founder_commitment="Full-time")
    market = {"schema_version": "2.0", "competitor_analysis": {
        "status": "found", "differentiation_assessment": {"level": "strong", "source_ids": ["s1"]}
    }}
    result = feasibility.calculate_feasibility_v2(project, market)
    assert result.assessment_metrics["financial_sustainability"].score == 75
    assert result.assessment_metrics["team_capability"].score == 63
    assert result.assessment_metrics["competitive_advantage"].score == 80
    assert result.assessment_metrics["resource_availability"].score == 63
    assert result.feasibility_score is not None

    project.runway_months = None
    sparse = feasibility.calculate_feasibility_v2(project, market)
    assert sparse.feasibility_score is None
    assert sparse.scoring_coverage_pct == 70


def test_runway_shorter_than_launch_is_high_risk_and_budget_is_not_used_as_funds():
    project = SimpleNamespace(runway_months=2, target_launch_months=6, budget=1_000_000,
                              budget_currency="USD", budget_status="available")
    risk = feasibility.calculate_risk_v2(project, None)
    feasible = feasibility.calculate_feasibility_v2(project, None)
    assert risk.categories["financial"].score == 90
    assert feasible.assessment_metrics["financial_sustainability"].score == 10


def test_user_competitor_conflict_requires_sourced_research():
    project = SimpleNamespace(competitors_status="none")
    no_sources = {"schema_version": "2.0", "competitor_analysis": {
        "status": "found", "competitors": [{"verification_status": "verified", "source_ids": []}]
    }}
    sourced = {"schema_version": "2.0", "competitor_analysis": {
        "status": "found", "competitors": [{"verification_status": "verified", "source_ids": ["S1"]}]
    }}
    assert feasibility.calculate_risk_v2(project, no_sources).categories["market"].score is None
    result = feasibility.calculate_risk_v2(project, sourced).categories["market"]
    assert result.score == 75
    assert result.evidence_refs == ["S1"]


def test_swot_v2_uses_valid_market_source_references(monkeypatch):
    from services import swot as swot_service

    points = [{"text": f"Project detail {index}", "evidence_refs": ["S1"], "evidence_status": "source_verified"}
              for index in range(3)]
    response = {name: points for name in ("strengths", "weaknesses", "opportunities", "threats")}
    class Models:
        def generate_content(self, **kwargs):
            assert "S1" in kwargs["contents"]
            return SimpleNamespace(text=__import__("json").dumps(response))
    monkeypatch.setattr(swot_service, "get_client", lambda: SimpleNamespace(models=Models()))
    market = _valid_market_payload()
    market["schema_version"] = "2.0"
    result = swot_service.generate_swot_v2(SimpleNamespace(project_name="Example"), market)
    assert result["threats"][0]["evidence_refs"] == ["S1"]


def test_swot_v2_context_preserves_market_sources_for_references():
    from services.swot import _market_context

    market = _valid_market_payload()
    market.update({"schema_version": "2.0", "quality_metadata": {
        **market["quality_metadata"], "overall_confidence_level": "medium"
    }, "domain_signals": {"technical_complexity": {"level": "medium"}}})
    context = _market_context(market)
    assert context["quality_metadata"]["sources"][0]["source_id"] == "S1"
    assert context["domain_signals"]["technical_complexity"]["level"] == "medium"
