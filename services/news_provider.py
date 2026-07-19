from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_DOMAIN_KEYWORDS = ("food", "beverage", "packaging", "AI")


class NewsProviderError(Exception):
    pass


class RateLimitError(NewsProviderError):
    pass


class NewsProvider(ABC):
    @abstractmethod
    def fetch(
        self,
        company_name: str,
        company_domain: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError


def _strip_legal_suffix(name: str) -> str:
    return re.sub(
        r"\s+(AG|GmbH|SE|Co\.?\s*KG|KGaA|Inc\.?|Ltd\.?|Group|Corporation|Corp\.?)$",
        "",
        name.strip(),
        flags=re.IGNORECASE,
    )


def _safe_query_keywords(
    segment_tags: list[str] | None = None,
    use_cases: list[str] | None = None,
    ai_category: str | None = None,
) -> list[str]:
    """Extract single-word, GNews-safe domain terms (skip numeric segment ids)."""
    stop = {"food", "beverage", "packaging", "with", "and", "the", "for", "from"}
    candidates: list[str] = []
    if ai_category:
        candidates.extend(re.findall(r"[A-Za-z]{4,}", ai_category))
    for tag in segment_tags or []:
        text = str(tag).strip()
        if text.isdigit():
            continue
        candidates.extend(re.findall(r"[A-Za-z]{4,}", text))
    for use_case in (use_cases or [])[:3]:
        candidates.extend(re.findall(r"[A-Za-z]{4,}", str(use_case)))

    extras: list[str] = []
    for candidate in candidates:
        token = candidate.lower()
        if token in stop or token in extras:
            continue
        extras.append(token)
    return extras[:3]


def build_search_query(
    company_name: str,
    segment_tags: list[str] | None = None,
    use_cases: list[str] | None = None,
    ai_category: str | None = None,
) -> str:
    core_name = _strip_legal_suffix(company_name)
    keywords = list(DEFAULT_DOMAIN_KEYWORDS)
    for extra in _safe_query_keywords(segment_tags, use_cases, ai_category):
        if extra not in {word.lower() for word in keywords}:
            keywords.append(extra)

    keyword_clause = " OR ".join(keywords[:6])
    return f'"{core_name}" AND ({keyword_clause})'


class MockNewsProvider(NewsProvider):
    """Deterministic fixtures for relevance / dedup tests without API quota."""

    FIXTURES: dict[str, list[dict[str, Any]]] = {
        "krones": [
            {
                "title": "Krones expands packaging automation portfolio for beverage producers",
                "description": "Krones AG unveiled new AI-driven inspection and packaging automation for food and beverage lines.",
                "url": "https://www.krones.com/en/news/packaging-automation-portfolio",
                "published_at": "2026-07-10T09:00:00Z",
                "source": "Krones Newsroom",
            },
            {
                "title": "Krones partners with beverage manufacturers on digital inspection",
                "description": "The Krones group highlights AI-enabled inspection systems for bottling and packaging.",
                "url": "https://www.krones.com/en/news/inspection-partnership",
                "published_at": "2026-07-08T08:30:00Z",
                "source": "Packaging Europe",
            },
            {
                "title": "Krones expands packaging automation portfolio for beverage producers",
                "description": "Duplicate syndication of the same Krones packaging story.",
                "url": "https://example.com/syndicated/krones-packaging-automation",
                "published_at": "2026-07-10T10:00:00Z",
                "source": "Industry Wire",
            },
            {
                "title": "Danish Krone weakens against the Euro amid market volatility",
                "description": "Currency markets saw the Danish Krone move lower as investors reposition.",
                "url": "https://example.com/finance/danish-krone-forex",
                "published_at": "2026-07-09T12:00:00Z",
                "source": "FX Daily",
            },
        ],
    }

    def fetch(
        self,
        company_name: str,
        company_domain: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        lookup = _strip_legal_suffix(company_name).lower()
        for key, articles in self.FIXTURES.items():
            if key in lookup:
                return [dict(article) for article in articles]
        return []


class GNewsProvider(NewsProvider):
    """
    GNews free tier: 100 requests/day, works outside localhost (unlike NewsAPI dev-only).
    """

    def __init__(self, api_key: str | None = None, max_results: int = 10) -> None:
        self.api_key = api_key or os.getenv("GNEWS_API_KEY")
        self.max_results = max_results

    def fetch(
        self,
        company_name: str,
        company_domain: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self.api_key:
            logger.warning("GNEWS_API_KEY not set; returning no articles")
            return []

        search_query = query or build_search_query(company_name)
        from_date = (datetime.now(timezone.utc) - timedelta(days=28)).strftime("%Y-%m-%dT00:00:00Z")
        params = urllib.parse.urlencode(
            {
                "q": search_query,
                "lang": "en",
                "max": self.max_results,
                "from": from_date,
                "apikey": self.api_key,
            }
        )
        url = f"https://gnews.io/api/v4/search?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "AI-Atlas/1.0"})

        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                logger.error("GNews rate limit (429) for query=%s", search_query)
                raise RateLimitError("GNews rate limit exceeded") from exc
            body = exc.read().decode("utf-8", errors="ignore")
            logger.error("GNews HTTP %s for query=%s: %s", exc.code, search_query, body[:300])
            raise NewsProviderError(f"GNews HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            logger.error("GNews network error for query=%s: %s", search_query, exc)
            raise NewsProviderError(str(exc)) from exc
        except json.JSONDecodeError as exc:
            logger.error("GNews returned invalid JSON for query=%s", search_query)
            raise NewsProviderError("Invalid GNews response") from exc

        articles = payload.get("articles") or []
        if not articles and payload.get("totalArticles"):
            logger.info(
                "GNews reported %s matches but returned 0 articles (likely free-tier historical filter)",
                payload.get("totalArticles"),
            )
        normalized: list[dict[str, Any]] = []
        for article in articles:
            title = (article.get("title") or "").strip()
            description = (article.get("description") or "").strip()
            article_url = (article.get("url") or "").strip()
            if not title and not description:
                continue
            source_name = (article.get("source") or {}).get("name") or "GNews"
            normalized.append(
                {
                    "title": title,
                    "description": description,
                    "url": article_url,
                    "published_at": article.get("publishedAt"),
                    "source": source_name,
                }
            )
        return normalized


def get_news_provider() -> NewsProvider:
    provider_name = (os.getenv("NEWS_PROVIDER") or "gnews").strip().lower()
    if provider_name == "mock":
        return MockNewsProvider()
    if os.getenv("GNEWS_API_KEY"):
        return GNewsProvider()
    logger.info("No GNEWS_API_KEY; falling back to MockNewsProvider")
    return MockNewsProvider()


def _normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _company_name_tokens(company_name: str) -> list[str]:
    stop = {"ag", "gmbh", "se", "co", "kg", "kgaa", "inc", "ltd", "group", "the", "and"}
    tokens = [token for token in _normalize_text(_strip_legal_suffix(company_name)).split() if token]
    return [token for token in tokens if token not in stop and len(token) > 2] or tokens


def _token_matches_company(company_name: str, text: str) -> bool:
    tokens = _company_name_tokens(company_name)
    if not tokens:
        return True
    normalized_text = _normalize_text(text)
    return any(re.search(rf"\b{re.escape(token)}\b", normalized_text) for token in tokens)


def _domain_matches(company_domain: str | None, url: str | None) -> bool:
    if not company_domain or not url:
        return False
    try:
        article_host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
        company_host = urllib.parse.urlparse(
            company_domain if "://" in company_domain else f"https://{company_domain}"
        ).netloc.lower().removeprefix("www.")
        if not company_host:
            company_host = company_domain.lower().removeprefix("www.")
        return company_host in article_host or article_host.endswith(company_host)
    except Exception:
        return False


def _title_signature(title: str) -> str:
    return _normalize_text(title)


def _relevance_score(
    company_name: str,
    company_domain: str | None,
    article: dict[str, Any],
) -> float:
    title = article.get("title") or ""
    description = article.get("description") or ""
    score = 1.0
    if _token_matches_company(company_name, title):
        score += 2.0
    if _token_matches_company(company_name, description):
        score += 1.0
    if _domain_matches(company_domain, article.get("url")):
        score += 3.0
    return score


def filter_articles(
    company_name: str,
    company_domain: str | None,
    articles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    accepted: list[dict[str, Any]] = []

    ranked = sorted(
        articles,
        key=lambda article: _relevance_score(company_name, company_domain, article),
        reverse=True,
    )

    for article in ranked:
        title = (article.get("title") or "").strip()
        description = (article.get("description") or "").strip()
        url = (article.get("url") or "").strip()
        if not title and not description:
            continue
        if not _token_matches_company(company_name, title) and not _token_matches_company(
            company_name, description
        ):
            continue
        if url and url in seen_urls:
            continue
        title_sig = _title_signature(title)
        if title_sig:
            if any(
                _is_near_duplicate_title(title_sig, existing)
                for existing in seen_titles
            ):
                continue
            seen_titles.add(title_sig)
        if url:
            seen_urls.add(url)
        accepted.append(article)

    return accepted


def _is_near_duplicate_title(left: str, right: str) -> bool:
    from difflib import SequenceMatcher

    if not left or not right:
        return False
    if left == right:
        return True
    return SequenceMatcher(None, left, right).ratio() >= 0.85
