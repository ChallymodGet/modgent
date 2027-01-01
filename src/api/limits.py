"""
Per-user rate limits for actions that cost the site something: each scan and
each new watched company calls outside job boards, each CV upload writes to
storage. Kept in the database, because serverless instances don't share
memory. Local mode has one user on their own machine, so nothing is limited.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete
from sqlmodel import Session, select

from src.api.config import settings
from src.api.models import RateEvent


@dataclass(frozen=True)
class Limit:
    action: str
    times: int
    per_seconds: int
    what: str  # "scans", for "Too many scans."


SCAN = Limit("scan", 6, 3600, "scans")
ADD_COMPANY = Limit("add_company", 30, 3600, "companies added")
CV_UPLOAD = Limit("cv_upload", 20, 3600, "CV uploads")
EXTENSION_TOKEN = Limit("extension_token", 20, 3600, "extension connections")
EXPORT = Limit("export", 10, 3600, "exports")
EXTENSION_FILL = Limit("extension_fill", 300, 3600, "fills")

_KEEP = timedelta(days=1)


def _wait_text(seconds: float) -> str:
    minutes = max(1, int(seconds // 60) + (1 if seconds % 60 else 0))
    return "a minute" if minutes == 1 else f"{minutes} minutes"


def check(session: Session, user_id: str, limit: Limit) -> None:
    """Records one use of `limit.action`, or raises 429 if the user is over it."""
    if settings.app_mode == "local":
        return
    now = datetime.now(timezone.utc)
    since = now - timedelta(seconds=limit.per_seconds)
    mine = (RateEvent.user_id == user_id) & (RateEvent.action == limit.action)
    session.exec(delete(RateEvent).where(mine, RateEvent.created_at < now - _KEEP))
    recent = session.exec(select(RateEvent.created_at).where(mine, RateEvent.created_at >= since).order_by(RateEvent.created_at)).all()
    if len(recent) >= limit.times:
        oldest = recent[0] if recent[0].tzinfo else recent[0].replace(tzinfo=timezone.utc)
        wait = (oldest + timedelta(seconds=limit.per_seconds) - now).total_seconds()
        session.commit()
        raise HTTPException(
            status_code=429,
            detail=f"Too many {limit.what} for now. Try again in {_wait_text(wait)}.",
            headers={"Retry-After": str(max(1, int(wait)))},
        )
    session.add(RateEvent(user_id=user_id, action=limit.action, created_at=now))
    session.commit()

