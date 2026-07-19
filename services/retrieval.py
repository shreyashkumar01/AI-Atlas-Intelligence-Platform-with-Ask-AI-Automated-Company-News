from __future__ import annotations

import math
from typing import Any

import numpy as np
from sqlalchemy import func

from app.models import KBChunk
from app.database import SessionLocal
from services.kb import embedder


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if a.size == 0 or b.size == 0:
        return 0.0
    dot = float(np.dot(a, b))
    denom = math.sqrt(float(np.dot(a, a))) * math.sqrt(float(np.dot(b, b)))
    if denom == 0:
        return 0.0
    return dot / denom


def retrieve(query: str, k: int = 8, source_types: list[str] | None = None) -> list[dict[str, Any]]:
    session = SessionLocal()
    try:
        query_obj = session.query(KBChunk)
        if source_types:
            query_obj = query_obj.filter(KBChunk.source_type.in_(source_types))

        chunks = query_obj.all()
        if not embedder._fitted:
            corpus = [chunk.content for chunk in chunks]
            embedder.fit(corpus + [query])

        query_vector = np.array(embedder.embed(query), dtype=float)
        query_lower = query.lower()
        ranked: list[dict[str, Any]] = []

        for chunk in chunks:
            embedding_vector = np.array(embedder.embed(chunk.content), dtype=float)
            semantic_score = _cosine_similarity(query_vector, embedding_vector)
            content_lower = (chunk.content or "").lower()
            exact_phrase_bonus = 1.0 if query_lower in content_lower else 0.0
            token_overlap = len(set(query_lower.split()) & set(content_lower.split()))
            keyword_bonus = 0.15 * token_overlap + exact_phrase_bonus * 0.25
            combined_score = semantic_score + keyword_bonus

            ranked.append(
                {
                    "source_type": chunk.source_type,
                    "source_id": chunk.source_id,
                    "content": chunk.content,
                    "metadata": chunk.chunk_metadata or {},
                    "score": combined_score,
                }
            )

        ranked.sort(key=lambda item: item["score"], reverse=True)
        return ranked[:k]
    finally:
        session.close()
