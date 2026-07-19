import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Company, DiscoveryCandidate
from ..schemas import (
    AdminLoginRequest, AdminLoginResponse, DiscoverRequest, DiscoveryCandidateOut,
    CompanyCreate, CompanyUpdate, CompanyOut,
)
from ..services import discovery as discovery_service
from ..services import kb as kb_service

settings = get_settings()
router = APIRouter(prefix="/admin", tags=["admin"])

# In-memory token store. Simple by design -- the brief explicitly says a
# shared-password login is sufficient and full auth is optional. Swap for a
# real session/JWT store if you productionize this.
_valid_tokens: set[str] = set()


def require_admin(authorization: str | None = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing admin bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token not in _valid_tokens:
        raise HTTPException(status_code=401, detail="Invalid or expired admin token")
    return token


@router.post("/login", response_model=AdminLoginResponse)
def login(payload: AdminLoginRequest):
    if payload.password != settings.admin_password:
        raise HTTPException(status_code=401, detail="Incorrect admin password")
    token = secrets.token_urlsafe(32)
    _valid_tokens.add(token)
    return AdminLoginResponse(token=token)


# --------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------

@router.post("/discover", response_model=list[DiscoveryCandidateOut], dependencies=[Depends(require_admin)])
def discover(payload: DiscoverRequest, db: Session = Depends(get_db)):
    """Runs the full retrieve -> extract -> verify -> score -> dedup pipeline
    and persists survivors as status='pending'. Nothing here writes to
    `companies` -- that only happens via the /approve endpoint below."""
    candidates = discovery_service.run_discovery(db, payload.sector, payload.country)
    return candidates


@router.get("/discovery-candidates", response_model=list[DiscoveryCandidateOut], dependencies=[Depends(require_admin)])
def list_discovery_candidates(status: str | None = None, db: Session = Depends(get_db)):
    q = db.query(DiscoveryCandidate)
    if status:
        q = q.filter(DiscoveryCandidate.status == status)
    return q.order_by(DiscoveryCandidate.created_at.desc()).all()


@router.put("/discovery-candidates/{candidate_id}", response_model=DiscoveryCandidateOut,
            dependencies=[Depends(require_admin)])
def edit_discovery_candidate(candidate_id: int, edited_fields: dict, db: Session = Depends(get_db)):
    """Lets the admin correct/complete a candidate's proposed fields BEFORE
    approving -- e.g. fixing a mis-parsed website, or adding a missing use
    case the snippet actually supported but the extraction step missed.
    This never touches `companies`; it only edits the staged candidate row."""
    candidate = db.query(DiscoveryCandidate).get(candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail=f"No candidate with id {candidate_id}")
    if candidate.status != "pending":
        raise HTTPException(status_code=409, detail=f"Candidate is already '{candidate.status}', cannot edit")
    candidate.proposed_fields = {**candidate.proposed_fields, **edited_fields}
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return candidate


@router.post("/discovery-candidates/{candidate_id}/approve", response_model=DiscoveryCandidateOut,
             dependencies=[Depends(require_admin)])
def approve_discovery_candidate(candidate_id: int, db: Session = Depends(get_db)):
    """Re-validates name/website against current DB state to guard against a
    race (e.g. two admins approving similar candidates concurrently) before
    writing to `companies`, then indexes immediately -- no rebuild."""
    result = discovery_service.review_candidate(db, candidate_id, "approve")
    if not result:
        raise HTTPException(status_code=404, detail=f"No candidate with id {candidate_id}")
    return result


@router.post("/discovery-candidates/{candidate_id}/reject", response_model=DiscoveryCandidateOut,
             dependencies=[Depends(require_admin)])
def reject_discovery_candidate(candidate_id: int, db: Session = Depends(get_db)):
    result = discovery_service.review_candidate(db, candidate_id, "reject")
    if not result:
        raise HTTPException(status_code=404, detail=f"No candidate with id {candidate_id}")
    return result


# --------------------------------------------------------------------------
# Manual company management
# --------------------------------------------------------------------------

@router.get("/companies", response_model=list[CompanyOut], dependencies=[Depends(require_admin)])
def list_all_companies(db: Session = Depends(get_db)):
    """Admin-facing list -- unlike the public /companies endpoint, this
    returns companies regardless of status, so an admin can see everything
    that's been ingested/discovered/manually added."""
    return db.query(Company).order_by(Company.name).all()


@router.post("/companies", response_model=CompanyOut, dependencies=[Depends(require_admin)])
def create_company(payload: CompanyCreate, db: Session = Depends(get_db)):
    slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")
    if db.query(Company).filter(Company.slug == slug).one_or_none():
        raise HTTPException(status_code=409, detail=f"A company with slug '{slug}' already exists")

    company = Company(slug=slug, source="manual", status="approved", **payload.model_dump())
    db.add(company)
    db.commit()
    db.refresh(company)

    kb_service.upsert_chunk(
        db, source_type="company", source_id=company.id,
        content=kb_service.render_company_document(company),
        metadata={"slug": company.slug, "name": company.name},
    )
    return company


@router.put("/companies/{company_id}", response_model=CompanyOut, dependencies=[Depends(require_admin)])
def update_company(company_id: int, payload: CompanyUpdate, db: Session = Depends(get_db)):
    company = db.query(Company).get(company_id)
    if not company:
        raise HTTPException(status_code=404, detail=f"No company with id {company_id}")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(company, field, value)
    db.add(company)
    db.commit()
    db.refresh(company)

    # Re-index just this one chunk -- no rebuild.
    kb_service.upsert_chunk(
        db, source_type="company", source_id=company.id,
        content=kb_service.render_company_document(company),
        metadata={"slug": company.slug, "name": company.name},
    )
    return company
