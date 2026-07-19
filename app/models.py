from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False, unique=True)
    slug = Column(String(255), nullable=False, unique=True)
    country = Column(String(100))
    ai_category = Column(String(255))
    segment_tags = Column(JSON, default=list)
    germany_presence = Column(String(255))
    company_type = Column(String(100))
    use_cases = Column(JSON, default=list)
    customers = Column(JSON, default=list)
    funding = Column(String(255))
    est_revenue = Column(String(100))
    maturity = Column(String(100))
    deployment_evidence = Column(Text)
    website = Column(String(500))
    source = Column(String(50), default="dataset")
    status = Column(String(50), default="active")
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    news_articles = relationship("NewsArticle", back_populates="company", cascade="all, delete-orphan")
    problem_mappings = relationship("ProblemCompanyMapping", back_populates="company", cascade="all, delete-orphan")


class Problem(Base):
    __tablename__ = "problems"

    id = Column(Integer, primary_key=True)
    category = Column(String(255), nullable=False)
    problem_statement = Column(Text, nullable=False)
    seg_tags = Column(JSON, default=list)
    vc_stage = Column(String(50))
    severity = Column(String(50))
    ai_use_case_solution = Column(Text)
    affected_germany_companies = Column(Text)
    financial_impact = Column(String(255))
    regulatory_trigger = Column(Text)
    problem_type = Column(String(100))
    natural_key = Column(String(500), nullable=False, unique=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    mappings = relationship("ProblemCompanyMapping", back_populates="problem", cascade="all, delete-orphan")


class Sector(Base):
    __tablename__ = "sectors"

    id = Column(Integer, primary_key=True)
    segment_name = Column(String(255), nullable=False, unique=True)
    slug = Column(String(255), nullable=False, unique=True)
    definition = Column(Text)
    key_germany_companies = Column(JSON, default=list)
    ai_adoption = Column(Text)
    de_market_size = Column(String(100))
    regulatory_complexity = Column(Text)
    platform_priority = Column(String(100))
    primary_ai_entry_point = Column(Text)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)


class ProblemCompanyMapping(Base):
    __tablename__ = "problem_company_mapping"
    __table_args__ = (UniqueConstraint("source_key", name="uq_problem_company_mapping_source_key"),)

    id = Column(Integer, primary_key=True)
    problem_id = Column(Integer, ForeignKey("problems.id"), nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    source_key = Column(String(500), nullable=False, unique=True)
    source_name = Column(String(100), default="dataset")
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    problem = relationship("Problem", back_populates="mappings")
    company = relationship("Company", back_populates="problem_mappings")


class NewsArticle(Base):
    __tablename__ = "news_articles"
    __table_args__ = (UniqueConstraint("company_id", "url", name="uq_company_news_url"),)

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    title = Column(String(500), nullable=False)
    url = Column(String(1000), nullable=False)
    published_at = Column(DateTime)
    source = Column(String(255))
    summary = Column(Text)
    content = Column(Text)
    relevance_score = Column(Float)
    is_relevant = Column(Integer, default=1)
    fetched_at = Column(DateTime, default=func.now())
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    company = relationship("Company", back_populates="news_articles")


class KBChunk(Base):
    __tablename__ = "kb_chunks"
    __table_args__ = (UniqueConstraint("source_type", "source_id", name="uq_kb_source"),)

    id = Column(Integer, primary_key=True)
    source_type = Column(String(100), nullable=False)
    source_id = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(JSON)
    chunk_metadata = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)


class DiscoveryCandidate(Base):
    __tablename__ = "discovery_candidates"

    id = Column(Integer, primary_key=True)
    company_name = Column(String(255), nullable=False)
    proposed_fields = Column(JSON, default=dict)
    evidence = Column(JSON, default=list)
    confidence = Column(Float, default=0.0)
    status = Column(String(50), default="pending")
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)
