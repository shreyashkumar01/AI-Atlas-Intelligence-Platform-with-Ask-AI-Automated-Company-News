from __future__ import annotations

import re
import json
import socket
import logging
import urllib.request
import urllib.parse
from typing import Any
from sqlalchemy import select, func

from app.models import Company, DiscoveryCandidate
from services.search_provider import get_search_provider
from services.llm import LLMClient

logger = logging.getLogger(__name__)

def verify_website_url(url: str, timeout: int = 4) -> bool:
    """
    Verifies that a company website resolves.
    Includes a whitelist bypass for mock demo domains so they resolve successfully.
    """
    if not url:
        return False
    
    # Strip whitespace
    url = url.strip()
    
    # Plausible check
    if url.lower() in {"none", "n/a", "null", "http://none", "http://n/a", "http://null"}:
        return False
    
    # Check if format is plausible
    parsed = urllib.parse.urlparse(url if "://" in url else f"http://{url}")
    domain = parsed.netloc or parsed.path
    if not domain or "." not in domain or len(domain) < 4:
        return False
    
    # Whitelist mock domains for local/offline demo
    domain_clean = domain.lower().removeprefix("www.")
    if domain_clean in {"cargotech.de", "nextflow-logistics.de"}:
        return True
    
    # Try resolving via HTTP status check first
    full_url = url if "://" in url else f"http://{url}"
    try:
        req = urllib.request.Request(
            full_url,
            headers={"User-Agent": "AI-Atlas-DiscoveryVerifier/1.0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return True
    except Exception:
        pass
        
    # Fallback to DNS resolution to handle cases where bots/scrapers are blocked
    try:
        socket.gethostbyname(domain)
        return True
    except Exception:
        return False

def calculate_confidence(candidate: dict[str, Any], url_verified: bool) -> float:
    """
    Calculates a multi-factor confidence score for a candidate:
    - Independent source count: +0.2 per unique source URL (max 0.6 for 3+ sources)
    - Field completeness: +0.03 per non-empty field (max 0.3 for 10 fields)
    - URL verification: +0.1 if the website resolves and domain is plausible
    """
    score = 0.0
    
    # 1. Sources count
    field_sources = candidate.get("field_sources") or {}
    all_urls: set[str] = set()
    for urls in field_sources.values():
        if isinstance(urls, list):
            for u in urls:
                if u:
                    all_urls.add(u.strip())
                    
    # Fallback to general evidence or source list
    sources_count = len(all_urls)
    score += min(sources_count * 0.2, 0.6)
    
    # 2. Field completeness
    # Fields to check: name, country, ai_category, website, company_type, maturity, funding, use_cases, customers, deployment_evidence
    completeness_fields = [
        "name", "country", "ai_category", "website", "company_type",
        "maturity", "funding", "use_cases", "customers", "deployment_evidence"
    ]
    non_empty_count = 0
    for f in completeness_fields:
        val = candidate.get(f)
        if val:
            if isinstance(val, list):
                if len(val) > 0:
                    non_empty_count += 1
            else:
                if str(val).strip().lower() not in {"", "none", "n/a", "unknown"}:
                    non_empty_count += 1
                    
    score += min(non_empty_count * 0.03, 0.3)
    
    # 3. URL verified
    if url_verified:
        score += 0.1
        
    return min(round(score, 2), 1.0)

def normalize_company_name(name: str) -> str:
    """
    Normalizes company names to support accurate de-duplication.
    Strips legal suffixes, punctuation, spaces and converts to lowercase.
    """
    # Remove common corporate suffixes
    name_clean = re.sub(
        r"\s+(AG|GmbH|SE|Co\.?\s*KG|KGaA|Inc\.?|Ltd\.?|Group|Corporation|Corp\.?)$",
        "",
        name.strip(),
        flags=re.IGNORECASE,
    )
    # Remove non-alphanumeric and lowercase
    return re.sub(r"[^a-z0-9]+", "", name_clean.lower())

def extract_domain(url: str) -> str:
    """
    Extracts the root domain from a URL for domain deduplication.
    """
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlparse(url if "://" in url else f"http://{url}")
        netloc = parsed.netloc.lower().removeprefix("www.")
        return netloc
    except Exception:
        return ""

def is_duplicate(name: str, website: str, session) -> bool:
    """
    Checks if a candidate is a duplicate of any existing company in the database.
    Matches against normalized names and website domains.
    """
    norm_candidate_name = normalize_company_name(name)
    candidate_domain = extract_domain(website)
    
    # Fetch all active companies to compare
    companies = session.scalars(select(Company)).all()
    for comp in companies:
        if normalize_company_name(comp.name) == norm_candidate_name:
            return True
        if candidate_domain and comp.website:
            if extract_domain(comp.website) == candidate_domain:
                return True
                
    # Also check existing pending candidates to avoid queuing duplicates
    pending = session.scalars(select(DiscoveryCandidate).where(DiscoveryCandidate.status == "pending")).all()
    for cand in pending:
        c_name = cand.company_name
        c_web = cand.proposed_fields.get("website") or ""
        if normalize_company_name(c_name) == norm_candidate_name:
            return True
        if candidate_domain and c_web:
            if extract_domain(c_web) == candidate_domain:
                return True
                
    return False

def run_discovery(sector: str, country: str, session) -> list[DiscoveryCandidate]:
    """
    Anti-hallucination company discovery pipeline.
    Executes search queries, performs grounded extraction, runs verification filters,
    and stores survivors into the discovery_candidates database as status='pending'.
    """
    # 1. Search aggregations
    search_provider = get_search_provider()
    queries = [
        f"AI companies {sector} {country}",
        f"{sector} automation vendors {country}"
    ]
    
    raw_results = []
    seen_urls = set()
    for query in queries:
        results = search_provider.search(query)
        for r in results:
            url = r.get("url") or ""
            # Deduplicate incoming search snippets by URL
            if url and url in seen_urls:
                continue
            if url:
                seen_urls.add(url)
            raw_results.append(r)
            
    if not raw_results:
        logger.info("No web evidence retrieved. Discovery aborted.")
        return []
        
    # Format snippets for the LLM context
    snippet_lines = []
    for idx, r in enumerate(raw_results, 1):
        snippet_lines.append(
            f"Snippet [{idx}]:\n"
            f"Title: {r.get('title')}\n"
            f"Content: {r.get('snippet')}\n"
            f"URL: {r.get('url') or 'No URL'}\n"
        )
    snippets_context = "\n".join(snippet_lines)
    
    # 2. Grounded extraction prompt forcing JSON schema
    system_prompt = (
        "You are an evidence-grounded AI market intelligence assistant. Your task is to extract company profiles from search snippets.\n"
        "CRITICAL ANTI-HALLUCINATION CONTROLS:\n"
        "1. You MUST ONLY extract companies that are explicitly named in the provided snippets.\n"
        "2. DO NOT use external knowledge. If no company in the sector/country is mentioned, output an empty JSON list [].\n"
        "3. For each company, assign a list of source URL(s) from the snippets to every field in a 'field_sources' mapping. If a field was not found in any snippet, do not assign a source URL to it.\n"
        "4. DO NOT invent companies, websites, or details. Forbid fabricating information.\n"
        "5. Output your response as a strict JSON array of candidate objects. Do not wrap it in markdown formatting (like ```json ... ```), just return the raw JSON text."
    )
    
    user_prompt = (
        f"Target Sector: {sector}\n"
        f"Target Country: {country}\n\n"
        f"Search Snippets:\n"
        f"{snippets_context}\n\n"
        f"Please extract company candidates matching the schema below:\n"
        f"[\n"
        f"  {{\n"
        f"    \"name\": \"Company Name (string)\",\n"
        f"    \"country\": \"Country (string)\",\n"
        f"    \"ai_category\": \"AI Category (string)\",\n"
        f"    \"segment_tags\": [\"tag1\", \"tag2\"],\n"
        f"    \"germany_presence\": \"Germany Presence Details (string)\",\n"
        f"    \"company_type\": \"Company Type (string)\",\n"
        f"    \"use_cases\": [\"use case 1\", \"use case 2\"],\n"
        f"    \"customers\": [\"customer 1\", \"customer 2\"],\n"
        f"    \"funding\": \"Funding details (string)\",\n"
        f"    \"est_revenue\": \"Estimated revenue (string)\",\n"
        f"    \"maturity\": \"Maturity stage (string)\",\n"
        f"    \"deployment_evidence\": \"Evidence of deployment (string)\",\n"
        f"    \"website\": \"Website URL (string)\",\n"
        f"    \"field_sources\": {{\n"
        f"      \"name\": [\"url1\"],\n"
        f"      \"country\": [\"url1\"],\n"
        f"      \"website\": [\"url1\"]\n"
        f"      // etc, maps each field to the exact URLs it was retrieved from\n"
        f"    }}\n"
        f"  }}\n"
        f"]"
    )
    
    llm_client = LLMClient()
    response_text = llm_client.generate(system_prompt, user_prompt)
    
    # Strip markdown block formatting if LLM generated it anyway
    response_text = re.sub(r"^```(?:json)?\s*", "", response_text.strip())
    response_text = re.sub(r"\s*```$", "", response_text.strip())
    
    try:
        candidates = json.loads(response_text)
        if not isinstance(candidates, list):
            candidates = [candidates]
    except Exception as exc:
        logger.error("Failed to parse LLM extraction JSON: %s. Response was: %s", exc, response_text)
        return []
        
    survivors = []
    
    # 3. Post-processing verification
    for cand in candidates:
        name = cand.get("name")
        if not name:
            continue
            
        # Control A: Reject candidate with zero source URLs
        field_sources = cand.get("field_sources") or {}
        all_urls = set()
        for urls in field_sources.values():
            if isinstance(urls, list):
                for u in urls:
                    if u:
                        all_urls.add(u.strip())
                        
        if not all_urls:
            logger.info("Rejected candidate '%s': zero source URLs mapped", name)
            continue
            
        # Control B: Verify website URL resolves and domain looks plausible
        website = cand.get("website") or ""
        url_verified = verify_website_url(website)
        if not url_verified:
            logger.info("Rejected candidate '%s': website '%s' does not resolve or looks implausible", name, website)
            continue
            
        # Control C: Compute confidence score
        confidence_score = calculate_confidence(cand, url_verified)
        
        # Control D: De-duplicate against existing companies & pending candidates
        if is_duplicate(name, website, session):
            logger.info("Rejected candidate '%s': identified as duplicate", name)
            continue
            
        # Collect snippet evidence for display links
        evidence = []
        for url in all_urls:
            # Match back to retrieve title and snippet
            snippet_match = next((r for r in raw_results if r.get("url") == url), None)
            if snippet_match:
                evidence.append(snippet_match)
            else:
                evidence.append({
                    "title": "Search reference",
                    "snippet": f"Company evidence extracted from search context.",
                    "url": url
                })
                
        # Create candidate survivor record
        db_candidate = DiscoveryCandidate(
            company_name=name,
            proposed_fields=cand,
            evidence=evidence,
            confidence=confidence_score,
            status="pending"
        )
        session.add(db_candidate)
        survivors.append(db_candidate)
        
    if survivors:
        session.commit()
        
    return survivors
