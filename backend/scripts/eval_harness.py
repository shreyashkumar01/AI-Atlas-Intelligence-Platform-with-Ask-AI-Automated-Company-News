"""
Round-trip fidelity eval harness (mentioned in Section 6 "Innovation" and the
Common Pitfalls list). Run after ingest + build_index + starting the backend
(or call ask_service directly, as done here, to avoid needing the server up).

Usage:
    python -m scripts.eval_harness

Edit QUESTIONS below to match the REAL dataset's values once you've ingested
it -- these are written against the sample dataset shipped in this repo.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal
from app.services.ask_service import ask

# (question, a substring/value expected to appear in the answer, or None to
#  just check that it refuses)
QUESTIONS = [
    ("What is Krones AG's maturity score?", "5"),
    ("What is GEA Group's AI category?", "Predictive Maintenance"),
    ("Who are Syntegon Technology's top German customers?", "Ritter Sport"),
    ("What is Bizerba's company type?", "Vendor"),
    ("What is Krones AG's website?", "krones.com"),
    ("Which vendors solve packaging seal-integrity problems?", "Syntegon"),
    ("What is the severity of the Contaminant / Foreign Object Detection problem?", "5"),
    ("What is Insights Dairy Analytics' funding stage?", "Series A"),
    ("What is Krones AG's estimated revenue?", "4.2B"),
    # Out-of-dataset -- must refuse, not guess.
    ("What is Krones AG's CEO's personal phone number?", None),
    ("What did Bizerba's founder eat for breakfast yesterday?", None),
]


def run():
    db = SessionLocal()
    passed, failed = 0, 0
    try:
        for question, expected in QUESTIONS:
            result = ask(db, question)
            answer = result["answer"]

            if expected is None:
                ok = "don't have that information" in answer.lower()
            else:
                ok = expected.lower() in answer.lower()

            status = "PASS" if ok else "FAIL"
            passed += ok
            failed += not ok
            print(f"[{status}] Q: {question}")
            print(f"        A: {answer}")
            print(f"        sources: {[s['marker'] for s in result['sources']]}")
            print()
    finally:
        db.close()

    total = passed + failed
    print(f"Result: {passed}/{total} passed")
    return passed, failed


if __name__ == "__main__":
    run()
