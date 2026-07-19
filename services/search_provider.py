from __future__ import annotations

import os
import json
import urllib.request
import urllib.parse
import logging
from abc import ABC, abstractmethod
from typing import Any

logger = logging.getLogger(__name__)

class WebSearchProvider(ABC):
    @abstractmethod
    def search(self, query: str) -> list[dict[str, Any]]:
        """
        Runs a web search and returns a list of dictionaries with:
        - title: Title of the search result
        - snippet: Snippet/description text of the result
        - url: URL of the webpage
        """
        raise NotImplementedError

class MockWebSearchProvider(WebSearchProvider):
    """
    Returns high-fidelity mock web search results to test the anti-hallucination pipeline
    and run offline/reproducible demos.
    """
    FIXTURES: dict[str, list[dict[str, Any]]] = {
        # Queries matching 'Logistics' and 'Germany'
        "logistics_germany": [
            {
                "title": "Autonomous Forklifts and Warehouse Automation in Germany",
                "snippet": "Cargotech DE provides state-of-the-art autonomous forklifts and warehouse automation systems for German logistics providers. Their official website is https://cargotech.de. They have deployed solutions for DHL in Germany.",
                "url": "https://www.industryweekly.com/logistics/cargotech-de"
            },
            {
                "title": "Top German Logistics Automation Vendors - Industry Report",
                "snippet": "Cargotech DE is a leading automation vendor based in Germany. Founded in 2021, they specialize in AI-powered fleet management and autonomous forklifts, securing Series A funding. Visit http://cargotech.de.",
                "url": "https://www.logistics-insider.de/vendors/cargotech"
            },
            {
                "title": "AI Startups Transforming Supply Chain in Europe",
                "snippet": "NextFlow Logistics has secured Seed funding to expand its AI route optimization agents to customers like DB Schenker in Germany. Website is https://nextflow-logistics.de.",
                "url": "https://www.techcrunch.com/europe/nextflow-logistics"
            },
            {
                "title": "NextFlow Logistics raises Seed round for German route optimization",
                "snippet": "German startup NextFlow Logistics is deploying AI-driven route optimization for DB Schenker logistics. Their website nextflow-logistics.de is active.",
                "url": "https://example.com/press/nextflow-seed-round"
            },
            {
                "title": "Unverified and Hallucinated Systems in AI Logistics",
                "snippet": "We also have Hallucinated Corp which is doing last-mile drone delivery. It is a completely fake company and we do not have a source URL mapped for its website, nor is there a website.",
                "url": ""  # Should fail the "zero source URLs" or "no url" check
            },
            {
                "title": "Bad Website Automation Vendors",
                "snippet": "BadUrl Co provides robotic packaging. Their website is http://non-existent-domain-404-error.xyz which is dead.",
                "url": "https://example.com/news/badurl-co"
            }
        ]
    }

    def search(self, query: str) -> list[dict[str, Any]]:
        q = query.lower()
        if "logistics" in q and "germany" in q:
            return list(self.FIXTURES["logistics_germany"])
        
        # Default fallback fixture for generic queries
        return [
            {
                "title": f"Search result for {query}",
                "snippet": f"This is a mock snippet for a company called MockFinder. It operates in Germany and focuses on sector-specific automation. Website: https://mockfinder.de",
                "url": "https://example.com/mockfinder-evidence"
            }
        ]

class TavilySearchProvider(WebSearchProvider):
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def search(self, query: str) -> list[dict[str, Any]]:
        logger.info("Running Tavily search for: %s", query)
        url = "https://api.tavily.com/search"
        data = {
            "api_key": self.api_key,
            "query": query,
            "search_depth": "basic",
            "include_domains": [],
            "exclude_domains": []
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                raw_results = result.get("results") or []
                return [
                    {
                        "title": r.get("title", ""),
                        "snippet": r.get("content", ""),
                        "url": r.get("url", "")
                    }
                    for r in raw_results
                ]
        except Exception as exc:
            logger.error("Tavily search failed: %s", exc)
            return []

class SerpAPISearchProvider(WebSearchProvider):
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def search(self, query: str) -> list[dict[str, Any]]:
        logger.info("Running SerpAPI search for: %s", query)
        params = urllib.parse.urlencode({
            "q": query,
            "api_key": self.api_key,
            "engine": "google"
        })
        url = f"https://serpapi.com/search.json?{params}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AI-Atlas/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                organic = result.get("organic_results") or []
                return [
                    {
                        "title": r.get("title", ""),
                        "snippet": r.get("snippet", "") or r.get("snippet_highlighted_words", ""),
                        "url": r.get("link", "")
                    }
                    for r in organic
                ]
        except Exception as exc:
            logger.error("SerpAPI search failed: %s", exc)
            return []

def get_search_provider() -> WebSearchProvider:
    tavily_key = os.getenv("TAVILY_API_KEY")
    if tavily_key:
        return TavilySearchProvider(tavily_key)
    serpapi_key = os.getenv("SERPAPI_API_KEY")
    if serpapi_key:
        return SerpAPISearchProvider(serpapi_key)
    logger.info("No web search API keys found. Falling back to MockWebSearchProvider.")
    return MockWebSearchProvider()
