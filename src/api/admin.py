"""
The admin panel's API: how many people use ModGent, what they use, and
whether every part of the site is working.

Only the ids in ADMIN_USER_IDS may call it (local mode's single user always
can). Everyone else gets a 404, so the routes don't advertise themselves.
The panel counts and lists accounts; it never returns anyone's CV, answers,
or anything the extension typed.

Accounts and sign-up dates come from Clerk when CLERK_SECRET_KEY is set,
because someone can sign up and leave before ModGent stores a row for them.
Without the key, the panel counts profiles instead.
"""
import os
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Set, Tuple

import requests
import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session, func, select

from src.Agent import job_sources
from src.api import digest, events
from src.api.auth import current_user
from src.api.config import settings
from src.api.drafts import spent_this_month
from src.api.models import (
    AiUsage,
    Event,
    ExtensionToken,
    Job,
    LearnedAnswer,
    Profile,
    Task,
    WatchedCompany,
    get_session,
)

router = APIRouter(prefix="/admin")

# Rows that belong to the site, not to a person.
_NOT_PEOPLE = {"system", "deleted"}
_ACTIVITY = (events.VISIT, events.EXTENSION_CONNECT, events.EXTENSION_FILL, events.EXTENSION_HARVEST)
_CLERK_TIMEOUT = 8
_CLERK_CACHE_SECONDS = 60


def is_admin(user: str) -> bool:
    return settings.app_mode == "local" or user in settings.admins


def admin_user(user: str = Depends(current_user)) -> str:
    if not is_admin(user):
        raise HTTPException(status_code=404, detail="Not Found")
    return user


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite hands back naive datetimes; every stored time is UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _from_ms(value) -> Optional[datetime]:
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc) if value else None


# --- Clerk: the accounts themselves ---


class ClerkUser(BaseModel):
    id: str
    email: str = ""
    name: str = ""
    created_at: Optional[datetime] = None
    last_active_at: Optional[datetime] = None


_clerk_cache: Dict[str, Tuple[float, object]] = {}


def clerk_users() -> Tuple[Optional[List[ClerkUser]], str]:
    """Up to 500 accounts, newest first, and a problem ("" when fine). None when Clerk can't be read."""
    if not settings.clerk_secret_key:
        return None, "CLERK_SECRET_KEY is not set, so accounts are counted from profiles."
    cached = _clerk_cache.get("users")
    if cached and time.monotonic() - cached[0] < _CLERK_CACHE_SECONDS:
        return cached[1], ""  # type: ignore[return-value]
    try:
        response = requests.get(
            f"{settings.clerk_api_url}/users",
            params={"limit": 500, "order_by": "-created_at"},
            headers={"Authorization": f"Bearer {settings.clerk_secret_key}"},
            timeout=_CLERK_TIMEOUT,
        )
    except requests.RequestException:
        return None, "Could not reach Clerk."
    if response.status_code in (401, 403):
        return None, "Clerk refused CLERK_SECRET_KEY."
    if response.status_code >= 400:
        return None, f"Clerk answered {response.status_code}."
    users = []
    for row in response.json():
        primary = row.get("primary_email_address_id")
        emails = row.get("email_addresses") or []
        email = next((e.get("email_address", "") for e in emails if e.get("id") == primary), "")
        name = " ".join(part for part in (row.get("first_name"), row.get("last_name")) if part)
        users.append(ClerkUser(
            id=row["id"],
            email=email or (emails[0].get("email_address", "") if emails else ""),
            name=name,
            created_at=_from_ms(row.get("created_at")),
            last_active_at=_from_ms(row.get("last_active_at") or row.get("last_sign_in_at")),
        ))
    _clerk_cache["users"] = (time.monotonic(), users)
    return users, ""


# --- Routes ---


class AdminMe(BaseModel):
    admin: bool


@router.get("/me", response_model=AdminMe)
def me(user: str = Depends(current_user)):
    """Whether to show the Admin tab. Answers everyone, so the app can ask."""
    return AdminMe(admin=is_admin(user))


