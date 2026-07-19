from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import Company, NewsArticle
from services.kb import upsert_chunk
from services.llm import LLMClient
from services.news_provider import (
    NewsProvider,
    NewsProviderError,
    RateLimitError,
    _is_near_duplicate_title,
    _strip_legal_suffix,
    _title_signature,
    build_search_query,
    filter_articles,
)

logger = logging.getLogger(__name__)


def _parse_published_at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


def _company_context(company: Company) -> str:
    parts = [
        company.ai_category or "",
        ", ".join(str(tag) for tag in (company.segment_tags or [])),
        ", ".join(str(item) for item in (company.use_cases or [])),
    ]
    return " ".join(part for part in parts if part).strip()


def _fetch_articles(provider: NewsProvider, company: Company, query: str) -> list[dict[str, Any]]:
    fallback_query = (
        f'"{_strip_legal_suffix(company.name)}" AND (food OR beverage OR packaging OR AI)'
    )
    for candidate in (query, fallback_query):
        try:
            articles = provider.fetch(
                company_name=company.name,
                company_domain=company.website,
                query=candidate,
            )
            if articles:
                return articles
        except RateLimitError:
            logger.error("Rate limit while fetching news for %s; backing off", company.name)
            return []
        except NewsProviderError as exc:
            logger.warning("News provider error for %s with query=%s: %s", company.name, candidate, exc)
        except Exception as exc:
            logger.exception("Unexpected news fetch failure for %s: %s", company.name, exc)
            return []
    return []


def check_llm_relevance(
    company_name: str,
    title: str,
    summary: str,
    company_description: str | None = None,
    llm_client: LLMClient | None = None,
) -> bool:
    if not os.getenv("ANTHROPIC_API_KEY"):
        return True

    llm_client = llm_client or LLMClient()
    context = company_description or "a food and beverage technology company"
    system_prompt = (
        "You classify whether a news article is about a specific company. "
        "Reply with exactly YES or NO."
    )
    user_prompt = (
        f"Is this article about the company {company_name}, which does {context}?\n"
        f"Title: {title}\n"
        f"Summary: {summary}\n"
        "Answer YES only if the article is clearly about this company's business, products, or operations."
    )
    try:
        answer = llm_client.generate(system_prompt, user_prompt).strip().upper()
        return answer.startswith("YES")
    except Exception as exc:
        logger.warning("LLM relevance check failed for %s: %s", company_name, exc)
        return True


def fetch_company_news(
    company: Company,
    db: Session,
    provider: NewsProvider,
    use_llm_filter: bool = False,
) -> int:
    query = build_search_query(
        company.name,
        segment_tags=company.segment_tags,
        use_cases=company.use_cases,
        ai_category=company.ai_category,
    )
    company_domain = company.website
    company_description = _company_context(company)

    raw_articles = _fetch_articles(provider, company, query)

    if not raw_articles:
        logger.info("No recent news found for %s", company.name)
        return 0

    filtered = filter_articles(
        company.name,
        company_domain,
        raw_articles,
    )

    if use_llm_filter:
        filtered = [
            article
            for article in filtered
            if check_llm_relevance(
                company.name,
                article.get("title") or "",
                article.get("description") or "",
                company_description=company_description,
            )
        ]

    existing_urls = {row.url for row in db.query(NewsArticle).filter(NewsArticle.company_id == company.id).all()}
    existing_titles = [_title_signature(row.title) for row in db.query(NewsArticle).filter(NewsArticle.company_id == company.id).all()]

    stored_count = 0
    for article in filtered:
        title = (article.get("title") or "").strip()
        url = (article.get("url") or "").strip()
        summary = (article.get("description") or "").strip()
        if not title or not url:
            continue
        if url in existing_urls:
            continue
        title_sig = _title_signature(title)
        if title_sig and any(_is_near_duplicate_title(title_sig, existing) for existing in existing_titles):
            continue

        published_at = _parse_published_at(article.get("published_at"))
        source = (article.get("source") or "News").strip()
        relevance_score = float(len(title) + len(summary))

        news_row = NewsArticle(
            company_id=company.id,
            title=title,
            url=url,
            published_at=published_at,
            source=source,
            summary=summary,
            relevance_score=relevance_score,
            is_relevant=1,
        )
        db.add(news_row)
        db.flush()

        content = (
            f"Recent news about {company.name}.\n"
            f"Headline: {title}\n"
            f"Source: {source}"
            f"{f' on {published_at.date()}' if published_at else ''}\n"
            f"Summary: {summary}\n"
            f"URL: {url}"
        )
        upsert_chunk(
            db,
            source_type="news",
            source_id=f"news:{news_row.id}",
            content=content,
            metadata={
                "title": title,
                "url": url,
                "company_slug": company.slug,
                "company_name": company.name,
                "source": source,
            },
        )

        existing_urls.add(url)
        if title_sig:
            existing_titles.append(title_sig)
        stored_count += 1

    if stored_count:
        db.commit()
        logger.info("Stored %s news articles for %s", stored_count, company.name)
    else:
        db.rollback()
        logger.info("No new relevant news stored for %s", company.name)

    return stored_count


def fetch_all_company_news(db: Session, provider: NewsProvider, use_llm_filter: bool = False) -> None:
    companies = db.query(Company).order_by(Company.name.asc()).all()
    for company in companies:
        try:
            fetch_company_news(company, db, provider, use_llm_filter=use_llm_filter)
        except RateLimitError:
            logger.error("Batch halted due to rate limit at company=%s", company.name)
            break
        except Exception as exc:
            logger.exception("Failed processing news for %s: %s", company.name, exc)
            db.rollback()
            continue
