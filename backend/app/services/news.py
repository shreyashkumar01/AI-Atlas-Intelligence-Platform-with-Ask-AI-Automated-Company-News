"""
Newsletter automation (assessment brief Section 3.5 / Phase 5).

Design:
  - NewsProvider is a small interface: fetch(query) -> list[RawArticle].
  - GNewsProvider is the real implementation (free tier: https://gnews.io).
  - MockNewsProvider returns deterministic fixtures so the relevance filter,
    dedup logic, storage, and KB ingestion can all be tested and demoed with
    zero network calls and zero API key -- exactly the wall you just hit.
  - fetch_company_news() is the one orchestration function: query -> filter
    -> dedup -> store -> upsert_chunk. The scheduler and the on-demand
    refresh endpoint both call only this.
"""
from __future__ import annotations

import re
import time
import hashlib
import datetime as dt
import urllib.request
import urllib.parse
import urllib.error
import json
from dataclasses import dataclass
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Company, NewsArticle
from . import kb

settings = get_settings()


@dataclass
class RawArticle:
    headline: str
    source: str
    published_at: dt.datetime | None
    summary: str
    url: str


class NewsProviderError(Exception):
    """Raised for provider-level failures (rate limit, network, bad response).
    Callers catch this and move on to the next company rather than crashing
    the whole batch."""


class RateLimitError(NewsProviderError):
    pass


# --------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------

class NewsProvider:
    def fetch(self, query: str, max_results: int = 10) -> list[RawArticle]:
        raise NotImplementedError


class GNewsProvider(NewsProvider):
    """Real implementation against GNews's free-tier search endpoint.
    Docs: https://gnews.io/docs/v4#search-endpoint
    Free tier: 100 requests/day, so back off hard on 429s and cache results
    per company per day rather than re-querying on every page load.
    """

    BASE_URL = "https://gnews.io/api/v4/search"

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or settings.news_api_key
        if not self.api_key:
            raise NewsProviderError(
                "GNEWS_API_KEY / news_api_key is not set. Get a free key at "
                "https://gnews.io/ (no card required for the free tier), put it "
                "in .env as NEWS_API_KEY, and set NEWS_PROVIDER=gnews. Until "
                "then, use MockNewsProvider (NEWS_PROVIDER=mock, the default) "
                "so you can keep building/demoing offline."
            )

    def fetch(self, query: str, max_results: int = 10) -> list[RawArticle]:
        params = {
            "q": query,
            "lang": "en",
            "max": min(max_results, 10),
            "apikey": self.api_key,
            "sortby": "publishedAt",
        }
        url = f"{self.BASE_URL}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "ai-atlas/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status == 429:
                    raise RateLimitError("GNews rate limit hit (HTTP 429)")
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise RateLimitError(f"GNews rate limit hit: {e}") from e
            # 403/401 usually means bad/missing key on the free tier
            raise NewsProviderError(f"GNews HTTP error {e.code}: {e.reason}") from e
        except urllib.error.URLError as e:
            raise NewsProviderError(f"GNews network error: {e.reason}") from e
        except (TimeoutError, json.JSONDecodeError) as e:
            raise NewsProviderError(f"GNews response error: {e}") from e

        articles = []
        for item in body.get("articles", []):
            try:
                published = dt.datetime.fromisoformat(
                    item["publishedAt"].replace("Z", "+00:00")
                )
            except (KeyError, ValueError):
                published = None
            articles.append(RawArticle(
                headline=item.get("title", "").strip(),
                source=(item.get("source") or {}).get("name", "unknown"),
                published_at=published,
                summary=(item.get("description") or "").strip(),
                url=item.get("url", ""),
            ))
        return articles