class Totals(BaseModel):
    accounts: int
    accounts_source: str  # "clerk" or "profiles"
    new_accounts: int
    profiles: int
    ready: int  # a CV and target roles: the daily scan runs for them
    active_7d: int
    active_30d: int
    extension_connected: int
    extension_active_7d: int
    fills: int
    scans: int
    scans_failed: int
    jobs_found: int
    jobs_applied: int
    digest_optins: int
    emails_sent: int
    emails_failed: int
    learned_answers: int
    watched_companies: int
    ai_drafts: int
    ai_spend_month_usd: float
    ai_budget_usd: float


class Day(BaseModel):
    date: date
    signups: int = 0
    active: int = 0
    scans: int = 0
    scans_failed: int = 0
    fills: int = 0
    jobs: int = 0


class Count(BaseModel):
    label: str
    count: int


class SiteUse(BaseModel):
    site: str
    fills: int
    users: int
    complete_pct: int  # fills that left nothing for the user


class SourceHealth(BaseModel):
    name: str
    runs: int
    ok: int
    jobs: int
    success_pct: int
    last_ok: Optional[datetime]
    last_error: str
    last_error_at: Optional[datetime]


class Stats(BaseModel):
    days: int
    generated_at: datetime
    problem: str  # why accounts fell back to profiles, if they did
    totals: Totals
    daily: List[Day]
    funnel: List[Count]
    job_statuses: List[Count]
    sites: List[SiteUse]
    sources: List[SourceHealth]


def _people(ids) -> Set[str]:
    return {user for user in ids if user not in _NOT_PEOPLE}


