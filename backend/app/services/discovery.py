"""
Admin discovery pipeline (assessment brief Section 3.6 A). The anti-
hallucination rule: companies must never be invented. Every candidate must
carry at least one real, verifiable source URL that was actually retrieved
by the search step, and nothing is written to `companies` without a human
clicking approve.

This supersedes an earlier draft (uploaded as `discovery.js`) that had a
good set of ideas -- deliberately-adversarial mock fixtures (a zero-URL
candidate, an unresolvable-website candidate), httpx-based real search
provider, HEAD-then-GET URL verification -- but several bugs that would
have crashed or silently misbehaved in this repo:
  - reimplemented a raw Anthropic call with no try/except and a hardcoded
    old model string, bypassing this repo's shared llm.py wrapper (and its
    mock-mode fallback, which is what lets this whole pipeline be tested
    without an API key);
  - no try/except around json.loads() -- malformed model output would 500
    instead of failing closed to an empty candidate list;
  - never checked that a candidate's source_urls were actually among the
    URLs retrieved by the search step, so a model-invented URL would have
    been accepted as "evidence";
  - stored ALL search results as each candidate's evidence instead of just
    the ones that mention it;
  - deduplicated only against the `companies` table, not other PENDING
    candidates, so re-running discovery could stage the same company twice;
  - used a DiscoveryCandidate shape (CandidateStatus enum, flat ai_category/
    use_cases/website columns) that doesn't match this repo's actual model
    (proposed_fields JSON dict, evidence list, plain string status).
All of that is fixed below, kept consistent with models.py / schemas.py /
llm.py as already built.
"""
from __future__ import annotations

import json
import logging
import abc
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Company, DiscoveryCandidate
from . import llm

logger = logging.getLogger("ai_atlas.discovery")
settings = get_settings()


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str


class WebSearchProviderError(Exception):
    pass


class WebSearchProvider(abc.ABC):
    @abc.abstractmethod
    def search(self, query: str, max_results: int = 8) -> list[SearchHit]:
        ...


class TavilySearchProvider(WebSearchProvider):
    """Real implementation against Tavily's search API."""

    BASE_URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or settings.web_search_api_key
        if not self.api_key:
            raise WebSearchProviderError(
                "WEB_SEARCH_API_KEY is not set. Get a free key at https://tavily.com/, "
                "put it in .env, and set WEB_SEARCH_PROVIDER=tavily. Until then, use "
                "MockWebSearchProvider (WEB_SEARCH_PROVIDER=mock, the default)."
            )

    def search(self, query: str, max_results: int = 8) -> list[SearchHit]:
        try:
            res = httpx.post(
                self.BASE_URL,
                json={"api_key": self.api_key, "query": query,
                      "search_depth": "advanced", "max_results": max_results},
                timeout=15.0,
            )
            res.raise_for_status()
            return [
                SearchHit(title=r.get("title", ""), url=r.get("url", ""),
                          snippet=r.get("content", ""))
                for r in res.json().get("results", [])
            ]
        except Exception as e:  # noqa: BLE001 -- one bad query shouldn't crash discovery
            logger.error("Tavily search failed for %r: %s", query, e)
            raise WebSearchProviderError(f"Tavily search failed: {e}") from e


class MockWebSearchProvider(WebSearchProvider):
    """Deterministic fixtures for offline dev/testing. Deliberately includes
    an adversarial "no source URL" entry and a plausible-but-unresolvable
    website, so the rejection gates below can be exercised and demoed
    without a paid search API key."""

    def search(self, query: str, max_results: int = 8) -> list[SearchHit]:
        ql = query.lower()
        if "dairy" in ql or "oat" in ql:
            return [
                SearchHit(
                    title="Oatly AB expands AI predictive filling in dairy facilities",
                    url="https://www.oatly-mock.test/predictive-dairy",
                    snippet="Oatly AB has deployed machine learning optimization "
                            "routines across alternative dairy production lines.",
                ),
                SearchHit(
                    title="FakeHallucinated Corp profile",
                    url="",  # deliberately empty -- must be rejected, never extracted
                    snippet="A profile snippet with no real source URL attached.",
                ),
            ][:max_results]
        return []  # honest "nothing found" for anything else, not fabricated filler


def get_web_search_provider() -> WebSearchProvider:
    if settings.web_search_provider == "tavily":
        return TavilySearchProvider()
    return MockWebSearchProvider()


# --------------------------------------------------------------------------
# Grounded extraction (routed through this repo's shared llm.py, so mock
# mode / model config / error handling are consistent everywhere)
# --------------------------------------------------------------------------

