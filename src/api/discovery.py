"""
Discovery through public job-board APIs, in both modes: the companies a user
watches (Greenhouse, Lever, Workday...) and the public search feeds
(Remotive, RemoteOK...). No browser is involved, so hosted users get this
too; local discovery adds these jobs to what it finds in Edge.

A scan reads every source, scores each job against the user's CV and target
roles with the same scorer the browser discovery uses, and saves the jobs at
or above their minimum match score.
"""
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlmodel import Session, select

from src.Agent import job_sources
from src.Agent.places import location_fits, split_places
from src.Agent.job_scorer import score_job
from src.Agent.parse_cv import build_skills_from_cv
from src.Agent.pipeline import filter_jobs_by_score
from src.api import digest, events, limits
from src.api.auth import current_user
from src.api.config import settings
from src.api.models import (
    Job,
    Profile,
    SourceCache,
    Task,
    WatchedCompany,
    engine,
    get_or_create_profile,
    get_session,
    save_job,
)
from src.api.storage import cv_store

router = APIRouter()

# A user can follow this many companies; each one is a call per scan.
MAX_COMPANIES = 50


class DbCache:
    """job_sources.Cache backed by the source_cache table."""

    def get(self, key: str, max_age_seconds: int) -> Optional[str]:
        with Session(engine) as session:
            row = session.get(SourceCache, key)
            if not row:
                return None
            fetched = row.fetched_at if row.fetched_at.tzinfo else row.fetched_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - fetched > timedelta(seconds=max_age_seconds):
                return None
            return row.body

    def put(self, key: str, value: str) -> None:
        with Session(engine) as session:
            row = session.get(SourceCache, key) or SourceCache(key=key, body=value)
            row.body = value
            row.fetched_at = datetime.now(timezone.utc)
            session.add(row)
            try:
                session.commit()
            except sa.exc.IntegrityError:  # Another scan stored it first; theirs is just as fresh.
                session.rollback()


# --- Scanning ---


def target_roles(profile: Profile) -> List[str]:
    return [role.strip() for role in profile.target_roles.split(",") if role.strip()]


def check_ready(profile: Profile) -> None:
    if not profile.has_cv():
        raise ValueError("No CV uploaded. Upload a CV in the Profile tab before running discovery.")
    if not target_roles(profile):
        raise ValueError("No target roles set. Add at least one target role in the Profile tab.")


def cv_skills(profile: Profile) -> List[str]:
    with cv_store().local_path(profile.cv_path) as path:
        return build_skills_from_cv(str(path))


def watched_boards(session: Session, user_id: str) -> List[Tuple[str, str]]:
    rows = session.exec(select(WatchedCompany).where(WatchedCompany.user_id == user_id)).all()
    return [(row.provider, row.slug) for row in rows]


def search_for(profile: Profile) -> job_sources.Search:
    return job_sources.Search(
        roles=target_roles(profile),
        places=split_places(profile.scan_locations),
        keys=settings.feed_keys,
        home=profile.country,
    )


def fetch_source_jobs(session: Session, profile: Profile) -> Tuple[List[dict], Dict[str, str], int]:
    """
    Jobs from the user's watched companies and the search feeds that can run,
    a status per source, and how many jobs were dropped for being outside the
    user's scan locations.
    """
    search = search_for(profile)
    jobs, status = job_sources.fetch_all(watched_boards(session, profile.user_id), search, cache=DbCache())
    kept = [job for job in jobs if location_fits(job["location"], search.places)]
    return kept, status, len(jobs) - len(kept)


def score_and_save(jobs: List[dict], roles: List[str], skills: List[str], minimum: int, user_id: str) -> Tuple[int, List[Job]]:
    """Scores jobs and saves those at or above `minimum`. Returns (how many qualified, the newly saved jobs)."""
    scored = [{**job, "score": score_job(job, roles, skills)} for job in jobs]
    qualifying = filter_jobs_by_score(scored, minimum)
    saved = [row for row in (save_job(job, job["score"], user_id) for job in qualifying) if row]
    return len(qualifying), saved