class MockNewsProvider(NewsProvider):
    """Deterministic fixture provider for offline dev/testing/demo. Returns a
    mix of clearly-relevant, clearly-irrelevant (name-collision), and
    duplicate articles so you can prove the filter and dedup logic actually
    work, without any API key or network call."""

    _FIXTURES: dict[str, list[RawArticle]] = {
        "krones": [
            RawArticle(
                headline="Krones AG reports strong Q2 orders in bottling automation",
                source="Reuters", published_at=dt.datetime(2026, 6, 12),
                summary="Krones AG posted higher-than-expected order intake driven by "
                        "demand for AI-assisted bottling line inspection systems.",
                url="https://example-news.test/krones-q2-orders",
            ),
            RawArticle(
                headline="Krones AG expands predictive maintenance rollout in Germany",
                source="Reuters", published_at=dt.datetime(2026, 6, 12),  # same date/source, near-dup title test
                summary="Krones AG expands predictive maintenance rollout across German breweries.",
                url="https://example-news.test/krones-q2-orders",  # exact dup URL -> must be deduped
            ),
            RawArticle(
                headline="Local man named Krone wins regional darts tournament",
                source="Local Gazette", published_at=dt.datetime(2026, 6, 10),
                summary="A darts player surnamed Krone won a regional tournament this weekend.",
                url="https://example-news.test/darts-krone",  # name-collision noise -> must be filtered out
            ),
        ],
    }

    def fetch(self, query: str, max_results: int = 10) -> list[RawArticle]:
        key = query.lower().split(" (")[0].strip()
        for fixture_key, articles in self._FIXTURES.items():
            if fixture_key in key:
                return articles[:max_results]
        return []  # honest "no news" for anything not in the fixtures


def get_news_provider() -> NewsProvider:
    if settings.news_provider == "gnews":
        return GNewsProvider()
    if settings.news_provider == "newsapi":
        raise NotImplementedError(
            "NewsAPI provider not wired up -- GNews is implemented above; "
            "add a NewsAPIProvider class the same way if you'd rather use "
            "https://newsapi.org/"
        )
    return MockNewsProvider()


# --------------------------------------------------------------------------
# Relevance filtering & dedup
# --------------------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_WORD_RE.findall((text or "").lower()))


def _normalize_title(title: str) -> str:
    return " ".join(sorted(_tokens(title)))


def _domain(url: str) -> str:
    try:
        netloc = urlparse(url).netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def relevance_score(article: RawArticle, company: Company) -> float:
    """Returns 0.0 (irrelevant / filter out) to 1.0 (high confidence match).

    Layers, cheapest/highest-precision first:
      1. Require at least one distinctive company-name token in title or
         description (kills most name collisions, e.g. "Krone" the surname
         vs "Krones AG" the company -- token match on "krones" only matches
         if the full token appears, not a substring, so "krone" alone won't
         match "krones").
      2. Boost if the article's link domain matches the company's own
         website domain (strong positive signal, e.g. a press-release page
         hosted on krones.com).
      3. (Optional, stronger, costs an LLM call) an explicit yes/no relevance
         check -- see `llm_relevance_check` below. Off by default; flip on
         via a flag if false positives are still getting through.
    """
    name_tokens = _tokens(company.name)
    # drop tiny/very common tokens like "ag", "gmbh", "co" that aren't distinctive
    distinctive = {t for t in name_tokens if len(t) > 3 and t not in {"food", "group", "gmbh"}}
    if not distinctive:
        distinctive = name_tokens

    article_tokens = _tokens(article.headline) | _tokens(article.summary)
    name_hit = bool(distinctive & article_tokens)
    if not name_hit:
        return 0.0

    score = 0.6  # base score for a genuine name-token match
    company_domain = _domain(company.website or "")
    article_domain = _domain(article.url)
    if company_domain and article_domain and company_domain == article_domain:
        score += 0.4

    return min(score, 1.0)


