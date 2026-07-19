"""
Scheduling for the Newsletter pipeline (Phase 5). One daily background job
plus a manual trigger function the on-demand API endpoint calls.
"""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from ..config import get_settings
from ..db import SessionLocal
from ..services.news import refresh_all_companies

logger = logging.getLogger("ai_atlas.scheduler")
settings = get_settings()

_scheduler: BackgroundScheduler | None = None


def _run_news_refresh_job():
    db = SessionLocal()
    try:
        reports = refresh_all_companies(db)
        ok = sum(1 for r in reports if r["status"] == "ok")
        no_news = sum(1 for r in reports if r["status"] == "no_news_found")
        failed = sum(1 for r in reports if r["status"] in ("rate_limited", "provider_error"))
        logger.info(
            "News refresh complete: %s companies, %s with new articles, "
            "%s with no news found, %s failed", len(reports), ok, no_news, failed
        )
        for r in reports:
            if r["status"] in ("rate_limited", "provider_error"):
                logger.warning("News refresh issue for %s: %s", r["company"], r.get("detail"))
    finally:
        db.close()


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_news_refresh_job,
        trigger="interval",
        hours=settings.news_refresh_hours,
        id="daily_news_refresh",
        replace_existing=True,
        next_run_time=None,  # first run scheduled `news_refresh_hours` from now;
                              # use trigger_news_refresh_now() for an immediate run
    )
    _scheduler.start()
    logger.info("Scheduler started: news refresh every %s hours", settings.news_refresh_hours)
    return _scheduler


def stop_scheduler():
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def trigger_news_refresh_now() -> list[dict]:
    """Used by POST /companies/{slug}/news/refresh (single company) and by an
    admin "refresh all now" action. Runs synchronously in the request -- fine
    for a dataset this size; move to a task queue (Celery) if it grows."""
    db = SessionLocal()
    try:
        return refresh_all_companies(db)
    finally:
        db.close()
