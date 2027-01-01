"""
The user's own data: download all of it, or delete all of it.

Deleting removes every row the user owns and their CV file. It doesn't close
the sign-in account (that lives with the sign-in provider); signing in again
starts an empty profile. AI usage rows are kept without the user's id, so the
site's monthly AI budget stays accurate.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import delete, update
from sqlmodel import Session, select

from src.api import limits
from src.api.auth import current_user
from src.api.models import (
    LOCAL_USER,
    AiUsage,
    ApplicationAnswer,
    Event,
    ExtensionToken,
    Job,
    LearnedAnswer,
    Profile,
    RateEvent,
    Task,
    WatchedCompany,
    get_or_create_profile,
    get_session,
    profile_to_out,
)
from src.api.storage import cv_store

router = APIRouter()

DELETED_USER = "deleted"


def _rows(session: Session, model, user: str):
    return [row.model_dump(mode="json") for row in session.exec(select(model).where(model.user_id == user)).all()]


@router.get("/account/export")
def export_data(session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Everything stored for this user, as one JSON file. The CV itself is the PDF they uploaded."""
    limits.check(session, user, limits.EXPORT)
    profile = get_or_create_profile(session, user)
    job_ids = list(session.exec(select(Job.job_id).where(Job.user_id == user)).all())
    answers = session.exec(select(ApplicationAnswer).where(ApplicationAnswer.job_id.in_(job_ids))).all() if job_ids else []
    body = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": profile_to_out(profile).model_dump(mode="json"),
        "jobs": _rows(session, Job, user),
        "application_answers": [row.model_dump(mode="json") for row in answers],
        "learned_answers": _rows(session, LearnedAnswer, user),
        "watched_companies": _rows(session, WatchedCompany, user),
        "activity": _rows(session, Task, user),
    }
    return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="modgent-data.json"', "Cache-Control": "no-store"})


class DeleteIn(BaseModel):
    confirm: str


@router.delete("/account", status_code=204)
def delete_data(body: DeleteIn, session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Deletes everything this user has stored. They must type DELETE to confirm."""
    if body.confirm != "DELETE":
        raise HTTPException(status_code=400, detail="Type DELETE to confirm.")
    if user == LOCAL_USER:
        # The local install has no accounts; its data is the jobs.db file on this machine.
        raise HTTPException(status_code=400, detail="This is the local app. Your data is the jobs.db file and data/cv folder on this computer.")

    profile = session.exec(select(Profile).where(Profile.user_id == user)).first()
    cv_path = profile.cv_path if profile else ""

    job_ids = list(session.exec(select(Job.job_id).where(Job.user_id == user)).all())
    if job_ids:
        session.exec(delete(ApplicationAnswer).where(ApplicationAnswer.job_id.in_(job_ids)))
    # Tasks point at jobs, so they go first.
    for model in (Task, Job, LearnedAnswer, WatchedCompany, ExtensionToken, RateEvent, Event, Profile):
        session.exec(delete(model).where(model.user_id == user))
    session.exec(update(AiUsage).where(AiUsage.user_id == user).values(user_id=DELETED_USER))
    session.commit()

    # The file goes after the rows, so a failure here never leaves rows pointing at nothing.
    if cv_path:
        cv_store().delete(cv_path)
    return Response(status_code=204)
