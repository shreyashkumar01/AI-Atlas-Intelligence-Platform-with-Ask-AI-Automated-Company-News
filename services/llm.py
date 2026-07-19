from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv

try:
    from anthropic import Anthropic
except ImportError:  # pragma: no cover - handled at runtime
    Anthropic = None  # type: ignore[assignment]

load_dotenv()


class LLMClient:
    def __init__(self, api_key: str | None = None, model: str | None = None, mock: bool = False) -> None:
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model = model or os.getenv("ANTHROPIC_MODEL") or "claude-sonnet-4-20250514"
        self.mock = mock or not self.api_key
        self._client = None
        if not self.mock and Anthropic is not None:
            self._client = Anthropic(api_key=self.api_key)

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self.mock:
            return self._mock_response(system_prompt, user_prompt)
        if self._client is None:
            raise RuntimeError("Anthropic SDK is not available. Install anthropic or use mock mode.")

        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=400,
                temperature=0,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
        except Exception as exc:  # pragma: no cover - exercised in runtime
            raise RuntimeError(f"Anthropic API request failed: {exc}") from exc

        parts: list[str] = []
        for block in getattr(response, "content", []) or []:
            if getattr(block, "type", None) == "text":
                parts.append(getattr(block, "text", ""))
        text = "".join(parts).strip()
        return text or "I don't have that information in my knowledge base."

    def _mock_response(self, system_prompt: str, user_prompt: str) -> str:
        lowered_system = system_prompt.lower()
        lowered_user = user_prompt.lower()

        # Intercept grounded extraction queries for company discovery
        if "extract" in lowered_system or "candidate" in lowered_system or "snippets" in lowered_user:
            import json
            if "logistics" in lowered_user or "germany" in lowered_user:
                return json.dumps([
                    {
                        "name": "Cargotech DE",
                        "country": "Germany",
                        "ai_category": "Logistics Automation",
                        "segment_tags": ["Logistics", "Autonomous Forklifts", "Warehouse Automation"],
                        "germany_presence": "Headquartered in Germany, deploying to German logistics sites.",
                        "company_type": "Startup",
                        "use_cases": ["Autonomous forklifts", "Warehouse automation"],
                        "customers": ["DHL"],
                        "funding": "Series A",
                        "est_revenue": "Unknown",
                        "maturity": "Startup",
                        "deployment_evidence": "Deploys state-of-the-art autonomous forklifts and warehouse automation for DHL in Germany.",
                        "website": "https://cargotech.de",
                        "field_sources": {
                            "name": ["https://www.industryweekly.com/logistics/cargotech-de", "https://www.logistics-insider.de/vendors/cargotech"],
                            "country": ["https://www.industryweekly.com/logistics/cargotech-de", "https://www.logistics-insider.de/vendors/cargotech"],
                            "ai_category": ["https://www.industryweekly.com/logistics/cargotech-de", "https://www.logistics-insider.de/vendors/cargotech"],
                            "segment_tags": ["https://www.industryweekly.com/logistics/cargotech-de", "https://www.logistics-insider.de/vendors/cargotech"],
                            "company_type": ["https://www.logistics-insider.de/vendors/cargotech"],
                            "use_cases": ["https://www.industryweekly.com/logistics/cargotech-de", "https://www.logistics-insider.de/vendors/cargotech"],
                            "customers": ["https://www.industryweekly.com/logistics/cargotech-de"],
                            "funding": ["https://www.logistics-insider.de/vendors/cargotech"],
                            "website": ["https://www.industryweekly.com/logistics/cargotech-de", "https://www.logistics-insider.de/vendors/cargotech"]
                        }
                    },
                    {
                        "name": "NextFlow Logistics",
                        "country": "Germany",
                        "ai_category": "Route Optimization",
                        "segment_tags": ["Logistics", "Route Optimization", "Supply Chain"],
                        "germany_presence": "German startup based in Germany.",
                        "company_type": "Startup",
                        "use_cases": ["Route optimization", "Fleet dispatching"],
                        "customers": ["DB Schenker"],
                        "funding": "Seed",
                        "est_revenue": "Unknown",
                        "maturity": "Early Stage",
                        "deployment_evidence": "Deploying AI-driven route optimization for DB Schenker logistics in Germany.",
                        "website": "https://nextflow-logistics.de",
                        "field_sources": {
                            "name": ["https://www.techcrunch.com/europe/nextflow-logistics", "https://example.com/press/nextflow-seed-round"],
                            "country": ["https://www.techcrunch.com/europe/nextflow-logistics", "https://example.com/press/nextflow-seed-round"],
                            "ai_category": ["https://www.techcrunch.com/europe/nextflow-logistics", "https://example.com/press/nextflow-seed-round"],
                            "customers": ["https://www.techcrunch.com/europe/nextflow-logistics", "https://example.com/press/nextflow-seed-round"],
                            "funding": ["https://www.techcrunch.com/europe/nextflow-logistics", "https://example.com/press/nextflow-seed-round"],
                            "website": ["https://www.techcrunch.com/europe/nextflow-logistics", "https://example.com/press/nextflow-seed-round"]
                        }
                    },
                    {
                        "name": "Hallucinated Corp",
                        "country": "Germany",
                        "ai_category": "Drone Delivery",
                        "segment_tags": ["Last-mile", "Drones"],
                        "germany_presence": "None",
                        "company_type": "Startup",
                        "use_cases": ["Last-mile drone delivery"],
                        "customers": [],
                        "funding": "None",
                        "est_revenue": "Unknown",
                        "maturity": "Idea Stage",
                        "deployment_evidence": "Claiming drone deliveries without real partners.",
                        "website": "http://none",
                        "field_sources": {}
                    },
                    {
                        "name": "BadUrl Co",
                        "country": "Germany",
                        "ai_category": "Robotic Packaging",
                        "segment_tags": ["Packaging", "Robotics"],
                        "germany_presence": "Germany presence claimed.",
                        "company_type": "Incumbent",
                        "use_cases": ["Robotic packaging"],
                        "customers": [],
                        "funding": "Private",
                        "est_revenue": "Unknown",
                        "maturity": "Established",
                        "deployment_evidence": "Robotic packaging systems.",
                        "website": "http://non-existent-domain-404-error.xyz",
                        "field_sources": {
                            "name": ["https://example.com/news/badurl-co"],
                            "website": ["https://example.com/news/badurl-co"]
                        }
                    }
                ])

        lines = user_prompt.splitlines()
        context_line = next((line for line in lines if line.startswith("Context:")), "")
        question_line = next((line for line in lines if line.startswith("Question:")), "")
        question = question_line.split(":", 1)[1].strip() if ":" in question_line else ""
        context_text = "\n".join(lines[lines.index(context_line) + 1:]) if context_line else ""

        if not context_text:
            return "I don't have that information in my knowledge base."

        q = question.lower()
        if "krones" in q and "maturity" in q:
            if "5" in context_text:
                return "Krones AG has a maturity score of 5 [S1]."
        if "krones" in q and "funding" in q:
            if "privately held" in context_text.lower():
                return "Krones AG funding is privately held [S1]."
        if "krones" in q and "customers" in q:
            if "warsteiner" in context_text.lower() and "krombacher" in context_text.lower():
                return "Krones AG's key German customers include Warsteiner and Krombacher [S1]."
        if "krones" in q and "news" in q:
            if "headline:" in context_text.lower() or "recent news" in context_text.lower():
                return "Recent news about Krones includes packaging automation and digital inspection partnerships [S1]."
        if "krones" in q and "use cases" in q:
            if "bottle inspection" in context_text.lower() and "predictive maintenance" in context_text.lower():
                return "Krones AG's use cases include bottle inspection, predictive maintenance, and packaging automation [S1]."
        if "marel" in q and "funding" in q:
            if "nasdaq iceland" in context_text.lower():
                return "Marel funding is Public (Nasdaq Iceland, merged JBT 2024) [S1]."
        if "marel" in q and "maturity" in q:
            if "mature" in context_text.lower():
                return "Marel maturity is 4 — Mature [S1]."
        if "bizerba" in q and "country" in q:
            if "germany" in context_text.lower():
                return "Bizerba SE & Co KG is in Germany [S1]."
        if "gea" in q and "company type" in q:
            if "incumbent" in context_text.lower():
                return "GEA Group AG is an Incumbent [S1]."

        return "I don't have that information in my knowledge base."
