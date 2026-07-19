import logging
import math
import os
import re
from contextlib import asynccontextmanager
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select, func

from app.database import SessionLocal, init_db
from app.models import Company, NewsArticle, Problem, ProblemCompanyMapping, DiscoveryCandidate, KBChunk
from services.ask_service import ask
from services.news_orchestrator import fetch_all_company_news, fetch_company_news
from services.news_provider import get_news_provider
from services.discovery import run_discovery, verify_website_url, calculate_confidence
from services.kb import upsert_chunk, render_company_document

load_dotenv()
logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _daily_news_job() -> None:
    db = SessionLocal()
    try:
        provider = get_news_provider()
        fetch_all_company_news(db, provider, use_llm_filter=False)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if not scheduler.running:
        scheduler.add_job(_daily_news_job, "cron", hour=2, minute=0, id="daily_company_news")
        scheduler.start()
        logger.info("News scheduler started (daily at 02:00)")
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title="AI Atlas", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    question: str


def _serialize_company(company: Company) -> dict[str, Any]:
    return {
        "id": company.id,
        "name": company.name,
        "slug": company.slug,
        "country": company.country,
        "ai_category": company.ai_category,
        "segment_tags": company.segment_tags or [],
        "germany_presence": company.germany_presence,
        "company_type": company.company_type,
        "use_cases": company.use_cases or [],
        "customers": company.customers or [],
        "funding": company.funding,
        "est_revenue": company.est_revenue,
        "maturity": company.maturity,
        "deployment_evidence": company.deployment_evidence,
        "website": company.website,
        "source": company.source,
        "status": company.status,
        "created_at": company.created_at.isoformat() if company.created_at else None,
        "updated_at": company.updated_at.isoformat() if company.updated_at else None,
    }


def _serialize_problem(problem: Problem, mapping: ProblemCompanyMapping | None = None) -> dict[str, Any]:
    return {
        "id": problem.id,
        "category": problem.category,
        "problem_statement": problem.problem_statement,
        "seg_tags": problem.seg_tags or [],
        "vc_stage": problem.vc_stage,
        "severity": problem.severity,
        "ai_use_case_solution": problem.ai_use_case_solution,
        "affected_germany_companies": problem.affected_germany_companies,
        "financial_impact": problem.financial_impact,
        "regulatory_trigger": problem.regulatory_trigger,
        "problem_type": problem.problem_type,
        "natural_key": problem.natural_key,
        "source_key": mapping.source_key if mapping else None,
        "source_name": mapping.source_name if mapping else None,
    }


def _serialize_news(article: NewsArticle) -> dict[str, Any]:
    return {
        "id": article.id,
        "title": article.title,
        "headline": article.title,
        "url": article.url,
        "published_at": article.published_at.isoformat() if article.published_at else None,
        "source": article.source,
        "summary": article.summary,
        "relevance_score": article.relevance_score,
        "is_relevant": bool(article.is_relevant),
        "fetched_at": article.fetched_at.isoformat() if article.fetched_at else None,
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask")
def ask_endpoint(request: AskRequest) -> dict[str, object]:
    return ask(request.question)


@app.get("/companies")
def list_companies(
    segment: str | None = Query(default=None, description="Filter by segment tag"),
    type: str | None = Query(default=None, alias="type", description="Filter by company type"),
    q: str | None = Query(default=None, description="Search by company name, country, or attributes"),
    page: int = Query(default=1, ge=1, description="1-based page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Rows per page"),
) -> dict[str, Any]:
    with SessionLocal() as session:
        companies = session.scalars(select(Company).order_by(Company.name.asc())).all()

    segment_term = (segment or "").strip().lower()
    type_term = (type or "").strip().lower()
    search_term = (q or "").strip().lower()

    filtered: list[Company] = []
    for company in companies:
        if segment_term:
            tags = [str(tag).lower() for tag in (company.segment_tags or [])]
            if segment_term not in tags:
                continue
        if type_term and type_term not in (company.company_type or "").lower():
            continue
        if search_term:
            haystack = " ".join(
                [
                    company.name or "",
                    company.country or "",
                    company.ai_category or "",
                    company.company_type or "",
                    company.funding or "",
                    company.maturity or "",
                    company.website or "",
                    *[str(tag) for tag in (company.segment_tags or [])],
                    *[str(item) for item in (company.use_cases or [])],
                    *[str(item) for item in (company.customers or [])],
                ]
            ).lower()
            if search_term not in haystack:
                continue
        filtered.append(company)

    total = len(filtered)
    pages = max(1, math.ceil(total / page_size)) if total else 1
    start = (page - 1) * page_size
    end = start + page_size
    page_items = filtered[start:end]

    return {
        "items": [_serialize_company(company) for company in page_items],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "pages": pages,
            "has_next": page < pages,
            "has_prev": page > 1,
        },
    }


