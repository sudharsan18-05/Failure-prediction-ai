import re
from typing import Any

from services.gemini_service import research_question
from services.milestone3_agents.shared import AgentState, ResearchClaim, ResearchOutput, ResearchSource


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", text.casefold()) if len(word) > 3}


def _existing_evidence(question: str, market: dict[str, Any] | None) -> tuple[list[ResearchClaim], list[ResearchSource]]:
    if not isinstance(market, dict) or market.get("schema_version") != "2.0":
        return [], []
    quality = market.get("quality_metadata") or {}
    sources = {item.get("source_id"): item for item in quality.get("sources", []) if item.get("source_id")}
    question_terms = _tokens(question)
    claims: list[ResearchClaim] = []
    used: set[str] = set()

    def add(text: str, refs: list[str]) -> None:
        valid = [ref for ref in refs if ref in sources and (sources[ref].get("supporting_excerpt") or "").strip()]
        if not text.strip() or not valid:
            return
        evidence_text = " ".join(sources[ref].get("supporting_excerpt") or "" for ref in valid)
        if question_terms and not (question_terms & _tokens(text + " " + evidence_text)):
            return
        claims.append(ResearchClaim(claim=text.strip(), source_ids=valid))
        used.update(valid)

    block = market.get("market_analysis") or {}
    for field in ("summary",):
        add(block.get(field) or "", [])
    trends = block.get("growth_trends") or {}
    add(trends.get("summary") or "", [ref for row in trends.get("yearly_series", []) for ref in row.get("source_ids", [])])
    for section in ("opportunities", "challenges"):
        for finding in block.get(section, []):
            if finding.get("evidence_status") in {"source_verified", "estimate"}:
                add(finding.get("description") or finding.get("title", ""), finding.get("source_ids", []))
    competitors = market.get("competitor_analysis") or {}
    for competitor in competitors.get("competitors", []):
        add(" ".join(filter(None, (competitor.get("name"), competitor.get("product_or_service"),
                                   competitor.get("positioning")))), competitor.get("source_ids", []))
    domain = market.get("domain_signals") or {}
    for name, signal in domain.items():
        if signal.get("level") != "unknown":
            add(f"{name.replace('_', ' ')}: {signal.get('rationale', '')}", signal.get("source_ids", []))
    return claims, [ResearchSource.model_validate(sources[ref]) for ref in used]


def research_agent(question: str, project_context: dict[str, Any], market_analysis: dict[str, Any] | None) -> ResearchOutput:
    claims, sources = _existing_evidence(question, market_analysis)
    if claims:
        return ResearchOutput(answer=" ".join(claim.claim for claim in claims), claims=claims,
                              sources_used=sources,
                              limitations=["Source freshness was not independently checked; review published/access dates before relying on time-sensitive facts."],
                              status="complete")

    try:
        answer = research_question(question, project_context)
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Gemini returned an empty research answer.")
    except Exception:
        return ResearchOutput(answer="Research generation failed.",
                              missing_information=["Question-specific answer"],
                              limitations=["Ordinary Gemini generation failed; no external research was performed."],
                              status="error")
    return ResearchOutput(answer=f"AI-generated, unverified: {answer}",
                          missing_information=["Independent external verification and citations"],
                          limitations=["This answer was generated without web search and has not been externally verified."],
                          status="ungrounded")


def research_node(state: AgentState) -> AgentState:
    result = research_agent(state.get("question", ""), state.get("project_context") or {}, state.get("market_analysis"))
    return {"agent_output": result, "agent_status": "error" if result.status == "error" else "complete",
            "errors": [result.answer] if result.status == "error" else []}
