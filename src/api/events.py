"""
Usage and health counters for the admin panel (src/api/admin.py).

Each call adds one Event row. Rows say that something happened, when and to
whose account, never what a user typed: an extension fill records the site's
host name and how many fields were filled, not the values.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy import delete
from sqlmodel import Session, select

from src.api.models import Event

VISIT = "visit"
EXTENSION_CONNECT = "extension_connect"
EXTENSION_FILL = "extension_fill"
EXTENSION_HARVEST = "extension_harvest"
SOURCE = "source"
DIGEST = "digest"
DAILY_RUN = "daily_run"

# Long enough for a year-on-quarter view; the daily run prunes anything older.
KEEP = timedelta(days=180)
_NOTE_MAX = 300
_HOST = re.compile(r"^[a-z0-9.-]{1,253}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def record(session: Session, user_id: str, kind: str, detail: str = "", ok: bool = True, count: int = 0, note: str = "") -> None:
    """Adds one event. The caller commits."""
    session.add(Event(user_id=user_id, kind=kind, detail=detail[:100], ok=ok, count=max(0, count), note=note[:_NOTE_MAX]))


def record_visit(session: Session, user_id: str) -> None:
    """Notes that the user opened the app today, once per day."""
    today = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    seen = session.exec(
        select(Event.id).where(Event.user_id == user_id, Event.kind == VISIT, Event.created_at >= today).limit(1)
    ).first()
    if seen is None:
        record(session, user_id, VISIT)
        session.commit()


def site_host(value: str) -> Optional[str]:
    """A bare host name ("jobs.lever.co"), or None if `value` isn't one."""
    host = (value or "").strip().lower().removeprefix("www.")
    return host if _HOST.match(host) and "." in host else None


def record_sources(session: Session, user_id: str, status: Dict[str, str]) -> None:
    """One event per job source a scan read: "12 jobs" is a success, anything else is why it failed."""
    for name, state in status.items():
        ok = state.endswith(" jobs")
        count = int(state.split()[0]) if ok and state.split()[0].isdigit() else 0
        record(session, user_id, SOURCE, detail=name, ok=ok, count=count, note="" if ok else state.rstrip("."))


def prune(session: Session) -> int:
    """Deletes events older than KEEP. Returns how many went."""
    result = session.exec(delete(Event).where(Event.created_at < _now() - KEEP))
    session.commit()
    return result.rowcount or 0
