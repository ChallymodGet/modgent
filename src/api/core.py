"""
Routes that work in both modes: jobs, profile, CV, the Ledger, reviewed
questions and remembered answers. Every query is limited to the signed-in
user (always the local user in local mode). Nothing here imports Playwright.
"""
from datetime import datetime, timezone
from typing import Awaitable, Callable, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlmodel import Session, select

from src.Agent.form_filler import find_learned_answer, load_learned_map
from src.api.auth import current_user
from src.api import digest, events, limits
from src.api.config import settings
from src.api.models import (
    JOB_STATUSES,
    ApplicationAnswer,
    Job,
    LearnedAnswer,
    ProfileOut,
    ProfileUpdate,
    Task,
    get_or_create_profile,
    get_session,
    profile_to_out,
    query_jobs,
)
from src.api.storage import cv_store

router = APIRouter()

# Uploads larger than this are refused before they reach storage.
# Vercel refuses request bodies over 4.5 MB before they reach the API, so 4 MB
# keeps the refusal ours, with a message that says what to do.
MAX_CV_BYTES = 4 * 1024 * 1024

# Called after a job's status changes, with (job_id, status, session, user_id).
# Local mode registers one that saves what the user typed into the open
# application window and closes it once they've applied.
StatusHook = Callable[[str, str, Session, str], Awaitable[None]]
status_hooks: List[StatusHook] = []


def owned_job(session: Session, job_id: str, user_id: str) -> Job:
    """The job, if it belongs to this user. Someone else's job is a 404, not a 403."""
    job = session.get(Job, job_id)
    if not job or job.user_id != user_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/config")
async def app_config():
    """What the frontend needs before sign-in: the mode, and the sign-in key in hosted mode."""
    return {
        "mode": settings.app_mode,
        "automation": settings.automation_enabled,
        "auth": {"publishable_key": settings.auth_publishable_key} if settings.app_mode == "hosted" else None,
        "privacy_contact": settings.privacy_contact,
        "email_digest": digest.available(),
    }


# --- Jobs ---


@router.get("/jobs", response_model=List[Job])
async def list_jobs(status: Optional[str] = None, session: Session = Depends(get_session), user: str = Depends(current_user)):
    # The app loads the job list every time it opens, so this counts daily visits.
    # Recorded first: its commit would expire the rows returned below.
    events.record_visit(session, user)
    return query_jobs(session, status, user_id=user)


@router.get("/jobs/{job_id}", response_model=Job)
async def get_job(job_id: str, session: Session = Depends(get_session), user: str = Depends(current_user)):
    return owned_job(session, job_id, user)


@router.patch("/jobs/{job_id}", response_model=Job)
async def update_job_status_api(job_id: str, status: str, session: Session = Depends(get_session), user: str = Depends(current_user)):
    if status not in JOB_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown status '{status}'. Use one of: {', '.join(JOB_STATUSES)}.",
        )
    job = owned_job(session, job_id, user)
    job.status = status
    session.add(job)
    session.commit()
    session.refresh(job)
    for hook in status_hooks:
        await hook(job_id, status, session, user)
    return job


# --- Profile (personal details, recurring answers, CV) ---


@router.get("/profile", response_model=ProfileOut)
async def get_profile(session: Session = Depends(get_session), user: str = Depends(current_user)):
    return profile_to_out(get_or_create_profile(session, user))


@router.put("/profile", response_model=ProfileOut)
async def update_profile(update: ProfileUpdate, session: Session = Depends(get_session), user: str = Depends(current_user)):
    profile = get_or_create_profile(session, user)
    for key, value in update.model_dump(exclude_unset=True, exclude={"recurring_answers"}).items():
        setattr(profile, key, value)
    if update.recurring_answers is not None:
        profile.set_recurring_answers(update.recurring_answers)
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile_to_out(profile)


@router.post("/profile/cv", response_model=ProfileOut)
async def upload_cv(file: UploadFile = File(...), session: Session = Depends(get_session), user: str = Depends(current_user)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported for the CV.")
    contents = await file.read(MAX_CV_BYTES + 1)
    if len(contents) > MAX_CV_BYTES:
        raise HTTPException(status_code=413, detail="The CV must be 4 MB or smaller.")
    if not contents.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="That file isn't a PDF.")

    limits.check(session, user, limits.CV_UPLOAD)
    profile = get_or_create_profile(session, user)
    store = cv_store()
    previous = profile.cv_path
    profile.cv_path = store.save(user, contents)
    profile.cv_filename = file.filename
    profile.cv_uploaded_at = datetime.now(timezone.utc)
    session.add(profile)
    session.commit()
    session.refresh(profile)
    # The replaced file goes only after the new one is saved and recorded.
    if previous and previous != profile.cv_path:
        store.delete(previous)
    return profile_to_out(profile)


# --- Ledger ---


@router.get("/automation/tasks", response_model=List[Task])
async def list_tasks(limit: int = 100, session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Recent discovery and apply runs, newest first, so the Ledger survives a page refresh."""
    limit = max(1, min(limit, 500))
    return session.exec(
        select(Task).where(Task.user_id == user).order_by(Task.created_at.desc()).limit(limit)
    ).all()


@router.get("/automation/tasks/{task_id}", response_model=Task)
async def get_task_status(task_id: str, session: Session = Depends(get_session), user: str = Depends(current_user)):
    task = session.get(Task, task_id)
    if not task or task.user_id != user:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


# --- Questions and remembered answers ---


@router.get("/automation/apply/{job_id}/questions")
async def get_application_questions(job_id: str, session: Session = Depends(get_session), user: str = Depends(current_user)):
    owned_job(session, job_id, user)
    answers = session.exec(select(ApplicationAnswer).where(ApplicationAnswer.job_id == job_id)).all()
    learned = load_learned_map(session, user)
    payload = []
    for answer in answers:
        data = answer.model_dump()
        saved = find_learned_answer(answer.question, learned)
        data["remembered"] = bool(saved) and saved == answer.draft_answer
        payload.append(data)
    return payload


@router.get("/learned-answers", response_model=List[LearnedAnswer])
async def list_learned_answers(session: Session = Depends(get_session), user: str = Depends(current_user)):
    return session.exec(
        select(LearnedAnswer).where(LearnedAnswer.user_id == user).order_by(LearnedAnswer.updated_at.desc())
    ).all()


@router.delete("/learned-answers/{answer_id}")
async def delete_learned_answer(answer_id: int, session: Session = Depends(get_session), user: str = Depends(current_user)):
    row = session.get(LearnedAnswer, answer_id)
    if not row or row.user_id != user:
        raise HTTPException(status_code=404, detail="Saved answer not found")
    session.delete(row)
    session.commit()
    return {"status": "deleted"}
