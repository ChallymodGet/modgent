"""
Browser automation: discovery, applying, and typing reviewed answers into the
open application. Local mode only. These drive a visible Edge window on the
user's own machine, which a hosted server can't do; in hosted mode the
browser extension takes this role and this module is never imported.
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlmodel import Session

from src.Agent import session_registry
from src.Agent.application_runner import advance_application, apply_to_job
from src.Agent.form_filler import apply_final_answers_to_page, harvest_user_filled_fields, remember_answer
from src.Agent.job_scorer import score_job
from src.Agent.parse_cv import build_candidate_summary, build_skills_from_cv
from src.Agent.pipeline import filter_jobs_by_score, group_by_posting
from src.Agent.read_cv import extract_cv_text
from src.Agent.scraper import search_all_boards
from src.api.auth import current_user
from src.api.core import owned_job, status_hooks
from src.api.discovery import fetch_source_jobs
from src.api.models import (
    LOCAL_USER,
    AnswerUpdate,
    ApplicationAnswer,
    Job,
    Task,
    engine,
    get_or_create_profile,
    get_session,
    save_job,
    update_job_status,
)

router = APIRouter()


# --- Shared helpers ---


def _update_task(session: Session, task: Optional[Task], **fields) -> None:
    """Writes fields onto a task row (if it still exists) and commits."""
    if not task:
        return
    for key, value in fields.items():
        setattr(task, key, value)
    task.updated_at = datetime.now(timezone.utc)
    session.add(task)
    session.commit()


def _start_task(session: Session, background_tasks: BackgroundTasks, task_type: str, runner, *args, job_id: Optional[str] = None) -> dict:
    task_id = str(uuid.uuid4())
    session.add(Task(task_id=task_id, task_type=task_type, status="pending", job_id=job_id))
    session.commit()
    background_tasks.add_task(runner, task_id, *args)
    return {"task_id": task_id, "status": "started"}


def _contact_from_profile(profile) -> dict:
    return {
        "name": profile.name,
        "email": profile.email,
        "phone": profile.phone,
        "linkedin_url": profile.linkedin_url,
        "portfolio_url": profile.portfolio_url,
        "location": profile.location,
        "country": profile.country,
    }


async def _live_page(job_id: str):
    """The job's open application page, or None. Also reports whether the user had closed it."""
    reopened = await session_registry.drop_if_closed(job_id)
    live = await session_registry.get_session(job_id)
    return (live["page"] if live is not None else None), reopened


async def _harvest(page, session: Session) -> int:
    """Remembers answers the user typed straight into the live form."""
    profile = get_or_create_profile(session)
    return await harvest_user_filled_fields(
        page, _contact_from_profile(profile), profile.recurring_answers(), session
    )


# --- Background tasks (they run as the local user) ---