def llm_relevance_check(article: RawArticle, company: Company) -> bool:
    """Optional second-pass LLM yes/no relevance check for remaining
    ambiguous cases. Costs one LLM call per article, so it's applied only to
    articles that already passed the cheap token filter but have a mid-range
    score (e.g. 0.5-0.7) -- not to every article. Wire this to llm.py's
    complete()/MOCK mode the same way ask_service.py does; left as a
    pass-through stub here so the pipeline works with zero LLM calls by
    default.
    """
    # Intentionally not calling the LLM by default -- see docstring above.
    return True


def is_relevant(article: RawArticle, company: Company, threshold: float = 0.6,
                 use_llm_check: bool = False) -> bool:
    score = relevance_score(article, company)
    if score < threshold:
        return False
    if use_llm_check and score < 0.8:
        return llm_relevance_check(article, company)
    return True


def dedup_articles(articles: list[RawArticle]) -> list[RawArticle]:
    """Drop exact URL duplicates and near-duplicate titles (same normalized
    token set), keeping the first occurrence."""
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    out: list[RawArticle] = []
    for a in articles:
        if not a.url or a.url in seen_urls:
            continue
        norm_title = _normalize_title(a.headline)
        if norm_title and norm_title in seen_titles:
            continue
        seen_urls.add(a.url)
        if norm_title:
            seen_titles.add(norm_title)
        out.append(a)
    return out


def _url_hash(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------

def build_query(company: Company) -> str:
    # Quoted name + a domain keyword cuts down generic name-collision noise
    # before it even reaches the relevance filter.
    return f'"{company.name}" (food OR beverage OR packaging OR AI)'


def fetch_company_news(db: Session, company: Company, provider: NewsProvider | None = None,
                        max_results: int = 10) -> dict:
    """Fetch, filter, dedup, store, and index news for one company.

    Returns a small report dict so the scheduler can log per-company outcomes
    without one bad company aborting the whole run.
    """
    provider = provider or get_news_provider()
    query = build_query(company)

    try:
        raw = provider.fetch(query, max_results=max_results)
    except RateLimitError as e:
        return {"company": company.name, "status": "rate_limited", "detail": str(e), "stored": 0}
    except NewsProviderError as e:
        return {"company": company.name, "status": "provider_error", "detail": str(e), "stored": 0}

    deduped = dedup_articles(raw)
    relevant = [a for a in deduped if is_relevant(a, company)]

    if not relevant:
        return {"company": company.name, "status": "no_news_found", "stored": 0,
                "fetched": len(raw), "filtered_out": len(raw) - len(relevant)}

    stored = 0
    for a in relevant:
        existing = db.query(NewsArticle).filter(NewsArticle.url == a.url).one_or_none()
        if existing:
            continue  # already stored from a previous refresh -- skip, don't duplicate
        row = NewsArticle(
            company_id=company.id,
            headline=a.headline,
            source=a.source,
            published_at=a.published_at,
            summary=a.summary,
            url=a.url,
            url_hash=_url_hash(a.url),
            title_norm=_normalize_title(a.headline),
            relevance_score=relevance_score(a, company),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        kb.upsert_chunk(
            db, source_type="news", source_id=row.id,
            content=kb.render_news_document(row, company.name),
            metadata={"company_slug": company.slug, "url": row.url,
                      "headline": row.headline, "published_at": str(row.published_at)},
        )
        stored += 1

    return {"company": company.name, "status": "ok", "stored": stored,
            "fetched": len(raw), "filtered_out": len(raw) - len(relevant)}


def refresh_all_companies(db: Session, provider: NewsProvider | None = None,
                           sleep_between_calls: float = 0.0) -> list[dict]:
    """Batch job the scheduler calls daily. Iterates all companies; one
    company's failure never stops the batch."""
    provider = provider or get_news_provider()
    reports = []
    for company in db.query(Company).filter(Company.status == "approved").all():
        report = fetch_company_news(db, company, provider=provider)
        reports.append(report)
        if sleep_between_calls:
            time.sleep(sleep_between_calls)
    return reports
