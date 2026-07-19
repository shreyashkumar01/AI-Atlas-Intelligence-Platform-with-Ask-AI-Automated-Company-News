import datetime as dt

from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, ForeignKey, LargeBinary, Boolean, JSON
)
from sqlalchemy.orm import relationship

from .db import Base


def now():
    return dt.datetime.utcnow()


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True)
    slug = Column(String(160), unique=True, index=True, nullable=False)
    name = Column(String(255), nullable=False)
    country = Column(String(100))
    ai_category = Column(String(255))
    segment_tags = Column(JSON, default=list)          # normalised list[str]
    germany_presence = Column(String(255))
    company_type = Column(String(100))
    use_cases = Column(JSON, default=list)              # normalised list[str]
    top_german_customers = Column(JSON, default=list)   # normalised list[str]
    funding = Column(String(255))
    estimated_revenue = Column(String(100))
    maturity = Column(Integer)                          # 1-5
    deployment_evidence = Column(Text)
    website = Column(String(255))

    source = Column(String(30), default="dataset")      # dataset | discovery | manual
    status = Column(String(30), default="approved")     # approved | pending | rejected
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)

    news_articles = relationship("NewsArticle", back_populates="company", cascade="all, delete-orphan")


class Problem(Base):
    __tablename__ = "problems"

    id = Column(Integer, primary_key=True)
    category = Column(String(255), nullable=False, index=True)
    severity = Column(Integer)  # 1-5
    ai_solution_use_case = Column(Text)
    affected_german_companies = Column(JSON, default=list)
    financial_impact = Column(String(255))
    regulatory_triggers = Column(String(255))
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)


class Sector(Base):
    __tablename__ = "sectors"

    id = Column(Integer, primary_key=True)
    segment_name = Column(String(255), unique=True, nullable=False, index=True)
    definition = Column(Text)
    key_german_companies = Column(JSON, default=list)
    ai_adoption = Column(String(50))
    market_size = Column(String(100))
    regulatory_complexity = Column(String(50))
    primary_ai_entry_point = Column(Text)
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)


class ProblemCompanyMapping(Base):
    __tablename__ = "problem_company_mapping"

    id = Column(Integer, primary_key=True)
    problem_id = Column(Integer, ForeignKey("problems.id"), nullable=True)
    problem_category = Column(String(255))            # kept for unmatched rows / traceability
    segment = Column(String(255))
    ranked_vendor_names = Column(JSON, default=list)   # ordered list[str], best match first
    ranked_vendor_ids = Column(JSON, default=list)     # resolved company ids, same order (nullable entries)
    roi_benchmark = Column(String(255))
    payback_period = Column(String(100))
    created_at = Column(DateTime, default=now)


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    headline = Column(String(500))
    source = Column(String(255))
    published_at = Column(DateTime)
    summary = Column(Text)
    url = Column(String(1000), unique=True)
    url_hash = Column(String(64), index=True)          # for fast dedup lookups
    title_norm = Column(String(500), index=True)        # normalised title, for near-dup detection
    relevance_score = Column(Float, default=0.0)
    fetched_at = Column(DateTime, default=now)

    company = relationship("Company", back_populates="news_articles")


class KBChunk(Base):
    """The RAG store. One row = one embedded, retrievable text chunk."""
    __tablename__ = "kb_chunks"

    id = Column(Integer, primary_key=True)
    source_type = Column(String(30), index=True)   # company | problem | sector | news
    source_id = Column(Integer, index=True)
    content = Column(Text, nullable=False)
    embedding = Column(LargeBinary, nullable=False)  # packed float32 numpy array
    chunk_metadata = Column(JSON, default=dict)      # title, url/slug, date, etc. for citation rendering
    updated_at = Column(DateTime, default=now, onupdate=now)


class DiscoveryCandidate(Base):
    """Staging area for admin review (Section 3.5 A)."""
    __tablename__ = "discovery_candidates"

    id = Column(Integer, primary_key=True)
    sector = Column(String(255))
    country = Column(String(100))
    name = Column(String(255))
    proposed_fields = Column(JSON, default=dict)   # candidate record matching the Company schema
    evidence = Column(JSON, default=list)          # [{title, url, snippet}]
    confidence = Column(Float, default=0.0)
    confidence_breakdown = Column(JSON, default=dict)
    status = Column(String(30), default="pending")  # pending | approved | rejected
    reviewer_notes = Column(Text, default="")
    created_at = Column(DateTime, default=now)
    reviewed_at = Column(DateTime, nullable=True)
