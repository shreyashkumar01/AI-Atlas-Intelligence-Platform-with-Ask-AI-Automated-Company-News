"""
Phase 2: build/refresh the kb_chunks index from already-ingested rows.

Run this AFTER scripts/ingest_dataset.py. Safe to re-run any time (each call
to kb.upsert_chunk re-embeds only the one row it's given, keyed on
(source_type, source_id) -- so this is also how you'd "rebuild" after a bulk
edit, without needing any special-cased rebuild logic).

Usage:
    python -m scripts.build_index
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal
from app.models import Company, Problem, Sector
from app.services import kb


def main():
    db = SessionLocal()
    try:
        n_companies = 0
        for c in db.query(Company).all():
            kb.upsert_chunk(
                db, source_type="company", source_id=c.id,
                content=kb.render_company_document(c),
                metadata={"slug": c.slug, "name": c.name},
            )
            n_companies += 1

        n_problems = 0
        for p in db.query(Problem).all():
            kb.upsert_chunk(
                db, source_type="problem", source_id=p.id,
                content=kb.render_problem_document(p),
                metadata={"category": p.category},
            )
            n_problems += 1

        n_sectors = 0
        for s in db.query(Sector).all():
            kb.upsert_chunk(
                db, source_type="sector", source_id=s.id,
                content=kb.render_sector_document(s),
                metadata={"segment_name": s.segment_name},
            )
            n_sectors += 1

        print(f"Indexed {n_companies} companies, {n_problems} problems, {n_sectors} sectors.")
        print("(News articles are indexed incrementally as they're fetched -- see services/news.py)")
    finally:
        db.close()


if __name__ == "__main__":
    main()