@router.get("/stats", response_model=Stats)
def stats(days: int = Query(30, ge=7, le=180), session: Session = Depends(get_session), _admin: str = Depends(admin_user)):
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    daily = {since.date() + timedelta(days=offset): Day(date=since.date() + timedelta(days=offset)) for offset in range(days)}

    def bucket(when: Optional[datetime]) -> Optional[Day]:
        when = _aware(when)
        return daily.get(when.date()) if when else None

    profiles = session.exec(select(Profile)).all()
    profiles = [p for p in profiles if p.user_id not in _NOT_PEOPLE]
    accounts, problem = clerk_users()
    if accounts is not None:
        signup_times = [a.created_at for a in accounts]
        account_count, source = len(accounts), "clerk"
    else:
        signup_times = [p.created_at for p in profiles]
        account_count, source = len(profiles), "profiles"
    for when in signup_times:
        if day := bucket(when):
            day.signups += 1

    # Activity: app visits and extension use, one person counted once per day.
    activity = session.exec(
        select(Event.user_id, Event.kind, Event.detail, Event.ok, Event.count, Event.created_at)
        .where(Event.kind.in_(_ACTIVITY), Event.created_at >= now - timedelta(days=max(days, 30)))
    ).all()
    active_by_day: Dict[date, Set[str]] = defaultdict(set)
    fills = 0
    sites: Dict[str, List] = defaultdict(lambda: [0, set(), 0])
    extension_recent: Set[str] = set()
    for user_id, kind, detail, ok, _count, created in activity:
        created = _aware(created)
        if user_id in _NOT_PEOPLE:
            continue
        active_by_day[created.date()].add(user_id)
        if kind != events.VISIT and created >= now - timedelta(days=7):
            extension_recent.add(user_id)
        if kind == events.EXTENSION_FILL and created >= since:
            fills += 1
            daily[created.date()].fills += 1
            site = sites[detail]
            site[0] += 1
            site[1].add(user_id)
            site[2] += 1 if ok else 0
    for day in daily.values():
        day.active = len(active_by_day.get(day.date, ()))

    def active_within(n: int) -> int:
        start = (now - timedelta(days=n - 1)).date()
        return len(set().union(*[users for d, users in active_by_day.items() if d >= start]))

    scans = session.exec(select(Task.status, Task.created_at).where(Task.task_type == "discovery", Task.created_at >= since)).all()
    for status, created in scans:
        if day := bucket(created):
            day.scans += 1
            day.scans_failed += status == "failed"

    for created in session.exec(select(Job.date_added).where(Job.date_added >= since)).all():
        if day := bucket(created):
            day.jobs += 1

    status_counts = dict(session.exec(select(Job.status, func.count()).group_by(Job.status)).all())
    job_statuses = [Count(label=status, count=status_counts.get(status, 0)) for status in _STATUS_ORDER]
    applied_statuses = ("Applied", "Interviewing", "Offer", "Ghosted")

    tokens = session.exec(select(ExtensionToken.user_id)).all()
    scanned_users = _people(session.exec(select(Task.user_id).where(Task.task_type == "discovery").distinct()).all())
    applied_users = _people(session.exec(select(Job.user_id).where(Job.status.in_(applied_statuses)).distinct()).all())
    ready = [p for p in profiles if p.cv_path and p.target_roles.strip()]
    emails = session.exec(select(Event.ok).where(Event.kind == events.DIGEST, Event.created_at >= since)).all()

    def count_of(model, *where) -> int:
        return int(session.exec(select(func.count()).select_from(model).where(*where)).one())

    totals = Totals(
        accounts=account_count,
        accounts_source=source,
        new_accounts=sum(day.signups for day in daily.values()),
        profiles=len(profiles),
        ready=len(ready),
        active_7d=active_within(7),
        active_30d=active_within(30),
        extension_connected=len(_people(tokens)),
        extension_active_7d=len(extension_recent),
        fills=fills,
        scans=len(scans),
        scans_failed=sum(1 for status, _ in scans if status == "failed"),
        jobs_found=sum(status_counts.values()),
        jobs_applied=sum(status_counts.get(status, 0) for status in applied_statuses),
        digest_optins=sum(1 for p in profiles if p.email_digest),
        emails_sent=sum(1 for ok in emails if ok),
        emails_failed=sum(1 for ok in emails if not ok),
        learned_answers=count_of(LearnedAnswer),
        watched_companies=count_of(WatchedCompany),
        ai_drafts=count_of(AiUsage, AiUsage.created_at >= since),
        ai_spend_month_usd=round(spent_this_month(session, now), 4),
        ai_budget_usd=settings.ai_monthly_budget_usd,
    )

    funnel = [
        Count(label="Signed up", count=account_count),
        Count(label="Opened the app", count=len(profiles)),
        Count(label="Added a CV and roles", count=len(ready)),
        Count(label="Ran a scan", count=len(scanned_users)),
        Count(label="Connected the extension", count=len(_people(tokens))),
        Count(label="Marked a job applied", count=len(applied_users)),
    ]

    site_rows = sorted(
        (SiteUse(site=site, fills=n, users=len(users), complete_pct=round(100 * complete / n)) for site, (n, users, complete) in sites.items()),
        key=lambda row: -row.fills,
    )[:10]

    return Stats(
        days=days,
        generated_at=now,
        problem=problem,
        totals=totals,
        daily=list(daily.values()),
        funnel=funnel,
        job_statuses=job_statuses,
        sites=site_rows,
        sources=source_health(session, since),
    )


_STATUS_ORDER = ("Not Reviewed", "Needs you", "Pending Review", "Ready to Submit", "Applied", "Interviewing", "Offer", "Ghosted")


def source_health(session: Session, since: datetime) -> List[SourceHealth]:
    """Each job source's record in scans since `since`, worst first."""
    rows = session.exec(
        select(Event.detail, Event.ok, Event.count, Event.note, Event.created_at)
        .where(Event.kind == events.SOURCE, Event.created_at >= since)
        .order_by(Event.created_at)
    ).all()
    by_source: Dict[str, Dict] = {}
    for name, ok, count, note, created in rows:
        entry = by_source.setdefault(name, {"runs": 0, "ok": 0, "jobs": 0, "last_ok": None, "last_error": "", "last_error_at": None})
        entry["runs"] += 1
        if ok:
            entry["ok"] += 1
            entry["jobs"] += count
            entry["last_ok"] = _aware(created)
        else:
            entry["last_error"], entry["last_error_at"] = note, _aware(created)
    health = [
        SourceHealth(name=name, success_pct=round(100 * e["ok"] / e["runs"]), **e)
        for name, e in by_source.items()
    ]
    return sorted(health, key=lambda row: (row.success_pct, row.name))


