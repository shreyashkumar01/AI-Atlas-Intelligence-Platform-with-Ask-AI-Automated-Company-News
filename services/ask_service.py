from __future__ import annotations

import os
from typing import Any

from app.database import SessionLocal
from app.models import Company, Problem, Sector, KBChunk
from services.kb import render_company_document, render_problem_document, render_sector_document
from services.llm import LLMClient
from services.retrieval import retrieve


def _title_for_source(source_type: str, source_id: str, metadata: dict[str, Any] | None = None) -> str:
    metadata = metadata or {}
    if source_type == "news":
        return metadata.get("title") or "News article"
    if source_type == "company":
        return metadata.get("company_name") or source_id.replace("company:", "").replace("-", " ").title()
    if source_type == "problem":
        return metadata.get("problem_statement") or source_id
    if source_type == "sector":
        return metadata.get("sector_name") or source_id
    return source_id


def _url_for_source(source_type: str, source_id: str, metadata: dict[str, Any] | None = None) -> str | None:
    metadata = metadata or {}
    if source_type == "news":
        return metadata.get("url")
    if source_type == "company":
        company_slug = metadata.get("company_slug") or source_id.replace("company:", "")
        return f"/companies/{company_slug}"
    if source_type == "problem":
        return f"/problems/{source_id.replace('problem:', '')}"
    if source_type == "sector":
        return f"/sectors/{metadata.get('sector_slug') or source_id.replace('sector:', '')}"
    return None


def build_context(chunks: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    context_lines = []
    sources = []
    for idx, chunk in enumerate(chunks, start=1):
        marker = f"[S{idx}]"
        title = _title_for_source(chunk["source_type"], chunk["source_id"], chunk.get("metadata"))
        url = _url_for_source(chunk["source_type"], chunk["source_id"], chunk.get("metadata"))
        context_lines.append(f"{marker} SourceType={chunk['source_type']} SourceId={chunk['source_id']} Title={title}\n{chunk['content']}")
        sources.append({"marker": marker, "source_type": chunk["source_type"], "source_id": chunk["source_id"], "title": title, "url_or_slug": url or chunk["source_id"]})
    context = "\n\n".join(context_lines)
    return context, sources


def ask(question: str, llm_client: LLMClient | None = None) -> dict[str, Any]:
    llm_client = llm_client or LLMClient()
    chunks = retrieve(question, k=8)
    context, sources = build_context(chunks)

    system_prompt = (
        "You are an evidence-grounded assistant. Answer ONLY from the provided context. "
        "Do not use general knowledge or assumptions. When the answer is not present in the retrieved context, "
        "reply exactly 'I don't have that information in my knowledge base.' "
        "Insert inline citation markers like [S1], [S2] in the answer whenever you use a source."
    )
    user_prompt = f"Context:\n{context}\n\nQuestion: {question}"
    answer = llm_client.generate(system_prompt, user_prompt)
    return {"answer": answer, "sources": sources}
