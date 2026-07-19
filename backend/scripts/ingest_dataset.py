"""
Phase 1: ingest atlas_dataset/*.csv into the relational schema.

Usage:
    python -m scripts.ingest_dataset

Idempotent by design: re-running this script upserts on natural keys instead
of inserting duplicates, so `python -m scripts.ingest_dataset` run twice in a
row leaves row counts unchanged.

Column-name robustness: the real atlas_dataset.zip CSVs may use slightly
different header casing/wording than this sample dataset. COLUMN_ALIASES
below maps a few likely variants to our canonical field names -- check the
real CSV headers on Day 0 and extend this dict if needed rather than
renaming columns by hand in the file.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow `from app...` imports

from app.db import SessionLocal, init_db
from app.models import Company, Problem, Sector, ProblemCompanyMapping

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "atlas_dataset"

COLUMN_ALIASES = {
    "ai_category": "ai_category",
    "segment_tags": "segment_tags",
    "germany_presence": "germany_presence",
    "company_type": "company_type",
    "use_cases": "use_cases",
    "f_b_ai_use_cases": "use_cases",
    "top_german_customers": "top_german_customers",
    "estimated_revenue": "estimated_revenue",
    "deployment_evidence": "deployment_evidence",
    "financial_impact": "financial_impact",
    "regulatory_triggers": "regulatory_triggers",
    "ai_solution_use_case": "ai_solution_use_case",
    "affected_german_companies": "affected_german_companies",
    "problem_category": "problem_category",
    "ranked_vendors": "ranked_vendor_names",
    "ranked_german_vendors": "ranked_vendor_names",
    "roi_benchmark": "roi_benchmark",
    "payback_period": "payback_period",
    "segment_name": "segment_name",
    "key_german_companies": "key_german_companies",
    "ai_adoption": "ai_adoption",
    "market_size": "market_size",
    "regulatory_complexity": "regulatory_complexity",
    "primary_ai_entry_point": "primary_ai_entry_point",
}


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    def norm(col: str) -> str:
        # First collapse whitespace/punctuation to underscores so "AI Category",
        # "ai_category", and "ai-category" all land on the same key before we
        # consult the alias table -- real-dataset header style may differ from
        # this sample dataset's.
        key = re.sub(r"[^a-z0-9]+", "_", col.strip().lower()).strip("_")
        return COLUMN_ALIASES.get(key, key)
    df.columns = [norm(c) for c in df.columns]
    return df


def _clean_scalar(value):
    if pd.isna(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _split_multi(value, delimiters=(";", ",")) -> list[str]:
    """Split a messy multi-value cell into a clean list[str]. Tries ';' first
    (the more common separator in this dataset), falls back to ','.
    Handles blanks and stray whitespace."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    text = str(value).strip()
    if not text:
        return []
    for d in delimiters:
        if d in text:
            return [p.strip() for p in text.split(d) if p.strip()]
    return [text]


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def ingest_companies(db, path: Path) -> dict[str, int]:
    df = _normalize_columns(pd.read_csv(path))
    upserted = 0
    for _, row in df.iterrows():
        name = _clean_scalar(row.get("name"))
        if not name:
            continue
        slug = _slugify(name)
        company = db.query(Company).filter(Company.slug == slug).one_or_none()
        if not company:
            company = Company(slug=slug, name=name, source="dataset", status="approved")

        company.name = name
        company.country = _clean_scalar(row.get("country"))
        company.ai_category = _clean_scalar(row.get("ai_category"))
        company.segment_tags = _split_multi(row.get("segment_tags"))
        company.germany_presence = _clean_scalar(row.get("germany_presence"))
        company.company_type = _clean_scalar(row.get("company_type"))
        company.use_cases = _split_multi(row.get("use_cases"))
        company.top_german_customers = _split_multi(row.get("top_german_customers"))
        company.funding = _clean_scalar(row.get("funding"))
        company.estimated_revenue = _clean_scalar(row.get("estimated_revenue"))
        maturity = _clean_scalar(row.get("maturity"))
        company.maturity = int(maturity) if maturity is not None else None
        company.deployment_evidence = _clean_scalar(row.get("deployment_evidence"))
        company.website = _clean_scalar(row.get("website"))

        db.add(company)
        upserted += 1
    db.commit()
    return {"companies_upserted": upserted}


