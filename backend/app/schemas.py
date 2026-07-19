from datetime import datetime
from pydantic import BaseModel, Field


class CompanyOut(BaseModel):
    id: int
    slug: str
    name: str
    country: str | None = None
    ai_category: str | None = None
    segment_tags: list[str] = []
    germany_presence: str | None = None
    company_type: str | None = None
    use_cases: list[str] = []
    top_german_customers: list[str] = []
    funding: str | None = None
    estimated_revenue: str | None = None
    maturity: int | None = None
    deployment_evidence: str | None = None
    website: str | None = None
    source: str
    status: str

    class Config:
        from_attributes = True


class CompanyListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CompanyOut]


class CompanyCreate(BaseModel):
    name: str
    country: str | None = None
    ai_category: str | None = None
    segment_tags: list[str] = []
    germany_presence: str | None = None
    company_type: str | None = None
    use_cases: list[str] = []
    top_german_customers: list[str] = []
    funding: str | None = None
    estimated_revenue: str | None = None
    maturity: int | None = None
    deployment_evidence: str | None = None
    website: str | None = None


class CompanyUpdate(BaseModel):
    name: str | None = None
    country: str | None = None
    ai_category: str | None = None
    segment_tags: list[str] | None = None
    germany_presence: str | None = None
    company_type: str | None = None
    use_cases: list[str] | None = None
    top_german_customers: list[str] | None = None
    funding: str | None = None
    estimated_revenue: str | None = None
    maturity: int | None = None
    deployment_evidence: str | None = None
    website: str | None = None


class ProblemOut(BaseModel):
    id: int
    category: str
    severity: int | None = None
    ai_solution_use_case: str | None = None
    affected_german_companies: list[str] = []
    financial_impact: str | None = None
    regulatory_triggers: str | None = None
    roi_benchmark: str | None = None
    payback_period: str | None = None
    rank: int | None = None

    class Config:
        from_attributes = True


class NewsArticleOut(BaseModel):
    id: int
    headline: str
    source: str | None = None
    published_at: datetime | None = None
    summary: str | None = None
    url: str
    relevance_score: float

    class Config:
        from_attributes = True


class NewsRefreshResult(BaseModel):
    company: str
    status: str
    stored: int
    fetched: int | None = None
    filtered_out: int | None = None
    detail: str | None = None


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)


class Citation(BaseModel):
    marker: str
    source_type: str
    source_id: int
    title: str
    url_or_slug: str


class AskResponse(BaseModel):
    answer: str
    sources: list[Citation]


class DiscoverRequest(BaseModel):
    sector: str
    country: str


class EvidenceItem(BaseModel):
    title: str
    url: str
    snippet: str


class DiscoveryCandidateOut(BaseModel):
    id: int
    sector: str
    country: str
    name: str
    proposed_fields: dict
    evidence: list[dict]
    confidence: float
    confidence_breakdown: dict
    status: str
    reviewer_notes: str

    class Config:
        from_attributes = True


class CandidateReviewAction(BaseModel):
    action: str  # "approve" | "reject"
    edited_fields: dict | None = None
    reviewer_notes: str | None = None


class AdminLoginRequest(BaseModel):
    password: str


class AdminLoginResponse(BaseModel):
    token: str