@app.get("/companies/{slug}")
def get_company(slug: str) -> dict[str, Any]:
    with SessionLocal() as session:
        company = session.scalar(select(Company).where(Company.slug == slug))

    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    return {"company": _serialize_company(company)}


@app.get("/companies/{slug}/problems")
def get_company_problems(slug: str) -> dict[str, Any]:
    with SessionLocal() as session:
        company = session.scalar(select(Company).where(Company.slug == slug))
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")

        rows = session.execute(
            select(Problem, ProblemCompanyMapping)
            .join(ProblemCompanyMapping, Problem.id == ProblemCompanyMapping.problem_id)
            .where(ProblemCompanyMapping.company_id == company.id)
            .order_by(Problem.category.asc(), Problem.problem_statement.asc())
        ).all()

    items = [_serialize_problem(problem, mapping) for problem, mapping in rows]
    return {"items": items}


@app.get("/companies/{slug}/news")
def get_company_news(slug: str) -> dict[str, Any]:
    with SessionLocal() as session:
        company = session.scalar(select(Company).where(Company.slug == slug))
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")

        articles = session.scalars(
            select(NewsArticle)
            .where(NewsArticle.company_id == company.id)
            .order_by(NewsArticle.published_at.desc().nulls_last(), NewsArticle.created_at.desc())
        ).all()

    return {"items": [_serialize_news(article) for article in articles]}


@app.post("/companies/{slug}/news/refresh")
def refresh_company_news(slug: str) -> dict[str, Any]:
    with SessionLocal() as session:
        company = session.scalar(select(Company).where(Company.slug == slug))
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")

        use_llm = os.getenv("NEWS_LLM_FILTER", "false").lower() in {"1", "true", "yes"}
        stored = fetch_company_news(
            company,
            session,
            get_news_provider(),
            use_llm_filter=use_llm,
        )

    return {
        "status": "success",
        "stored": stored,
        "message": (
            f"Stored {stored} new articles for {company.name}."
            if stored
            else f"No recent news found for {company.name}."
        ),
    }