def scan_for_user(session: Session, user_id: str) -> Task:
    """Runs a full scan now and records it as a discovery task. Failures are recorded, not raised."""
    return run_scan(session, user_id)[0]


def run_scan(session: Session, user_id: str) -> Tuple[Task, List[Job]]:
    """scan_for_user, also returning the jobs the scan newly saved."""
    task = Task(task_id=str(uuid.uuid4()), user_id=user_id, task_type="discovery", status="running")
    session.add(task)
    session.commit()
    saved: List[Job] = []
    try:
        profile = get_or_create_profile(session, user_id)
        check_ready(profile)
        roles = target_roles(profile)
        skills = cv_skills(profile)
        jobs, status, elsewhere = fetch_source_jobs(session, profile)
        qualifying, saved = score_and_save(jobs, roles, skills, profile.min_match_score, user_id)
        events.record_sources(session, user_id, status)
        failed = [f"{name} ({state.rstrip('.')})" for name, state in status.items() if not state.endswith(" jobs")]
        task.status = "completed"
        task.result = (
            f"Read {len(status)} source(s) and found {len(jobs)} job(s)"
            + (f" in your locations ({elsewhere} elsewhere skipped)" if elsewhere else "")
            + f". {qualifying} met your "
            f"{profile.min_match_score}% match threshold; {len(saved)} are new."
            + (f" Could not read: {'; '.join(failed)}." if failed else "")
        )
        task.progress = json.dumps({"phase": "done", "found": len(jobs), "sources": status})
    except ValueError as exc:
        task.status, task.result = "failed", str(exc)
    except Exception as exc:  # Recorded on the task so the Ledger shows it.
        task.status, task.result = "failed", f"The scan stopped: {exc}"
    task.updated_at = datetime.now(timezone.utc)
    session.add(task)
    session.commit()
    session.refresh(task)
    return task, saved


# A function run may last 300 s. Stop starting scans well before that; a scan
# takes about 10-15 s, and whoever is left goes first tomorrow.
SCHEDULED_SCAN_SECONDS = 240


def scan_all_users(time_budget: float = SCHEDULED_SCAN_SECONDS, clock=time.monotonic) -> Dict[str, str]:
    """
    The scheduled scan: every user who has uploaded a CV and set target roles,
    longest-unscanned first, until the time budget runs out. Users who asked
    for it are emailed the jobs their scan newly saved.
    """
    started = clock()
    results = {}
    with Session(engine) as session:
        profiles = session.exec(select(Profile).where(Profile.cv_path != "", Profile.target_roles != "")).all()
        last_scan = dict(
            session.exec(
                select(Task.user_id, sa.func.max(Task.created_at)).where(Task.task_type == "discovery").group_by(Task.user_id)
            ).all()
        )
        never = datetime.min
        profiles.sort(key=lambda profile: (last_scan.get(profile.user_id) or never).replace(tzinfo=None))
        for index, profile in enumerate(profiles):
            if clock() - started > time_budget:
                for waiting in profiles[index:]:
                    results[waiting.user_id] = "skipped: out of time, first in line next run"
                break
            task, saved = run_scan(session, profile.user_id)
            if saved and digest.wants_digest(profile):
                # Told on the task too, so the Ledger says whether the email went.
                problem = digest.send(profile.email, saved)
                task.result += f" {digest.describe(saved, problem)}"
                events.record(session, profile.user_id, events.DIGEST, ok=problem is None, count=len(saved), note=problem or "")
                session.add(task)
                session.commit()
            results[profile.user_id] = f"{task.status}: {task.result}"
        skipped = sum(1 for outcome in results.values() if outcome.startswith("skipped"))
        failed = sum(1 for outcome in results.values() if outcome.startswith("failed"))
        events.record(
            session, "system", events.DAILY_RUN, ok=failed == 0, count=len(results) - skipped,
            note=f"{len(results) - skipped} scanned, {failed} failed, {skipped} left for tomorrow",
        )
        session.commit()
        events.prune(session)
    return results


