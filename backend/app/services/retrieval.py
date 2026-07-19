"""
Retrieval layer. `retrieve()` is what ask_service.py and discovery.py call to
pull grounding context. Hybrid = semantic (embedding cosine similarity) +
lexical (keyword/substring match), merged and re-ranked, because exact
company names matter more here than open-domain semantic similarity: a
question like "What is Krones' maturity score?" needs the Krones chunk to
win even if the embedding model doesn't score it as the single closest match.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..models import KBChunk
from .embeddings import get_embedder, unpack_embedding, cosine_sim

_WORD_RE = re.compile(r"[a-zA-Z0-9]+")


@dataclass
class RetrievedChunk:
    id: int
    source_type: str
    source_id: int
    content: str
    metadata: dict
    score: float
    match_reason: str  # "semantic" | "keyword" | "both"


def _keyword_score(query: str, content: str) -> float:
    q_tokens = set(_WORD_RE.findall(query.lower()))
    c_tokens = set(_WORD_RE.findall(content.lower()))
    if not q_tokens:
        return 0.0
    overlap = q_tokens & c_tokens
    # weight longer/more distinctive tokens more (crude but effective: names,
    # numbers, and technical terms tend to be longer than stopwords)
    weighted_overlap = sum(len(t) for t in overlap)
    weighted_total = sum(len(t) for t in q_tokens) or 1
    return weighted_overlap / weighted_total


def retrieve(db: Session, query: str, k: int = 8,
             source_types: list[str] | None = None,
             semantic_weight: float = 0.6,
             keyword_weight: float = 0.4) -> list[RetrievedChunk]:
    """Embed the query, score every candidate chunk by a weighted blend of
    cosine similarity and keyword overlap, and return the top-k.

    This does a full scan over kb_chunks. Fine for a dataset of this size
    (hundreds to low thousands of chunks); documented in architecture.md as a
    scale limit -- swap in pgvector's ANN index or a proper inverted index
    for a larger corpus without changing this function's signature.
    """
    embedder = get_embedder()
    q_vec = embedder.embed(query)

    q = db.query(KBChunk)
    if source_types:
        q = q.filter(KBChunk.source_type.in_(source_types))
    chunks = q.all()

    scored: list[RetrievedChunk] = []
    for chunk in chunks:
        vec = unpack_embedding(chunk.embedding)
        sem_score = cosine_sim(q_vec, vec)
        kw_score = _keyword_score(query, chunk.content)
        blended = semantic_weight * sem_score + keyword_weight * kw_score

        if sem_score > 0.15 and kw_score > 0.15:
            reason = "both"
        elif kw_score >= sem_score:
            reason = "keyword"
        else:
            reason = "semantic"

        scored.append(RetrievedChunk(
            id=chunk.id, source_type=chunk.source_type, source_id=chunk.source_id,
            content=chunk.content, metadata=chunk.chunk_metadata or {},
            score=blended, match_reason=reason,
        ))

    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:k]
