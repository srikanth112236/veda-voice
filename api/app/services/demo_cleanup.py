"""Expiry and retention tasks for public demo sessions."""

from __future__ import annotations

import asyncio
import logging

from api.app.core.config import settings
from api.app.db.session import SessionLocal
from api.app.services.demo_sessions import expire_stale_demo_sessions, purge_demo_sessions

logger = logging.getLogger("vedavoice.demo_cleanup")


def run_demo_cleanup_once() -> dict[str, int]:
    """End expired demos and delete sessions past the retention window."""
    with SessionLocal() as db:
        expired = expire_stale_demo_sessions(db)
        purged = purge_demo_sessions(db, retention_days=settings.PUBLIC_DEMO_RETENTION_DAYS)
    return {"expired": expired, "purged": purged}


async def demo_cleanup_loop(stop_event: asyncio.Event, interval_seconds: float = 3600.0) -> None:
    """Hourly expiry/retention loop started from the FastAPI lifespan."""
    while not stop_event.is_set():
        try:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                break
            except TimeoutError:
                pass
            result = run_demo_cleanup_once()
            if result["expired"] or result["purged"]:
                logger.info(
                    "Demo cleanup: %s expired, %s purged.", result["expired"], result["purged"]
                )
        except asyncio.CancelledError:
            break
        except Exception as exc:  # never let a cleanup error kill the API
            logger.warning("Demo cleanup cycle error: %s", exc)