# Admin Dashboard APIs
def slugify(value: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", value.lower())
    cleaned = re.sub(r"[\s_-]+", "-", cleaned).strip("-")
    return cleaned or "item"


def verify_admin_token(authorization: str | None = Header(None)) -> str:
    admin_pw = os.getenv("ADMIN_PASSWORD", "admin123")
    if not authorization:
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization.replace("Bearer ", "").strip()
    if token != admin_pw and token != "admin-token-xyz":
        raise HTTPException(status_code=401, detail="Unauthorized")
    return token


class LoginRequest(BaseModel):
    password: str


@app.post("/admin/login")
def admin_login(req: LoginRequest) -> dict[str, str]:
    admin_pw = os.getenv("ADMIN_PASSWORD", "admin123")
    if req.password == admin_pw:
        return {"token": "admin-token-xyz"}
    raise HTTPException(status_code=401, detail="Invalid password")


class DiscoverRequest(BaseModel):
    sector: str
    country: str


@app.post("/admin/discover", dependencies=[Depends(verify_admin_token)])
def admin_discover(req: DiscoverRequest) -> dict[str, Any]:
    with SessionLocal() as session:
        try:
            survivors = run_discovery(req.sector, req.country, session)
            return {
                "status": "success",
                "count": len(survivors),
                "candidates": [
                    {
                        "id": c.id,
                        "company_name": c.company_name,
                        "proposed_fields": c.proposed_fields,
                        "evidence": c.evidence,
                        "confidence": c.confidence,
                        "status": c.status,
                    }
                    for c in survivors
                ],
            }
        except Exception as exc:
            logger.exception("Error in discovery pipeline")
            raise HTTPException(status_code=500, detail=str(exc))


@app.get("/admin/discovery-candidates", dependencies=[Depends(verify_admin_token)])
def get_discovery_candidates() -> dict[str, Any]:
    with SessionLocal() as session:
        candidates = session.scalars(
            select(DiscoveryCandidate)
            .where(DiscoveryCandidate.status == "pending")
            .order_by(DiscoveryCandidate.created_at.desc())
        ).all()
        return {
            "items": [
                {
                    "id": c.id,
                    "company_name": c.company_name,
                    "proposed_fields": c.proposed_fields,
                    "evidence": c.evidence,
                    "confidence": c.confidence,
                    "status": c.status,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
                for c in candidates
            ]
        }


@app.post("/admin/discovery-candidates/{id}/approve", dependencies=[Depends(verify_admin_token)])
def approve_candidate(id: int) -> dict[str, Any]:
    with SessionLocal() as session:
        candidate = session.scalar(select(DiscoveryCandidate).where(DiscoveryCandidate.id == id))
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        if candidate.status != "pending":
            raise HTTPException(status_code=400, detail="Candidate is not pending")

        fields = candidate.proposed_fields
        name = fields.get("name") or candidate.company_name
        slug = slugify(name)

        # Re-verify name duplication to avoid race conditions
        existing = session.scalar(select(Company).where(func.lower(Company.name) == name.lower()))
        if existing:
            candidate.status = "rejected"
            session.commit()
            raise HTTPException(status_code=400, detail="Company already exists in directory")

        # Copy candidate proposed fields into Company model
        company = Company(
            name=name,
            slug=slug,
            country=fields.get("country"),
            ai_category=fields.get("ai_category"),
            segment_tags=fields.get("segment_tags") or [],
            germany_presence=fields.get("germany_presence"),
            company_type=fields.get("company_type"),
            use_cases=fields.get("use_cases") or [],
            customers=fields.get("customers") or [],
            funding=fields.get("funding"),
            est_revenue=fields.get("est_revenue"),
            maturity=fields.get("maturity"),
            deployment_evidence=fields.get("deployment_evidence"),
            website=fields.get("website"),
            source="discovery",
            status="active",
        )
        session.add(company)
        session.flush()

        candidate.status = "approved"

        # Direct KB upsert so retrieval refreshes without app rebuild
        document = render_company_document(company)
        upsert_chunk(
            session,
            source_type="company",
            source_id=f"company:{company.slug}",
            content=document,
            metadata={"company_name": company.name, "company_slug": company.slug},
        )

        session.commit()
        return {"status": "success", "company_id": company.id, "company_slug": company.slug}


@app.post("/admin/discovery-candidates/{id}/reject", dependencies=[Depends(verify_admin_token)])
def reject_candidate(id: int) -> dict[str, str]:
    with SessionLocal() as session:
        candidate = session.scalar(select(DiscoveryCandidate).where(DiscoveryCandidate.id == id))
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        candidate.status = "rejected"
        session.commit()
        return {"status": "success"}


class EditCandidateRequest(BaseModel):
    proposed_fields: dict[str, Any]


@app.put("/admin/discovery-candidates/{id}", dependencies=[Depends(verify_admin_token)])
def edit_candidate(id: int, req: EditCandidateRequest) -> dict[str, Any]:
    with SessionLocal() as session:
        candidate = session.scalar(select(DiscoveryCandidate).where(DiscoveryCandidate.id == id))
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")

        candidate.proposed_fields = req.proposed_fields
        website = req.proposed_fields.get("website") or ""
        url_verified = verify_website_url(website)
        candidate.confidence = calculate_confidence(req.proposed_fields, url_verified)

        session.commit()
        return {
            "status": "success",
            "candidate": {
                "id": candidate.id,
                "company_name": candidate.company_name,
                "proposed_fields": candidate.proposed_fields,
                "confidence": candidate.confidence,
                "status": candidate.status,
            },
        }


class CompanyRequest(BaseModel):
    name: str
    country: str | None = None
    ai_category: str | None = None
    segment_tags: list[str] | None = None
    germany_presence: str | None = None
    company_type: str | None = None
    use_cases: list[str] | None = None
    customers: list[str] | None = None
    funding: str | None = None
    est_revenue: str | None = None
    maturity: str | None = None
    deployment_evidence: str | None = None
    website: str | None = None


@app.get("/admin/companies", dependencies=[Depends(verify_admin_token)])
def get_admin_companies() -> dict[str, Any]:
    with SessionLocal() as session:
        companies = session.scalars(select(Company).order_by(Company.name.asc())).all()
        return {"items": [_serialize_company(c) for c in companies]}


@app.post("/admin/companies", dependencies=[Depends(verify_admin_token)])
def add_company(req: CompanyRequest) -> dict[str, Any]:
    with SessionLocal() as session:
        existing = session.scalar(select(Company).where(func.lower(Company.name) == req.name.lower()))
        if existing:
            raise HTTPException(status_code=400, detail="Company name already exists")

        slug = slugify(req.name)
        company = Company(
            name=req.name,
            slug=slug,
            country=req.country,
            ai_category=req.ai_category,
            segment_tags=req.segment_tags or [],
            germany_presence=req.germany_presence,
            company_type=req.company_type,
            use_cases=req.use_cases or [],
            customers=req.customers or [],
            funding=req.funding,
            est_revenue=req.est_revenue,
            maturity=req.maturity,
            deployment_evidence=req.deployment_evidence,
            website=req.website,
            source="manual",
            status="active",
        )
        session.add(company)
        session.flush()

        # Direct KB upsert so retrieval refreshes without app rebuild
        document = render_company_document(company)
        upsert_chunk(
            session,
            source_type="company",
            source_id=f"company:{company.slug}",
            content=document,
            metadata={"company_name": company.name, "company_slug": company.slug},
        )

        session.commit()
        return {"status": "success", "company": _serialize_company(company)}


@app.put("/admin/companies/{id}", dependencies=[Depends(verify_admin_token)])
def edit_company(id: int, req: CompanyRequest) -> dict[str, Any]:
    with SessionLocal() as session:
        company = session.scalar(select(Company).where(Company.id == id))
        if not company:
            raise HTTPException(status_code=404, detail="Company not found")

        if company.name.lower() != req.name.lower():
            existing = session.scalar(select(Company).where(func.lower(Company.name) == req.name.lower()))
            if existing:
                raise HTTPException(status_code=400, detail="Company name already exists")
            company.slug = slugify(req.name)

        company.name = req.name
        company.country = req.country
        company.ai_category = req.ai_category
        company.segment_tags = req.segment_tags or []
        company.germany_presence = req.germany_presence
        company.company_type = req.company_type
        company.use_cases = req.use_cases or []
        company.customers = req.customers or []
        company.funding = req.funding
        company.est_revenue = req.est_revenue
        company.maturity = req.maturity
        company.deployment_evidence = req.deployment_evidence
        company.website = req.website

        session.flush()

        # Direct KB upsert so retrieval refreshes without app rebuild
        document = render_company_document(company)
        upsert_chunk(
            session,
            source_type="company",
            source_id=f"company:{company.slug}",
            content=document,
            metadata={"company_name": company.name, "company_slug": company.slug},
        )

        session.commit()
        return {"status": "success", "company": _serialize_company(company)}
