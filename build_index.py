from __future__ import annotations

from app.database import SessionLocal, init_db
from app.models import Company, Problem, Sector
from services.kb import render_company_document, render_problem_document, render_sector_document, upsert_chunk


def build_index() -> None:
    init_db()
    session = SessionLocal()
    try:
        for company in session.query(Company).all():
            document = render_company_document(company)
            upsert_chunk(session, "company", f"company:{company.slug}", document, {"company_name": company.name, "company_slug": company.slug})
        for problem in session.query(Problem).all():
            document = render_problem_document(problem)
            upsert_chunk(session, "problem", f"problem:{problem.id}", document, {"problem_id": problem.id, "problem_statement": problem.problem_statement})
        for sector in session.query(Sector).all():
            document = render_sector_document(sector)
            upsert_chunk(session, "sector", f"sector:{sector.slug}", document, {"sector_name": sector.segment_name, "sector_slug": sector.slug})
        session.commit()
        print("index built")
    finally:
        session.close()


if __name__ == "__main__":
    build_index()