def ingest_problems(db, path: Path) -> dict[str, int]:
    df = _normalize_columns(pd.read_csv(path))
    upserted = 0
    for _, row in df.iterrows():
        category = _clean_scalar(row.get("category"))
        if not category:
            continue
        # Natural key: category text is the closest thing to unique in this
        # table; if the real dataset has duplicate categories with different
        # text, extend this to (category, ai_solution_use_case) instead.
        problem = db.query(Problem).filter(Problem.category == category).one_or_none()
        if not problem:
            problem = Problem(category=category)

        severity = _clean_scalar(row.get("severity"))
        problem.severity = int(severity) if severity is not None else None
        problem.ai_solution_use_case = _clean_scalar(row.get("ai_solution_use_case"))
        problem.affected_german_companies = _split_multi(row.get("affected_german_companies"))
        problem.financial_impact = _clean_scalar(row.get("financial_impact"))
        problem.regulatory_triggers = _clean_scalar(row.get("regulatory_triggers"))

        db.add(problem)
        upserted += 1
    db.commit()
    return {"problems_upserted": upserted}


def ingest_sectors(db, path: Path) -> dict[str, int]:
    df = _normalize_columns(pd.read_csv(path))
    upserted = 0
    for _, row in df.iterrows():
        segment_name = _clean_scalar(row.get("segment_name"))
        if not segment_name:
            continue
        sector = db.query(Sector).filter(Sector.segment_name == segment_name).one_or_none()
        if not sector:
            sector = Sector(segment_name=segment_name)

        sector.definition = _clean_scalar(row.get("definition"))
        sector.key_german_companies = _split_multi(row.get("key_german_companies"))
        sector.ai_adoption = _clean_scalar(row.get("ai_adoption"))
        sector.market_size = _clean_scalar(row.get("market_size"))
        sector.regulatory_complexity = _clean_scalar(row.get("regulatory_complexity"))
        sector.primary_ai_entry_point = _clean_scalar(row.get("primary_ai_entry_point"))

        db.add(sector)
        upserted += 1
    db.commit()
    return {"sectors_upserted": upserted}


def ingest_mapping(db, path: Path) -> dict[str, int]:
    df = _normalize_columns(pd.read_csv(path))
    upserted, unmatched_vendors = 0, []

    # Build a name -> id lookup once; case-insensitive since source data casing
    # is inconsistent between the mapping file and the companies file.
    company_lookup = {c.name.strip().lower(): c.id for c in db.query(Company).all()}
    problem_lookup = {p.category.strip().lower(): p.id for p in db.query(Problem).all()}

    for _, row in df.iterrows():
        problem_category = _clean_scalar(row.get("problem_category"))
        segment = _clean_scalar(row.get("segment"))
        if not problem_category:
            continue

        vendor_names = _split_multi(row.get("ranked_vendor_names"))
        vendor_ids = []
        for v in vendor_names:
            vid = company_lookup.get(v.strip().lower())
            if vid:
                vendor_ids.append(vid)
            else:
                unmatched_vendors.append(v)

        problem_id = problem_lookup.get(problem_category.strip().lower())

        # Natural key: (problem_category, segment) -- matches how this staging
        # file is structured (one row per problem/segment combo).
        existing = (
            db.query(ProblemCompanyMapping)
            .filter(ProblemCompanyMapping.problem_category == problem_category,
                    ProblemCompanyMapping.segment == segment)
            .one_or_none()
        )
        if not existing:
            existing = ProblemCompanyMapping(problem_category=problem_category, segment=segment)

        existing.problem_id = problem_id
        existing.ranked_vendor_names = vendor_names
        existing.ranked_vendor_ids = vendor_ids
        existing.roi_benchmark = _clean_scalar(row.get("roi_benchmark"))
        existing.payback_period = _clean_scalar(row.get("payback_period"))

        db.add(existing)
        upserted += 1

    db.commit()
    if unmatched_vendors:
        print(f"  [warn] {len(unmatched_vendors)} vendor name(s) in the mapping file did not "
              f"match any company by name (logged, not dropped from the row): "
              f"{sorted(set(unmatched_vendors))[:10]}")
    return {"mapping_upserted": upserted}


def main():
    init_db()
    db = SessionLocal()
    try:
        print("Ingesting companies...")
        print(" ", ingest_companies(db, DATA_DIR / "companies_germany.csv"))
        print("Ingesting problems...")
        print(" ", ingest_problems(db, DATA_DIR / "problems_germany.csv"))
        print("Ingesting sectors...")
        print(" ", ingest_sectors(db, DATA_DIR / "sectors_reference.csv"))
        print("Ingesting problem-company mapping (run after companies & problems)...")
        print(" ", ingest_mapping(db, DATA_DIR / "problem_company_mapping.csv"))

        from app.models import Company, Problem, Sector, ProblemCompanyMapping as PCM
        print("\nFinal row counts:")
        print("  companies:", db.query(Company).count())
        print("  problems:", db.query(Problem).count())
        print("  sectors:", db.query(Sector).count())
        print("  problem_company_mapping:", db.query(PCM).count())
    finally:
        db.close()


if __name__ == "__main__":
    main()
