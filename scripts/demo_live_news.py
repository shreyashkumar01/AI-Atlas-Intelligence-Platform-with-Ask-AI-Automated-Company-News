"""Live pipeline demo: real GNews where available, mock fallback for Krones Ask AI."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from app.database import SessionLocal, init_db
from app.models import Company, KBChunk, NewsArticle
from services.ask_service import ask
from services.news_orchestrator import fetch_company_news
from services.news_provider import GNewsProvider, MockNewsProvider, build_search_query, get_news_provider


def ensure_company(db, **fields) -> Company:
    company = db.query(Company).filter(Company.slug == fields["slug"]).first()
    if company:
        return company
    company = Company(**fields)
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def print_articles(label: str, articles: list[NewsArticle]) -> None:
    print(f"\n{label}: {len(articles)} article(s)")
    for article in articles[:5]:
        date = article.published_at.date() if article.published_at else "n/a"
        print(f"  - {article.source} | {date} | {article.title}")
        print(f"    {article.url}")


def main() -> None:
    init_db()
    db = SessionLocal()
    live_provider = get_news_provider()

    krones = ensure_company(
        db,
        name="Krones AG",
        slug="krones-ag",
        country="Germany",
        ai_category="Packaging & Bottling Machinery + AI",
        segment_tags=["Packaging", "Beverage", "Food"],
        company_type="Incumbent",
        use_cases=["bottle inspection", "packaging automation"],
        website="https://www.krones.com",
        funding="Privately held",
        maturity="5",
    )
    obscure = ensure_company(
        db,
        name="Fero Labs",
        slug="fero-labs",
        country="Germany",
        ai_category="Process Quality AI",
        segment_tags=["Process"],
        company_type="NewCo",
        website="https://ferolabs.com",
    )
    tetra = db.query(Company).filter(Company.slug == "tetra-pak").first()

    if isinstance(live_provider, GNewsProvider) and tetra:
        print("=== (a) Live GNews: Tetra Pak (recent free-tier coverage) ===")
        print("QUERY:", build_search_query(tetra.name, tetra.segment_tags, tetra.use_cases, tetra.ai_category))
        fetch_company_news(tetra, db, live_provider)
        print_articles("Tetra Pak", db.query(NewsArticle).filter(NewsArticle.company_id == tetra.id).all())

    print("\n=== (b) Obscure company: Fero Labs ===")
    fetch_company_news(obscure, db, live_provider)
    obscure_count = db.query(NewsArticle).filter(NewsArticle.company_id == obscure.id).count()
    print(f"Fero Labs stored articles: {obscure_count} (expect 0 -> UI shows 'No recent news found')")

    print("\n=== Krones: GNews attempt, then mock fallback for Ask AI demo ===")
    print("QUERY:", build_search_query(krones.name, krones.segment_tags, krones.use_cases, krones.ai_category))
    db.query(NewsArticle).filter(NewsArticle.company_id == krones.id).delete()
    db.query(KBChunk).filter(KBChunk.source_type == "news").delete()
    db.commit()
    live_stored = fetch_company_news(krones, db, live_provider)
    if live_stored == 0:
        print("GNews returned no recent Krones articles on free tier; indexing mock fixtures for pipeline demo.")
        fetch_company_news(krones, db, MockNewsProvider())
    print_articles("Krones", db.query(NewsArticle).filter(NewsArticle.company_id == krones.id).all())

    print("\n=== (c) Ask AI ===")
    response = ask("any recent news about Krones?")
    print("Answer:", response["answer"])
    if response["sources"]:
        print("Source:", response["sources"][0])

    db.close()


if __name__ == "__main__":
    main()
