from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import SessionLocal, init_db
from app.models import Company, KBChunk, NewsArticle
from services.ask_service import ask
from services.news_orchestrator import fetch_company_news
from services.news_provider import MockNewsProvider, filter_articles
from services.retrieval import retrieve

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_news_pipeline")


def _ensure_krones(db) -> Company:
    company = db.query(Company).filter(Company.slug == "krones-ag").first()
    if company:
        return company
    company = Company(
        name="Krones AG",
        slug="krones-ag",
        country="Germany",
        ai_category="Packaging & Bottling Machinery + AI",
        segment_tags=["Packaging", "Beverage", "Food"],
        company_type="Incumbent",
        use_cases=["bottle inspection", "predictive maintenance", "packaging automation"],
        customers=["Warsteiner", "Krombacher"],
        website="https://www.krones.com",
        funding="Privately held",
        maturity="5",
    )
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def run_pipeline_test() -> None:
    init_db()
    db = SessionLocal()
    provider = MockNewsProvider()

    krones = _ensure_krones(db)
    obscure = db.query(Company).filter(Company.slug == "fero-labs").first()
    if obscure is None:
        obscure = Company(
            name="Fero Labs",
            slug="fero-labs",
            country="Germany",
            ai_category="Process Quality AI",
            segment_tags=["Process"],
            company_type="NewCo",
            website="https://ferolabs.com",
        )
        db.add(obscure)
        db.commit()
        db.refresh(obscure)

    print("\n[TEST A] Mock provider relevance + dedup for Krones AG")
    raw = provider.fetch(krones.name)
    filtered = filter_articles(krones.name, krones.website, raw)
    print(f"  raw={len(raw)} filtered={len(filtered)}")
    assert len(filtered) == 2, f"Expected 2 on-topic articles, got {len(filtered)}"
    assert all("krones" in (a["title"] + a["description"]).lower() for a in filtered)

    db.query(NewsArticle).filter(NewsArticle.company_id == krones.id).delete()
    db.query(KBChunk).filter(KBChunk.source_type == "news").delete()
    db.commit()

    stored = fetch_company_news(krones, db, provider, use_llm_filter=False)
    articles = db.query(NewsArticle).filter(NewsArticle.company_id == krones.id).all()
    print(f"  stored={stored} db_rows={len(articles)}")
    for article in articles:
        print(f"    - {article.source} | {article.title}")
    assert stored == 2

    print("\n[TEST B] Obscure company returns honest empty state")
    stored_obscure = fetch_company_news(obscure, db, provider, use_llm_filter=False)
    obscure_articles = db.query(NewsArticle).filter(NewsArticle.company_id == obscure.id).all()
    print(f"  stored={stored_obscure} db_rows={len(obscure_articles)}")
    assert stored_obscure == 0
    assert len(obscure_articles) == 0

    print("\n[TEST C] Ask AI retrieves cited news chunk")
    chunks = retrieve("any recent news about Krones?", k=5, source_types=["news"])
    print(f"  retrieved_news_chunks={len(chunks)}")
    assert chunks, "Expected indexed news chunk"
    assert chunks[0]["metadata"].get("company_slug") == "krones-ag"

    response = ask("any recent news about Krones?")
    print(f"  answer={response['answer']}")
    assert "krones" in response["answer"].lower()
    assert response["sources"]

    print("\nAll news pipeline tests passed.")
    db.close()


if __name__ == "__main__":
    run_pipeline_test()
