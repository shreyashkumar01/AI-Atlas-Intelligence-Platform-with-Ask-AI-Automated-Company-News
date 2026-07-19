from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Company, Problem, ProblemCompanyMapping, NewsArticle
from ..schemas import (
    CompanyOut, CompanyListOut, ProblemOut, NewsArticleOut, NewsRefreshResult,
)
from ..services.news import fetch_company_news

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("", response_model=CompanyListOut)
def list_companies(
    segment: str | None = Query(None, description="Filter by segment tag (substring match)"),
    type: str | None = Query(None, description="Filter by company_type (exact match)"),
    q: str | None = Query(None, description="Free-text search over name/use_cases"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    query = db.query(Company).filter(Company.status == "approved")

    if type:
        query = query.filter(Company.company_type == type)
    if segment:
        # JSON list filtering: SQLite/py-side filter for portability across
        # SQLite and Postgres without relying on a specific JSON operator.
        query = [c for c in query.all() if any(segment.lower() in t.lower() for t in (c.segment_tags or []))]
    else:
        query = query.all()

    if q:
        ql = q.lower()
        query = [
            c for c in query
            if ql in c.name.lower()
            or any(ql in u.lower() for u in (c.use_cases or []))
            or (c.ai_category and ql in c.ai_category.lower())
        ]

    total = len(query)
    start = (page - 1) * page_size
    page_items = query[start:start + page_size]

    return CompanyListOut(total=total, page=page, page_size=page_size, items=page_items)


@router.get("/{slug}", response_model=CompanyOut)
def get_company(slug: str, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.slug == slug).one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail=f"No company found with slug '{slug}'")
    return company


@router.get("/{slug}/problems", response_model=list[ProblemOut])
def get_company_problems(slug: str, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.slug == slug).one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail=f"No company found with slug '{slug}'")

    results: list[ProblemOut] = []
    mappings = db.query(ProblemCompanyMapping).all()
    for m in mappings:
        vendor_names = m.ranked_vendor_names or []
        if company.name not in vendor_names and company.id not in (m.ranked_vendor_ids or []):
            continue
        problem = db.query(Problem).get(m.problem_id) if m.problem_id else None
        rank = vendor_names.index(company.name) + 1 if company.name in vendor_names else None
        if problem:
            results.append(ProblemOut(
                id=problem.id, category=problem.category, severity=problem.severity,
                ai_solution_use_case=problem.ai_solution_use_case,
                affected_german_companies=problem.affected_german_companies or [],
                financial_impact=problem.financial_impact,
                regulatory_triggers=problem.regulatory_triggers,
                roi_benchmark=m.roi_benchmark, payback_period=m.payback_period, rank=rank,
            ))
    results.sort(key=lambda r: (r.rank is None, r.rank or 0))
    return results


@router.get("/{slug}/news", response_model=list[NewsArticleOut])
def get_company_news(slug: str, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.slug == slug).one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail=f"No company found with slug '{slug}'")
    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.company_id == company.id)
        .order_by(NewsArticle.published_at.desc())
        .all()
    )
    return articles  # empty list -> frontend renders the honest "No recent news found" state


@router.post("/{slug}/news/refresh", response_model=NewsRefreshResult)
def refresh_company_news(slug: str, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.slug == slug).one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail=f"No company found with slug '{slug}'")
    report = fetch_company_news(db, company)
    return NewsRefreshResult(**report)