# --- People ---


class UserRow(BaseModel):
    user_id: str
    email: str
    name: str
    signed_up: Optional[datetime]
    last_active: Optional[datetime]
    has_profile: bool
    has_cv: bool
    has_roles: bool
    jobs: int
    applied: int
    scans: int
    last_scan: Optional[datetime]
    extension: bool
    extension_last_used: Optional[datetime]
    fills: int
    email_digest: bool


class UsersOut(BaseModel):
    users: List[UserRow]
    problem: str


@router.get("/users", response_model=UsersOut)
def users(session: Session = Depends(get_session), _admin: str = Depends(admin_user)):
    """Every account with what it has set up and used. Counts only, never content."""
    accounts, problem = clerk_users()
    profiles = {p.user_id: p for p in session.exec(select(Profile)).all()}
    job_counts = dict(session.exec(select(Job.user_id, func.count()).group_by(Job.user_id)).all())
    applied = dict(
        session.exec(
            select(Job.user_id, func.count()).where(Job.status.in_(("Applied", "Interviewing", "Offer", "Ghosted"))).group_by(Job.user_id)
        ).all()
    )
    scans = {
        user: (n, last)
        for user, n, last in session.exec(
            select(Task.user_id, func.count(), func.max(Task.created_at)).where(Task.task_type == "discovery").group_by(Task.user_id)
        ).all()
    }
    tokens = {row.user_id: row for row in session.exec(select(ExtensionToken)).all()}
    fills = dict(session.exec(select(Event.user_id, func.count()).where(Event.kind == events.EXTENSION_FILL).group_by(Event.user_id)).all())
    last_seen = dict(session.exec(select(Event.user_id, func.max(Event.created_at)).where(Event.kind.in_(_ACTIVITY)).group_by(Event.user_id)).all())

    known = {a.id: a for a in accounts or []}
    ids = list(known) + [user for user in profiles if user not in known and user not in _NOT_PEOPLE]
    rows = []
    for user_id in ids:
        account, profile, token = known.get(user_id), profiles.get(user_id), tokens.get(user_id)
        seen = [t for t in (_aware(last_seen.get(user_id)), account.last_active_at if account else None) if t]
        scan_count, last_scan = scans.get(user_id, (0, None))
        rows.append(UserRow(
            user_id=user_id,
            email=account.email if account else "",
            name=account.name if account else "",
            signed_up=account.created_at if account and account.created_at else _aware(profile.created_at) if profile else None,
            last_active=max(seen) if seen else None,
            has_profile=profile is not None,
            has_cv=bool(profile and profile.cv_path),
            has_roles=bool(profile and profile.target_roles.strip()),
            jobs=job_counts.get(user_id, 0),
            applied=applied.get(user_id, 0),
            scans=scan_count,
            last_scan=_aware(last_scan),
            extension=token is not None,
            extension_last_used=_aware(token.last_used_at) if token else None,
            fills=fills.get(user_id, 0),
            email_digest=bool(profile and profile.email_digest),
        ))
    rows.sort(key=lambda row: row.signed_up or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return UsersOut(users=rows, problem=problem)


# --- System health ---


class Check(BaseModel):
    name: str
    state: str  # "ok", "warn", "fail" or "off"
    detail: str


class HealthOut(BaseModel):
    checked_at: datetime
    mode: str
    version: str
    region: str
    checks: List[Check]


def _database_check(session: Session) -> Check:
    started = time.perf_counter()
    try:
        session.exec(sa.text("SELECT 1"))
    except Exception as exc:  # The panel should still load and say so.
        return Check(name="Database", state="fail", detail=f"Query failed: {type(exc).__name__}")
    ms = round((time.perf_counter() - started) * 1000)
    kind = "Postgres" if session.get_bind().dialect.name == "postgresql" else "SQLite"
    return Check(name="Database", state="ok" if ms < 500 else "warn", detail=f"{kind}, answered in {ms} ms")


def _daily_run_check(session: Session, now: datetime) -> Check:
    if settings.app_mode == "local":
        return Check(name="Daily scan", state="off", detail="Runs only on the hosted site.")
    last = session.exec(select(Event).where(Event.kind == events.DAILY_RUN).order_by(Event.created_at.desc()).limit(1)).first()
    if last is None:
        return Check(name="Daily scan", state="warn", detail="No run recorded yet. It runs at 06:00 UTC.")
    when = _aware(last.created_at)
    hours = (now - when).total_seconds() / 3600
    state = "fail" if hours > 50 else "warn" if hours > 26 or not last.ok else "ok"
    return Check(name="Daily scan", state=state, detail=f"Last ran {when:%d %b %H:%M} UTC: {last.note}")


@router.get("/health", response_model=HealthOut)
def health(session: Session = Depends(get_session), _admin: str = Depends(admin_user)):
    now = datetime.now(timezone.utc)
    hosted = settings.app_mode == "hosted"
    checks = [_database_check(session)]

    if settings.cv_storage == "blob":
        linked = any(os.environ.get(name) for name in ("BLOB_READ_WRITE_TOKEN", "BLOB_STORE_ID"))
        checks.append(Check(name="CV storage", state="ok" if linked else "fail",
                            detail="Private Vercel Blob" if linked else "CV_STORAGE is blob but no Blob store is connected."))
    else:
        checks.append(Check(name="CV storage", state="ok", detail="Local folder"))

    if hosted:
        checks.append(Check(name="Sign-in", state="ok" if settings.auth_jwks_url and settings.auth_issuer else "fail",
                            detail=settings.auth_issuer or "AUTH_ISSUER is not set."))
        accounts, problem = clerk_users()
        checks.append(Check(name="Clerk API", state="ok" if accounts is not None else "warn",
                            detail=f"{len(accounts)} account(s) read" if accounts is not None else problem))
        admins = len(settings.admins)
        checks.append(Check(name="Admins", state="ok", detail=f"{admins} admin id(s) in ADMIN_USER_IDS"))

    if digest.available():
        test_sender = "resend.dev" in settings.digest_from
        last = session.exec(select(Event).where(Event.kind == events.DIGEST).order_by(Event.created_at.desc()).limit(1)).first()
        detail = "Resend is set up."
        if test_sender:
            detail += " Sending from Resend's test address, which only reaches your own inbox."
        if last is not None and not last.ok:
            detail += f" Last email failed: {last.note}."
        checks.append(Check(name="Daily email", state="warn" if test_sender or (last and not last.ok) else "ok", detail=detail))
    else:
        checks.append(Check(name="Daily email", state="off", detail="RESEND_API_KEY is not set."))

    if hosted:
        budget = settings.ai_monthly_budget_usd
        if budget <= 0:
            checks.append(Check(name="AI drafts", state="off", detail="AI_MONTHLY_BUDGET_USD is 0, so drafts are off."))
        else:
            spent = spent_this_month(session, now)
            checks.append(Check(name="AI drafts", state="warn" if spent >= 0.8 * budget else "ok",
                                detail=f"${spent:.2f} of ${budget:.2f} spent this month"))
    else:
        checks.append(Check(name="AI drafts", state="ok", detail="Ollama on this computer"))

    for feed in job_sources.FEEDS.values():
        if feed.keys:
            ready = feed.ready(settings.feed_keys)
            checks.append(Check(name=f"{feed.label} key", state="ok" if ready else "off",
                                detail="Set" if ready else f"Set {', '.join(k.upper() for k in feed.keys)} to turn it on."))

    checks.append(_daily_run_check(session, now))

    failing = [row.name for row in source_health(session, now - timedelta(days=1)) if row.ok == 0]
    checks.append(Check(name="Job sources (24 h)", state="warn" if failing else "ok",
                        detail=f"Failing: {', '.join(failing)}" if failing else "Every source read at least once."))

    return HealthOut(
        checked_at=now,
        mode=settings.app_mode,
        version=(os.environ.get("VERCEL_GIT_COMMIT_SHA") or "dev")[:7],
        region=os.environ.get("VERCEL_REGION", "local"),
        checks=checks,
    )