async def run_discovery_task(task_id: str):
    """
    Background task that runs the full job discovery pipeline: scrape ->
    dedupe cross-listed postings -> score against the candidate's ACTUAL
    CV (skills) and target roles -> keep only jobs that meet the profile's
    minimum match score -> save.
    """
    with Session(engine) as session:
        task = session.get(Task, task_id)
        _update_task(session, task, status="running")

        try:
            latest: dict = {}

            async def publish(event: dict):
                latest.update(event)
                _update_task(session, task, progress=json.dumps(event), result=event.get("message"))

            profile = get_or_create_profile(session)
            if not profile.has_cv():
                raise RuntimeError(
                    "No CV uploaded. Upload a CV in the Profile tab before running discovery."
                )
            if not profile.target_roles.strip():
                raise RuntimeError(
                    "No target roles set. Add at least one target role in the Profile tab."
                )

            roles = [r.strip() for r in profile.target_roles.split(",") if r.strip()]

            # CV parsing/scoring is CPU-bound and uses blocking I/O (pdfplumber),
            # so it's offloaded to a worker thread instead of blocking the
            # event loop that the scraper and the rest of the API share.
            await publish({
                "phase": "preparing",
                "found": 0,
                "message": "Reading your CV",
                "boards": {"LinkedIn": "waiting", "Indeed": "waiting", "Wellfound": "waiting", "Job APIs": "waiting"},
                "counts": {},
            })
            core_skills = await asyncio.to_thread(build_skills_from_cv, profile.cv_path)

            print(f"Starting discovery run for: {profile.target_roles}")
            jobs = await search_all_boards(
                keywords=profile.target_roles,
                location=profile.job_search_location,
                on_progress=publish,
            )

            # Then the watched company boards and public feeds, the same sources hosted scans read.
            boards = latest.get("boards", {})
            counts = latest.get("counts", {})
            await publish({
                "phase": "searching", "found": len(jobs), "message": "Reading company boards and job feeds",
                "boards": {**boards, "Job APIs": "reading"}, "counts": counts,
            })
            api_jobs, _ = await asyncio.to_thread(fetch_source_jobs, session, LOCAL_USER, roles)
            jobs = jobs + api_jobs
            latest["boards"] = {**boards, "Job APIs": "done"}
            latest["counts"] = {**counts, "Job APIs": len(api_jobs)}

            await publish({
                "phase": "scoring",
                "found": len(jobs),
                "message": f"Scoring {len(jobs)} listings against your CV",
                "boards": latest.get("boards", {}),
                "counts": latest.get("counts", {}),
            })

            # Dedupe postings cross-listed under identical company/title/description
            # (this grouping used to be computed and then silently thrown away).
            grouped = group_by_posting(jobs)
            deduped_jobs = [postings[0] for postings in grouped.values()]

            scored_jobs = [
                {**job_data, "score": score_job(job_data, roles, core_skills)}
                for job_data in deduped_jobs
            ]

            qualifying_jobs = filter_jobs_by_score(scored_jobs, profile.min_match_score)

            count = 0
            for job_data in qualifying_jobs:
                if save_job(job_data, job_data["score"]):
                    count += 1

            _update_task(
                session, task,
                status="completed",
                result=(
                    f"Scraped {len(jobs)} postings, {len(deduped_jobs)} unique after dedup, "
                    f"{len(qualifying_jobs)} met the {profile.min_match_score}% match threshold, "
                    f"saved {count} new job(s)."
                ),
            )
        except Exception as e:
            _update_task(session, task, status="failed", result=str(e))


_OUTCOMES = {
    "needs_you": (
        "This page has required fields only you can answer. "
        "Answer them in the review window. They're saved for next time, then the agent continues."
    ),
    "review": "Stopped on Review. Check the form, click Submit yourself, then mark the job Applied.",
    "stopped": "Paused on the open application. Fill anything still blank in the window, then click Continue.",
}

# Said before the outcome when the user had closed the window and the agent
# opened the application again. The outcome itself still decides what the UI
# does next (a reopened form can still need the review window).
_REOPENED_NOTE = "The application window was closed, so it was opened again. "


def _public_error(exc: Exception) -> str:
    text = str(exc)
    lowered = text.lower()
    if "already in use" in lowered or "existing browser session" in lowered:
        return (
            "An application window is already open. Close it, then click Apply again. "
            "If that window is this application, click Continue on the job."
        )
    first = text.strip().splitlines()[0] if text.strip() else "The application could not be opened."
    return first[:300]


def _finish_apply_task(session: Session, task: Optional[Task], outcome: str, reopened: bool = False) -> None:
    _update_task(
        session, task,
        status="completed",
        progress=json.dumps({"phase": outcome, "reopened": reopened}),
        result=(_REOPENED_NOTE if reopened else "") + _OUTCOMES.get(outcome, _OUTCOMES["stopped"]),
    )


async def _load_candidate(session: Session):
    profile = get_or_create_profile(session)
    if not profile.has_cv():
        raise RuntimeError("No CV uploaded. Upload a CV in the Profile tab before applying to jobs.")
    cv_text = await asyncio.to_thread(extract_cv_text, profile.cv_path)
    summary = await asyncio.to_thread(build_candidate_summary, cv_text)
    return summary, _contact_from_profile(profile), profile.recurring_answers(), profile.cv_path, profile.cv_filename, cv_text


async def run_application_task(task_id: str, job_id: str, resume: bool = False):
    """
    Opens (or, with resume, keeps filling) the job's application using the
    candidate's real CV and Profile. Resuming first remembers anything the
    user typed into the open form themselves. Never clicks Submit.
    """
    with Session(engine) as session:
        task = session.get(Task, task_id)
        _update_task(
            session, task,
            status="running",
            job_id=job_id,
            result="Waiting for the application page to finish loading.",
            progress=json.dumps({"phase": "loading"}),
        )

        try:
            job = session.get(Job, job_id)
            if not job:
                raise RuntimeError("Job not found")
            summary, contact, recurring, cv_path, cv_name, cv_text = await _load_candidate(session)
            page, reopened = await _live_page(job_id)

            if page is None:
                outcome = await apply_to_job(
                    job_id, summary, contact, recurring, cv_path, session,
                    cv_name=cv_name, cv_text=cv_text,
                )
            else:
                if resume:
                    await harvest_user_filled_fields(page, contact, recurring, session)
                outcome = await advance_application(
                    page, job, summary, contact, recurring, cv_path, session,
                    replay=True, cv_name=cv_name, cv_text=cv_text,
                )
            _finish_apply_task(session, task, outcome or "stopped", reopened)
        except Exception as e:
            _update_task(session, task, status="failed", result=_public_error(e))


