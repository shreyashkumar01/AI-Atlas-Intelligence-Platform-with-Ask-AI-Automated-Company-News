"""
Ask AI (assessment brief Section 3.4 / Phase 3). This is the single most
important prompt in the project (per the brief) -- it must answer only from
retrieved context, cite inline as [S#], and refuse honestly when the answer
isn't present.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Company, Problem, NewsArticle
from .retrieval import retrieve, RetrievedChunk
from . import llm

REFUSAL_TEXT = "I don't have that information in my knowledge base."

# NO_CONTEXT_MARKER is a sentinel used only so the offline mock LLM (see
# services/llm.py) can deterministically exercise the refusal path in tests.
# The real Claude model ignores it; the refusal instruction below is what
# actually drives real-model behavior.
SYSTEM_PROMPT = """You are Ask AI, the grounded assistant inside the AI Atlas platform.

You will be given a QUESTION and a set of numbered SOURCES, each looking like:
[S1] <content> [S2] <content> ...

Rules you must follow exactly:
1. Answer using ONLY the information in the provided SOURCES. Never use your
   own general knowledge, training data, or assumptions about companies,
   even if you believe you know the answer -- if it is not in the sources,
   treat it as unknown.
2. Every factual claim in your answer must be immediately followed by the
   citation marker(s) of the source(s) it came from, e.g. "Krones' maturity
   score is 5/5 [S1]."
3. Synthesize a natural-language answer; do not just dump raw source text.
4. If the SOURCES do not contain the answer, reply with EXACTLY this
   sentence and nothing else: "I don't have that information in my knowledge base."
   NO_CONTEXT_MARKER
5. Never guess, hedge with a plausible-sounding fabrication, or answer partially
   from sources and partially from general knowledge -- it is entirely one or the other.
"""


def _title_for(chunk: RetrievedChunk, db: Session) -> tuple[str, str]:
    """Returns (title, url_or_slug) for citation rendering."""
    if chunk.source_type == "company":
        c = db.query(Company).get(chunk.source_id)
        return (c.name if c else "Unknown company", (c.slug if c else str(chunk.source_id)))
    if chunk.source_type == "problem":
        p = db.query(Problem).get(chunk.source_id)
        return (p.category if p else "Unknown problem", str(chunk.source_id))
    if chunk.source_type == "sector":
        return (chunk.metadata.get("segment_name", "Sector"), str(chunk.source_id))
    if chunk.source_type == "news":
        return (chunk.metadata.get("headline", "News article"), chunk.metadata.get("url", ""))
    return ("Unknown source", str(chunk.source_id))


def ask(db: Session, question: str, k: int = 8) -> dict:
    chunks = retrieve(db, question, k=k)

    if not chunks:
        return {"answer": REFUSAL_TEXT, "sources": []}

    labelled = []
    for i, chunk in enumerate(chunks, start=1):
        marker = f"S{i}"
        labelled.append((marker, chunk))

    context_block = "\n\n".join(f"[{marker}] {chunk.content}" for marker, chunk in labelled)

    # NO_CONTEXT_MARKER is appended here purely so the offline mock LLM can
    # recognise "there is genuinely no relevant context" vs "there is context,
    # answer from it" -- see llm.py. It has no effect on the real Claude call.
    low_relevance = all(c.score < 0.12 for _, c in labelled)
    user_prompt = f"SOURCES:\n{context_block}\n\nQuestion: {question}"
    if low_relevance:
        user_prompt += "\n\nNO_CONTEXT_MARKER"

    raw_answer = llm.complete(SYSTEM_PROMPT, user_prompt)

    if raw_answer.strip() == REFUSAL_TEXT:
        return {"answer": REFUSAL_TEXT, "sources": []}

    # Only attach citations for markers the model actually used, so the UI
    # doesn't show sources that weren't cited in the text.
    used_sources = []
    for marker, chunk in labelled:
        if f"[{marker}]" in raw_answer:
            title, url_or_slug = _title_for(chunk, db)
            used_sources.append({
                "marker": marker,
                "source_type": chunk.source_type,
                "source_id": chunk.source_id,
                "title": title,
                "url_or_slug": url_or_slug,
            })

    return {"answer": raw_answer, "sources": used_sources}