EXTRACTION_SYSTEM_PROMPT = """You extract structured company records for an AI intelligence platform.

You will be given SECTOR, COUNTRY, and a list of SEARCH SNIPPETS (each with a
title, url, and text snippet).

Rules you must follow exactly:
1. You may ONLY name a company if it is explicitly named in one of the
   provided SEARCH SNIPPETS. Never invent, infer, or recall a company from
   your own training knowledge, even if you are confident it is real.
2. For every candidate, cite the exact url(s) of the snippet(s) that mention
   it in a "source_urls" field. If a snippet has no url, you may not use it
   as a source for anything.
3. Only include fields you can support from the snippet text; use null for
   anything not stated.
4. Return ONLY a JSON array (no prose, no markdown fences) of objects with
   this shape:
   {"name": str, "country": str|null, "ai_category": str|null,
    "segment_tags": [str], "company_type": str|null, "use_cases": [str],
    "top_german_customers": [str], "funding": str|null,
    "estimated_revenue": str|null, "website": str|null,
    "deployment_evidence": str|null, "source_urls": [str]}
5. If no snippet names a real company, return an empty JSON array: []
"""


def extract_candidates(sector: str, country: str, hits: list[SearchHit]) -> list[dict]:
    if not hits:
        return []

    snippets_block = "\n\n".join(
        f"Title: {h.title}\nURL: {h.url}\nSnippet: {h.snippet}" for h in hits if h.url
    )
    if not snippets_block:
        return []  # every hit lacked a url -- nothing citable, don't even call the LLM

    user_prompt = f"SECTOR: {sector}\nCOUNTRY: {country}\n\nSEARCH SNIPPETS:\n{snippets_block}"
    raw = llm.complete(EXTRACTION_SYSTEM_PROMPT, user_prompt, max_tokens=1500)

    try:
        candidates = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Discovery extraction returned non-JSON output; failing closed to []")
        return []  # malformed output -> zero candidates, never a partial/guessed parse

    return candidates if isinstance(candidates, list) else []


# --------------------------------------------------------------------------
# Verification & confidence scoring
# --------------------------------------------------------------------------

def verify_url_resolves(url: str, timeout: float = 4.0) -> bool:
    """Anti-hallucination control: verify the candidate's website actually
    resolves (HTTP < 400), HEAD first, falling back to GET for sites that
    block HEAD requests."""
    if not url:
        return False
    try:
        with httpx.Client(follow_redirects=True) as client:
            return client.head(url, timeout=timeout).status_code < 400
    except Exception:
        try:
            with httpx.Client(follow_redirects=True) as client:
                return client.get(url, timeout=timeout).status_code < 400
        except Exception:
            return False


def _domain(url: str) -> str:
    try:
        netloc = urlparse(url).netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def _field_completeness(candidate: dict) -> float:
    fields = ["ai_category", "segment_tags", "company_type", "use_cases",
              "top_german_customers", "funding", "estimated_revenue", "website",
              "deployment_evidence"]
    filled = sum(1 for f in fields if candidate.get(f))
    return filled / len(fields)


def score_candidate(candidate: dict, verify_url: bool = True) -> tuple[float, dict]:
    """Transparent, inspectable confidence formula shown to the reviewer --
    not a black-box LLM confidence claim."""
    source_urls = [u for u in (candidate.get("source_urls") or []) if u]
    n_sources = len(set(source_urls))
    source_score = min(n_sources / 2, 1.0)

    completeness = _field_completeness(candidate)

    website = candidate.get("website")
    website_verified = verify_url_resolves(website) if (verify_url and website) else False

    confidence = round(0.45 * source_score + 0.30 * completeness + 0.25 * (1.0 if website_verified else 0.0), 3)
    breakdown = {
        "independent_sources": n_sources,
        "source_score": round(source_score, 2),
        "field_completeness": round(completeness, 2),
        "website_verified": website_verified,
    }
    return confidence, breakdown


def _name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def find_duplicate_company(db: Session, candidate: dict) -> Company | None:
    candidate_domain = _domain(candidate.get("website") or "")
    for company in db.query(Company).all():
        if candidate_domain and _domain(company.website or "") == candidate_domain:
            return company
        if _name_similarity(company.name, candidate.get("name", "")) > 0.9:
            return company
    return None


def find_duplicate_pending_candidate(db: Session, candidate: dict) -> DiscoveryCandidate | None:
    """Dedup against OTHER pending candidates too -- without this, running
    discovery for the same sector/country twice stages the same company as
    two separate pending rows."""
    candidate_domain = _domain(candidate.get("website") or "")
    for existing in db.query(DiscoveryCandidate).filter(DiscoveryCandidate.status == "pending").all():
        existing_fields = existing.proposed_fields or {}
        existing_domain = _domain(existing_fields.get("website") or "")
        if candidate_domain and existing_domain and candidate_domain == existing_domain:
            return existing
        if _name_similarity(existing.name, candidate.get("name", "")) > 0.9:
            return existing
    return None


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------