# --- Routes ---


class SourceInfo(BaseModel):
    key: str
    label: str
    example: str = ""


class SourcesOut(BaseModel):
    boards: List[SourceInfo]
    feeds: List[SourceInfo]


class CompanyIn(BaseModel):
    url: str


class CompanyOut(BaseModel):
    id: int
    provider: str
    provider_label: str
    slug: str
    name: str
    added_at: datetime
    open_jobs: Optional[int] = None


def _company_out(row: WatchedCompany, open_jobs: Optional[int] = None) -> CompanyOut:
    board = job_sources.BOARDS.get(row.provider)
    return CompanyOut(
        **row.model_dump(include={"id", "provider", "slug", "name", "added_at"}),
        provider_label=board.label if board else row.provider,
        open_jobs=open_jobs,
    )


@router.get("/discovery/sources", response_model=SourcesOut)
def list_sources():
    """The careers-page systems a company can be added from, and the search feeds scans read (keyed ones once their key is set)."""
    return SourcesOut(
        boards=[SourceInfo(key=b.key, label=b.label, example=b.example) for b in job_sources.BOARDS.values()],
        feeds=[SourceInfo(key=f.key, label=f.label) for f in job_sources.ready_feeds(settings.feed_keys)],
    )


@router.get("/companies", response_model=List[CompanyOut])
def list_companies(session: Session = Depends(get_session), user: str = Depends(current_user)):
    rows = session.exec(
        select(WatchedCompany).where(WatchedCompany.user_id == user).order_by(WatchedCompany.name)
    ).all()
    return [_company_out(row) for row in rows]


@router.post("/companies", response_model=CompanyOut, status_code=201)
def add_company(body: CompanyIn, session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Follows a company from its careers-page link. The board is read once first, so a bad link is refused."""
    parsed = job_sources.parse_board_url(body.url)
    if not parsed:
        labels = ", ".join(b.label for b in job_sources.BOARDS.values())
        raise HTTPException(
            status_code=422,
            detail=f"That link isn't a careers page this app can read. Paste a link to a board on {labels}.",
        )
    provider, slug = parsed
    owned = select(WatchedCompany).where(WatchedCompany.user_id == user)
    if session.exec(owned.where(WatchedCompany.provider == provider, WatchedCompany.slug == slug)).first():
        raise HTTPException(status_code=409, detail="You already follow this company.")
    if len(session.exec(owned).all()) >= MAX_COMPANIES:
        raise HTTPException(status_code=422, detail=f"You can follow up to {MAX_COMPANIES} companies. Remove one first.")

    limits.check(session, user, limits.ADD_COMPANY)  # each check reads the board
    profile = get_or_create_profile(session, user)
    try:
        jobs = job_sources.fetch_board(provider, slug, target_roles(profile))
    except job_sources.SourceError as exc:
        raise HTTPException(status_code=422, detail=f"Could not read that board: {exc}")

    names = [job["company"] for job in jobs if job["company"] != "Unknown company"]
    row = WatchedCompany(user_id=user, provider=provider, slug=slug, name=names[0] if names else job_sources.titled(slug))
    session.add(row)
    session.commit()
    session.refresh(row)
    return _company_out(row, open_jobs=len(jobs))


@router.delete("/companies/{company_id}", status_code=204)
def remove_company(company_id: int, session: Session = Depends(get_session), user: str = Depends(current_user)):
    row = session.get(WatchedCompany, company_id)
    if not row or row.user_id != user:
        raise HTTPException(status_code=404, detail="Company not found")
    session.delete(row)
    session.commit()
    return Response(status_code=204)


@router.post("/discovery/scan", response_model=Task)
def scan_now(session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Scans the user's companies and the search feeds now, and returns the finished task."""
    limits.check(session, user, limits.SCAN)
    return scan_for_user(session, user)