def _learned_note(count: int) -> str:
    if count == 1:
        return " Saved 1 answer for the next time this question appears."
    if count > 1:
        return f" Saved {count} answers for the next time these questions appear."
    return ""


async def close_window_after_applying(job_id: str, status: str, session: Session, user: str) -> None:
    """Saves what the user typed into the open application, then closes it once they're done."""
    if status == "Applied":
        page, _ = await _live_page(job_id)
        if page is not None:
            await _harvest(page, session)
    if status in ("Applied", "Ghosted"):
        await session_registry.close_session(job_id)


status_hooks.append(close_window_after_applying)


# --- Endpoints ---


@router.post("/automation/discovery")
async def trigger_discovery(background_tasks: BackgroundTasks, session: Session = Depends(get_session)):
    return _start_task(session, background_tasks, "discovery", run_discovery_task)


@router.post("/automation/apply/{job_id}")
async def trigger_apply(job_id: str, background_tasks: BackgroundTasks, session: Session = Depends(get_session), user: str = Depends(current_user)):
    owned_job(session, job_id, user)
    if not get_or_create_profile(session).has_cv():
        raise HTTPException(
            status_code=400,
            detail="Upload a CV in the Profile tab before applying to jobs.",
        )
    return _start_task(session, background_tasks, "apply", run_application_task, job_id, job_id=job_id)


@router.post("/automation/apply/{job_id}/continue")
async def continue_apply(job_id: str, background_tasks: BackgroundTasks, session: Session = Depends(get_session), user: str = Depends(current_user)):
    """
    Scans the open application again. Use this after answering required
    fields, or after moving to the next page yourself.
    """
    owned_job(session, job_id, user)
    return _start_task(session, background_tasks, "apply", run_application_task, job_id, True, job_id=job_id)


@router.post("/automation/apply/{job_id}/answers")
async def submit_answers(job_id: str, answers: List[AnswerUpdate], session: Session = Depends(get_session), user: str = Depends(current_user)):
    """
    Saves the human-reviewed, finalized answers AND, if the job's browser
    session is still open, types them into the live application form.
    This never marks the job "Applied" by itself — the human still has to
    actually look at the form and click Submit, then mark it Applied via
    PATCH /jobs/{job_id}.
    """
    owned_job(session, job_id, user)

    finalized: List[tuple] = []
    learned_count = 0
    for item in answers:
        ans = session.get(ApplicationAnswer, item.answer_id)
        if ans and ans.job_id == job_id:
            previous = (ans.draft_answer or "").strip()
            final = (item.final_answer or "").strip()
            ans.final_answer = item.final_answer
            ans.is_reviewed = True
            session.add(ans)
            finalized.append((ans.question, item.final_answer))
            # Only answers the user actually typed or changed are remembered.
            # An untouched AI draft stays a one-off for this job.
            if (
                final
                and final != previous
                and ans.question.strip().lower() != "cover letter"
                and remember_answer(session, ans.question, final)
            ):
                learned_count += 1

    session.commit()

    page, _ = await _live_page(job_id)
    if page is None:
        update_job_status(job_id, "Ready to Submit")
        return {
            "status": (
                "Answers saved, but this job's browser session is no longer open "
                "(e.g. the server restarted). Open the job's application page again "
                "to type these in, then submit manually."
                + _learned_note(learned_count)
            ),
            "typed_into_live_form": False,
            "learned": learned_count,
        }

    learned_count += await _harvest(page, session)
    result = await apply_final_answers_to_page(page, finalized)
    return {
        "status": (
            "Answers saved. The agent is filling the next page."
            + _learned_note(learned_count)
        ),
        "typed_into_live_form": True,
        "learned": learned_count,
        **result,
    }


@router.post("/automation/apply/{job_id}/close")
async def close_apply_session(job_id: str):
    """
    Manually closes a job's lingering browser session (e.g. the user
    abandoned the application without marking it Applied/Ghosted).
    """
    closed = await session_registry.close_session(job_id)
    return {"status": "closed" if closed else "no active session for this job"}