def run_discovery(db: Session, sector: str, country: str,
                   search_provider: WebSearchProvider | None = None) -> list[DiscoveryCandidate]:
    search_provider = search_provider or get_web_search_provider()

    queries = [
        f"AI companies {sector} {country}",
        f"{sector} automation vendors {country}",
    ]
    hits: list[SearchHit] = []
    seen_urls: set[str] = set()
    for q in queries:
        try:
            for h in search_provider.search(q):
                if h.url and h.url not in seen_urls:
                    hits.append(h)
                    seen_urls.add(h.url)
        except WebSearchProviderError:
            continue  # one bad query shouldn't abort discovery entirely

    raw_candidates = extract_candidates(sector, country, hits)

    created: list[DiscoveryCandidate] = []
    for cand in raw_candidates:
        # Control: reject anything with no source URL at all.
        source_urls = [u for u in (cand.get("source_urls") or []) if u]
        if not source_urls:
            continue

        # Control: every cited URL must be one we actually retrieved -- a
        # model-invented URL that merely looks plausible is not evidence.
        source_urls = [u for u in source_urls if u in seen_urls]
        if not source_urls:
            continue

        # Control: dedup against both existing companies AND other pending
        # candidates from this or an earlier discovery run.
        if find_duplicate_company(db, cand) or find_duplicate_pending_candidate(db, cand):
            continue

        confidence, breakdown = score_candidate(cand)

        # Evidence attached is only the snippet(s) that actually mention
        # this candidate -- not the whole batch of search results.
        evidence = [
            {"title": h.title, "url": h.url, "snippet": h.snippet}
            for h in hits if h.url in source_urls
        ]

        row = DiscoveryCandidate(
            sector=sector, country=country, name=cand.get("name", "Unknown"),
            proposed_fields=cand, evidence=evidence,
            confidence=confidence, confidence_breakdown=breakdown,
            status="pending",
        )
        db.add(row)
        created.append(row)

    db.commit()
    for row in created:
        db.refresh(row)
    return created


def review_candidate(db: Session, candidate_id: int, action: str,
                      edited_fields: dict | None = None,
                      reviewer_notes: str = "") -> DiscoveryCandidate | None:
    """Human-in-the-loop approve/reject. Nothing reaches `companies` on
    reject; on approve, re-validated against current DB state (to guard a
    race between two admins), inserted, and indexed immediately -- no rebuild."""
    import datetime as dt
    import re
    from . import kb as kb_service

    candidate = db.query(DiscoveryCandidate).get(candidate_id)
    if not candidate:
        return None

    candidate.reviewer_notes = reviewer_notes
    candidate.reviewed_at = dt.datetime.utcnow()

    if action == "reject":
        candidate.status = "rejected"
        db.commit()
        db.refresh(candidate)
        return candidate

    if action == "approve":
        fields = {**candidate.proposed_fields, **(edited_fields or {})}

        # Re-check for a race: another candidate/company could have been
        # approved for the same real-world company between staging and now.
        if find_duplicate_company(db, fields):
            candidate.status = "rejected"
            candidate.reviewer_notes += " [auto-rejected: duplicate of an existing company at approval time]"
            db.commit()
            db.refresh(candidate)
            return candidate

        slug = re.sub(r"[^a-z0-9]+", "-", fields.get("name", "unknown").lower()).strip("-")
        company = Company(
            slug=slug, name=fields.get("name", "Unknown"), country=fields.get("country"),
            ai_category=fields.get("ai_category"), segment_tags=fields.get("segment_tags") or [],
            company_type=fields.get("company_type"), use_cases=fields.get("use_cases") or [],
            top_german_customers=fields.get("top_german_customers") or [],
            funding=fields.get("funding"), estimated_revenue=fields.get("estimated_revenue"),
            deployment_evidence=fields.get("deployment_evidence"), website=fields.get("website"),
            source="discovery", status="approved",
        )
        db.add(company)
        db.commit()
        db.refresh(company)

        kb_service.upsert_chunk(
            db, source_type="company", source_id=company.id,
            content=kb_service.render_company_document(company),
            metadata={"slug": company.slug, "name": company.name},
        )

        candidate.status = "approved"
        db.commit()
        db.refresh(candidate)
        return candidate

    raise ValueError(f"Unknown action: {action}")
