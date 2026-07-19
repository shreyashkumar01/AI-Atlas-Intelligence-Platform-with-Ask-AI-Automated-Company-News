"""
The knowledge base layer. `upsert_chunk()` is the ONLY function anything in
this codebase uses to write to kb_chunks. Ingestion, news fetching, discovery
approval, and manual edits all call this and nothing else -- that's what
makes "no rebuild" incremental indexing true rather than aspirational.
"""
from sqlalchemy.orm import Session

from ..models import KBChunk
from .embeddings import get_embedder, pack_embedding


def upsert_chunk(db: Session, source_type: str, source_id: int, content: str,
                  metadata: dict | None = None) -> KBChunk:
    """Embed `content` and upsert it as the chunk for (source_type, source_id).

    Natural key = (source_type, source_id): a company/problem/sector has
    exactly one chunk (records are small -- see Phase 2 chunking note), and a
    news article has exactly one chunk. Re-calling this for the same key
    re-embeds just that one row; nothing else in kb_chunks is touched.
    """
    embedder = get_embedder()
    vector = embedder.embed(content)
    blob = pack_embedding(vector)

    existing = (
        db.query(KBChunk)
        .filter(KBChunk.source_type == source_type, KBChunk.source_id == source_id)
        .one_or_none()
    )
    if existing:
        existing.content = content
        existing.embedding = blob
        existing.chunk_metadata = metadata or {}
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    chunk = KBChunk(
        source_type=source_type,
        source_id=source_id,
        content=content,
        embedding=blob,
        chunk_metadata=metadata or {},
    )
    db.add(chunk)
    db.commit()
    db.refresh(chunk)
    return chunk


def delete_chunk(db: Session, source_type: str, source_id: int) -> None:
    (
        db.query(KBChunk)
        .filter(KBChunk.source_type == source_type, KBChunk.source_id == source_id)
        .delete()
    )
    db.commit()


# --------------------------------------------------------------------------
# Document rendering: one natural-language paragraph per row, with every
# field included VERBATIM. This is what makes round-trip fidelity possible --
# if an exact CSV value isn't in the rendered text, Ask AI cannot return it
# exactly, no matter how good retrieval is.
# --------------------------------------------------------------------------

def render_company_document(c) -> str:
    tags = ", ".join(c.segment_tags or [])
    uses = ", ".join(c.use_cases or [])
    customers = ", ".join(c.top_german_customers or [])
    return (
        f"{c.name} is a company headquartered/operating in {c.country or 'unknown country'}"
        f"{(' (' + c.germany_presence + ')') if c.germany_presence else ''}. "
        f"Company type: {c.company_type or 'unknown'}. "
        f"Segment tags: {tags or 'none listed'}. "
        f"AI category: {c.ai_category or 'unknown'}. "
        f"AI use cases: {uses or 'none listed'}. "
        f"Top German customers: {customers or 'none listed'}. "
        f"Funding: {c.funding or 'unknown'}. "
        f"Estimated revenue: {c.estimated_revenue or 'unknown'}. "
        f"Maturity: {c.maturity if c.maturity is not None else 'unknown'}/5. "
        f"Deployment evidence: {c.deployment_evidence or 'none listed'}. "
        f"Website: {c.website or 'unknown'}."
    )


def render_problem_document(p) -> str:
    affected = ", ".join(p.affected_german_companies or [])
    return (
        f"Problem category: {p.category}. Severity: {p.severity}/5. "
        f"AI solution use case: {p.ai_solution_use_case or 'none listed'}. "
        f"Affected German companies: {affected or 'none listed'}. "
        f"Financial impact: {p.financial_impact or 'unknown'}. "
        f"Regulatory triggers: {p.regulatory_triggers or 'none'}."
    )


def render_sector_document(s) -> str:
    key_companies = ", ".join(s.key_german_companies or [])
    return (
        f"Sector: {s.segment_name}. Definition: {s.definition or 'none provided'}. "
        f"Key German companies: {key_companies or 'none listed'}. "
        f"AI adoption level: {s.ai_adoption or 'unknown'}. "
        f"Market size: {s.market_size or 'unknown'}. "
        f"Regulatory complexity: {s.regulatory_complexity or 'unknown'}. "
        f"Primary AI entry point: {s.primary_ai_entry_point or 'unknown'}."
    )


def render_news_document(article, company_name: str) -> str:
    return (
        f"News about {company_name}: \"{article.headline}\". "
        f"Source: {article.source or 'unknown'}. "
        f"Published: {article.published_at.isoformat() if article.published_at else 'unknown date'}. "
        f"Summary: {article.summary or 'no summary available'}. "
        f"URL: {article.url}."
    )
