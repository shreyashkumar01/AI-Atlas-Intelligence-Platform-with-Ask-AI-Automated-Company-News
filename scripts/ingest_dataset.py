from __future__ import annotations

import logging
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import func

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import SessionLocal, init_db
from app.models import Company, DiscoveryCandidate, KBChunk, NewsArticle, Problem, ProblemCompanyMapping, Sector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ingest_dataset")

DATA_DIR = ROOT / "data" / "atlas_dataset"


def normalize_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in {"nan", "none", "null"}:
            return None
        return cleaned
    return value


def split_multi_value(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    text = normalize_value(value)
    if not text:
        return []
    if ";" in text and "," in text:
        delimiter = ";"
    elif ";" in text:
        delimiter = ";"
    elif "," in text:
        delimiter = ","
    else:
        return [text]
    parts = [part.strip() for part in text.split(delimiter)]
    return [part for part in parts if part]


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", value.lower())
    cleaned = re.sub(r"[\s_-]+", "-", cleaned).strip("-")
    return cleaned or "item"


def build_problem_key(category: str | None, statement: str | None) -> str:
    category_value = normalize_value(category) or ""
    statement_value = normalize_value(statement) or ""
    return f"{category_value.lower()}::{statement_value.lower()}"


def upsert_kb_chunk(session, source_type: str, source_id: str, content: str, metadata: dict | None = None) -> KBChunk:
    metadata = metadata or {}
    chunk = session.query(KBChunk).filter(KBChunk.source_type == source_type, KBChunk.source_id == source_id).first()
    if chunk is None:
        chunk = KBChunk(source_type=source_type, source_id=source_id, content=content, chunk_metadata=metadata)
        session.add(chunk)
    else:
        chunk.content = content
        chunk.chunk_metadata = metadata
    return chunk


def upsert_company(session, row: dict[str, Any]) -> Company:
    name = normalize_value(row.get("Vendor Name"))
    if not name:
        raise ValueError("Company name is required")

    company = session.query(Company).filter(func.lower(Company.name) == name.lower()).first()
    if company is None:
        company = Company(name=name, slug=slugify(name), source="dataset", status="active")
        session.add(company)
    else:
        company.slug = company.slug or slugify(name)

    company.country = normalize_value(row.get("Country"))
    company.ai_category = normalize_value(row.get("AI Category"))
    company.segment_tags = split_multi_value(row.get("Seg Tags"))
    company.germany_presence = normalize_value(row.get("Germany Presence"))
    company.company_type = normalize_value(row.get("Company Type"))
    company.use_cases = split_multi_value(row.get("F&B AI Use Case"))
    company.customers = split_multi_value(row.get("Top Germany F&B Customers"))
    company.funding = normalize_value(row.get("Funding"))
    company.est_revenue = normalize_value(row.get("Est. Revenue"))
    company.maturity = normalize_value(row.get("Maturity"))
    company.deployment_evidence = normalize_value(row.get("Top Deployment Evidence"))
    company.website = normalize_value(row.get("Website"))

    session.flush()
    content = (
        f"Company {company.name}. Country: {company.country or 'unknown'}. "
        f"Type: {company.company_type or 'unknown'}. Customers: {', '.join(company.customers or [])}."
    )
    upsert_kb_chunk(
        session,
        source_type="company",
        source_id=f"company:{company.slug}",
        content=content,
        metadata={"company_name": company.name, "company_slug": company.slug, "source": "dataset"},
    )
    return company


def upsert_problem(session, row: dict[str, Any]) -> Problem:
    category = normalize_value(row.get("Category"))
    statement = normalize_value(row.get("Problem Statement"))
    natural_key = build_problem_key(category, statement)
    problem = session.query(Problem).filter(Problem.natural_key == natural_key).first()
    if problem is None:
        problem = Problem(category=category or "Unknown", problem_statement=statement or "", natural_key=natural_key)
        session.add(problem)

    problem.category = category or problem.category
    problem.problem_statement = statement or problem.problem_statement
    problem.seg_tags = split_multi_value(row.get("Seg Tags"))
    problem.vc_stage = normalize_value(row.get("VC Stage"))
    problem.severity = normalize_value(row.get("Severity"))
    problem.ai_use_case_solution = normalize_value(row.get("AI Use Case Solution"))
    problem.affected_germany_companies = normalize_value(row.get("Affected Germany Companies"))
    problem.financial_impact = normalize_value(row.get("Financial Impact (€)"))
    problem.regulatory_trigger = normalize_value(row.get("Regulatory Trigger"))
    problem.problem_type = normalize_value(row.get("Problem Type"))
    problem.natural_key = natural_key

    session.flush()
    content = (
        f"Problem: {problem.problem_statement}. Category: {problem.category}. "
        f"Solution: {problem.ai_use_case_solution or 'n/a'}. Regulatory trigger: {problem.regulatory_trigger or 'n/a'}."
    )
    upsert_kb_chunk(
        session,
        source_type="problem",
        source_id=f"problem:{problem.id}",
        content=content,
        metadata={"problem_category": problem.category, "problem_statement": problem.problem_statement, "source": "dataset"},
    )
    return problem


def upsert_sector(session, row: dict[str, Any]) -> Sector:
    segment_name = normalize_value(row.get("Segment Name"))
    if not segment_name:
        raise ValueError("Sector name is required")
    sector = session.query(Sector).filter(func.lower(Sector.segment_name) == segment_name.lower()).first()
    if sector is None:
        sector = Sector(segment_name=segment_name, slug=slugify(segment_name))
        session.add(sector)

    sector.definition = normalize_value(row.get("Definition"))
    sector.key_germany_companies = split_multi_value(row.get("Key Germany Companies"))
    sector.ai_adoption = normalize_value(row.get("AI Adoption"))
    sector.de_market_size = normalize_value(row.get("DE Market Size"))
    sector.regulatory_complexity = normalize_value(row.get("Regulatory Complexity"))
    sector.platform_priority = normalize_value(row.get("Platform Priority"))
    sector.primary_ai_entry_point = normalize_value(row.get("Primary AI Entry Point"))

    session.flush()
    upsert_kb_chunk(
        session,
        source_type="sector",
        source_id=f"sector:{sector.slug}",
        content=f"Sector: {sector.segment_name}. Definition: {sector.definition or 'n/a'}.",
        metadata={"segment_name": sector.segment_name, "sector_slug": sector.slug, "source": "dataset"},
    )
    return sector


def parse_ranked_vendor_names(raw_value: str | None) -> list[str]:
    text = normalize_value(raw_value) or ""
    if not text:
        return []
    matches = re.findall(r"\d+\.\s*([^0-9][^0-9]+?)(?=(?:\d+\.\s)|$)", text)
    return [match.strip() for match in matches if match.strip()]


def normalize_name(text: str | None) -> str:
    text = normalize_value(text) or ""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def normalize_text(text: str | None) -> str:
    text = normalize_value(text) or ""
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def match_company(session, vendor_name: str) -> Company | None:
    normalized_vendor = normalize_name(vendor_name)
    if not normalized_vendor:
        return None

    company = session.query(Company).filter(func.lower(Company.name) == vendor_name.lower()).first()
    if company:
        return company

    candidates = session.query(Company).all()
    best_match = None
    best_score = 0
    for candidate in candidates:
        normalized_candidate = normalize_name(candidate.name)
        if not normalized_candidate:
            continue
        if normalized_candidate == normalized_vendor:
            return candidate
        if normalized_candidate in normalized_vendor or normalized_vendor in normalized_candidate:
            score = max(len(normalized_candidate), len(normalized_vendor))
        else:
            score = 0
        if score > best_score:
            best_score = score
            best_match = candidate
    return best_match if best_score >= 4 else None


def match_problem(session, problem_statement: str) -> Problem | None:
    normalized_problem = normalize_text(problem_statement)
    if not normalized_problem:
        return None

    direct_match = session.query(Problem).filter(func.lower(Problem.problem_statement) == problem_statement.lower()).first()
    if direct_match:
        return direct_match

    candidates = session.query(Problem).all()
    best_match = None
    best_score = 0.0
    for candidate in candidates:
        normalized_candidate = normalize_text(candidate.problem_statement)
        if not normalized_candidate:
            continue
        if normalized_candidate == normalized_problem:
            return candidate

        score = SequenceMatcher(None, normalized_problem, normalized_candidate).ratio()
        if score > best_score:
            best_score = score
            best_match = candidate

    return best_match if best_score >= 0.28 else None


def ingest_companies(session) -> int:
    path = DATA_DIR / "companies_germany.csv"
    df = pd.read_csv(path)
    for row in df.to_dict(orient="records"):
        upsert_company(session, row)
    return session.query(Company).count()


def ingest_problems(session) -> int:
    path = DATA_DIR / "problems_germany.csv"
    df = pd.read_csv(path)
    for row in df.to_dict(orient="records"):
        upsert_problem(session, row)
    return session.query(Problem).count()


def ingest_sectors(session) -> int:
    path = DATA_DIR / "sectors_reference.csv"
    df = pd.read_csv(path)
    for row in df.to_dict(orient="records"):
        upsert_sector(session, row)
    return session.query(Sector).count()


def ingest_mappings(session) -> int:
    path = DATA_DIR / "problem_company_mapping.csv"
    df = pd.read_csv(path)
    for row in df.to_dict(orient="records"):
        problem_statement = normalize_value(row.get("Problem Statement"))
        if not problem_statement:
            continue

        problem = match_problem(session, problem_statement)
        if problem is None:
            logger.warning("Could not find problem for mapping: %s", problem_statement)
            continue

        vendor_names = parse_ranked_vendor_names(normalize_value(row.get("Germany Vendors (ranked)")))
        company = None
        for vendor_name in vendor_names:
            company = match_company(session, vendor_name)
            if company is not None:
                break
            logger.warning("Could not find company for mapping vendor '%s'", vendor_name)

        if company is None:
            logger.warning("No mapped companies were resolved for problem: %s", problem_statement)

        source_key = f"{problem.id}|{problem_statement}|{';'.join(vendor_names)}"
        existing_mapping = session.query(ProblemCompanyMapping).filter(ProblemCompanyMapping.source_key == source_key).first()
        if existing_mapping is not None:
            continue

        mapping = ProblemCompanyMapping(
            problem_id=problem.id,
            company_id=company.id if company else None,
            source_key=source_key,
            source_name="dataset",
        )
        session.add(mapping)
    return session.query(ProblemCompanyMapping).count()


def main() -> None:
    init_db()
    session = SessionLocal()
    try:
        ingest_sectors(session)
        ingest_problems(session)
        ingest_companies(session)
        ingest_mappings(session)
        session.commit()

        company_count = session.query(Company).count()
        problem_count = session.query(Problem).count()
        mapping_count = session.query(ProblemCompanyMapping).count()
        sector_count = session.query(Sector).count()
        news_count = session.query(NewsArticle).count()
        kb_count = session.query(KBChunk).count()
        candidate_count = session.query(DiscoveryCandidate).count()

        print(f"companies={company_count}")
        print(f"problems={problem_count}")
        print(f"mappings={mapping_count}")
        print(f"sectors={sector_count}")
        print(f"news_articles={news_count}")
        print(f"kb_chunks={kb_count}")
        print(f"discovery_candidates={candidate_count}")
    finally:
        session.close()


if __name__ == "__main__":
    main()
