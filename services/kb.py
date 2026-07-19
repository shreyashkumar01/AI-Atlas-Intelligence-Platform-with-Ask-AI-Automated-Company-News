from __future__ import annotations

from typing import Any

from sqlalchemy import func

from app.database import SessionLocal
from app.models import KBChunk
from services.embedder import LocalTFIDFEmbedder

embedder = LocalTFIDFEmbedder()


def render_company_document(company: Any) -> str:
    parts = [
        f"{company.name} is a company in {company.country or 'unknown'}.",
        f"AI category: {company.ai_category or 'n/a'}.",
        f"Segment tags: {', '.join(company.segment_tags or []) or 'n/a'}.",
        f"Germany presence: {company.germany_presence or 'n/a'}.",
        f"Company type: {company.company_type or 'n/a'}.",
        f"Use cases: {', '.join(company.use_cases or []) or 'n/a'}.",
        f"Top Germany customers: {', '.join(company.customers or []) or 'n/a'}.",
        f"Funding: {company.funding or 'n/a'}.",
        f"Estimated revenue: {company.est_revenue or 'n/a'}.",
        f"Maturity: {company.maturity or 'n/a'}.",
        f"Deployment evidence: {company.deployment_evidence or 'n/a'}.",
        f"Website: {company.website or 'n/a'}.",
    ]
    return " ".join(parts)


def render_problem_document(problem: Any) -> str:
    parts = [
        f"Problem: {problem.problem_statement or 'n/a'}.",
        f"Category: {problem.category or 'n/a'}.",
        f"Segment tags: {', '.join(problem.seg_tags or []) or 'n/a'}.",
        f"VC stage: {problem.vc_stage or 'n/a'}.",
        f"Severity: {problem.severity or 'n/a'}.",
        f"AI use case solution: {problem.ai_use_case_solution or 'n/a'}.",
        f"Affected Germany companies: {problem.affected_germany_companies or 'n/a'}.",
        f"Financial impact: {problem.financial_impact or 'n/a'}.",
        f"Regulatory trigger: {problem.regulatory_trigger or 'n/a'}.",
        f"Problem type: {problem.problem_type or 'n/a'}.",
    ]
    return " ".join(parts)


def render_sector_document(sector: Any) -> str:
    parts = [
        f"Sector: {sector.segment_name or 'n/a'}.",
        f"Definition: {sector.definition or 'n/a'}.",
        f"Key Germany companies: {', '.join(sector.key_germany_companies or []) or 'n/a'}.",
        f"AI adoption: {sector.ai_adoption or 'n/a'}.",
        f"DE market size: {sector.de_market_size or 'n/a'}.",
        f"Regulatory complexity: {sector.regulatory_complexity or 'n/a'}.",
        f"Platform priority: {sector.platform_priority or 'n/a'}.",
        f"Primary AI entry point: {sector.primary_ai_entry_point or 'n/a'}.",
    ]
    return " ".join(parts)


def upsert_chunk(session, source_type: str, source_id: str, content: str, metadata: dict[str, Any] | None = None) -> KBChunk:
    metadata = metadata or {}

    existing = session.query(KBChunk).filter(KBChunk.source_type == source_type, KBChunk.source_id == source_id).first()
    if not embedder._fitted:
        all_texts = [row.content for row in session.query(KBChunk).all()]
        if all_texts:
            embedder.fit(all_texts + [content])
        else:
            embedder.fit([content])

    embedding = embedder.embed(content)
    if existing is None:
        chunk = KBChunk(source_type=source_type, source_id=source_id, content=content, embedding=embedding, chunk_metadata=metadata)
        session.add(chunk)
        session.flush()
        return chunk

    existing.content = content
    existing.embedding = embedding
    existing.chunk_metadata = metadata
    session.flush()
    return existing
