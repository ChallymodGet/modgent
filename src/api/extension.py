"""
The browser extension's side of the API, in both modes.

The extension fills application forms in the user's own browser, so hosted
users get the same help the local Edge automation gives. It never submits:
it fills, marks what's left, and the user clicks Submit.

Connecting: the signed-in web app asks POST /extension/token for a key and
hands it to the extension on the ModGent page. The key is stored hashed and
opens only the routes below marked "extension key", so a leaked key can read
the details used to fill forms and add remembered answers, nothing more.
In local mode no key is needed, as with every other route.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from src.Agent.form_filler import load_learned_map, remember_answer
from src.api.auth import current_user
from src.api import events, limits
from src.api.config import settings
from src.api.models import LOCAL_USER, ExtensionToken, engine, get_or_create_profile, get_session
from src.api.storage import cv_store

router = APIRouter()

TOKEN_PREFIX = "mgx_"
# last_used_at is a hint for the user, not an audit log; don't write it on every call.
_TOUCH_EVERY = timedelta(minutes=10)
_bearer = HTTPBearer(auto_error=False)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="The extension isn't connected. Open ModGent, go to Profile, and click Connect extension.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def extension_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> str:
    """The user an extension key belongs to. Local mode needs no key."""
    if settings.app_mode == "local":
        return LOCAL_USER
    if credentials is None or not credentials.credentials.startswith(TOKEN_PREFIX):
        raise _unauthorized()
    with Session(engine) as session:
        row = session.exec(select(ExtensionToken).where(ExtensionToken.token_hash == _hash(credentials.credentials))).first()
        if not row:
            raise _unauthorized()
        now = datetime.now(timezone.utc)
        last = row.last_used_at
        if last is None or now - (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) > _TOUCH_EVERY:
            row.last_used_at = now
            session.add(row)
            session.commit()
        return row.user_id


# --- Connecting (signed-in web app) ---


class TokenStatus(BaseModel):
    connected: bool
    created_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None


class NewToken(BaseModel):
    token: str
    created_at: datetime


def _user_tokens(session: Session, user_id: str) -> List[ExtensionToken]:
    return session.exec(select(ExtensionToken).where(ExtensionToken.user_id == user_id)).all()


@router.get("/extension/token", response_model=TokenStatus)
def token_status(session: Session = Depends(get_session), user: str = Depends(current_user)):
    rows = _user_tokens(session, user)
    if not rows:
        return TokenStatus(connected=False)
    return TokenStatus(connected=True, created_at=rows[0].created_at, last_used_at=rows[0].last_used_at)


@router.post("/extension/token", response_model=NewToken, status_code=201)
def create_token(session: Session = Depends(get_session), user: str = Depends(current_user)):
    """A new extension key, shown only in this answer. Any older key stops working."""
    limits.check(session, user, limits.EXTENSION_TOKEN)
    for row in _user_tokens(session, user):
        session.delete(row)
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = ExtensionToken(user_id=user, token_hash=_hash(token))
    session.add(row)
    events.record(session, user, events.EXTENSION_CONNECT)
    session.commit()
    session.refresh(row)
    return NewToken(token=token, created_at=row.created_at)


@router.delete("/extension/token", status_code=204)
def revoke_token(session: Session = Depends(get_session), user: str = Depends(current_user)):
    for row in _user_tokens(session, user):
        session.delete(row)
    session.commit()
    return Response(status_code=204)


# --- What the extension calls (extension key) ---


class FillData(BaseModel):
    contact: Dict[str, str]
    recurring_answers: Dict[str, str]
    # question key -> answer, the same keys the local agent uses.
    learned: Dict[str, str]
    has_cv: bool
    cv_filename: str


class LearnedItem(BaseModel):
    question: str = Field(max_length=2000)
    answer: str = Field(max_length=10000)


class LearnedIn(BaseModel):
    items: List[LearnedItem] = Field(max_length=200)


@router.get("/extension/fill-data", response_model=FillData)
def fill_data(session: Session = Depends(get_session), user: str = Depends(extension_user)):
    """Everything the extension needs to fill a form: contact details, saved answers and remembered answers."""
    profile = get_or_create_profile(session, user)
    contact = {
        field: getattr(profile, field) or ""
        for field in ("name", "email", "phone", "linkedin_url", "portfolio_url", "location", "country")
    }
    return FillData(
        contact=contact,
        recurring_answers={k: str(v) for k, v in profile.recurring_answers().items()},
        learned=load_learned_map(session, user),
        has_cv=profile.has_cv(),
        cv_filename=profile.cv_filename or "CV.pdf",
    )


@router.get("/extension/cv")
def download_cv(session: Session = Depends(get_session), user: str = Depends(extension_user)):
    """The user's CV, for the extension to attach to an application's upload field."""
    profile = get_or_create_profile(session, user)
    if not profile.has_cv():
        raise HTTPException(status_code=404, detail="No CV uploaded. Upload one in the Profile tab.")
    with cv_store().local_path(profile.cv_path) as path:
        data = path.read_bytes()
    return Response(content=data, media_type="application/pdf", headers={"Cache-Control": "no-store"})


@router.post("/extension/learned-answers")
def save_learned(body: LearnedIn, session: Session = Depends(get_session), user: str = Depends(extension_user)):
    """Answers the user typed into fields the extension left blank, kept for the next application."""
    saved = sum(1 for item in body.items if remember_answer(session, item.question, item.answer, user))
    events.record(session, user, events.EXTENSION_HARVEST, count=saved)
    session.commit()
    return {"saved": saved}


class FillReport(BaseModel):
    """What one fill did, counted for the admin panel. No field values."""

    site: str = Field(max_length=253)
    filled: int = Field(ge=0, le=1000)
    needs_you: int = Field(ge=0, le=1000)


@router.post("/extension/activity", status_code=204)
def report_fill(body: FillReport, session: Session = Depends(get_session), user: str = Depends(extension_user)):
    """The extension reports each fill: the site's host name and how many fields it filled and left."""
    limits.check(session, user, limits.EXTENSION_FILL)
    host = events.site_host(body.site)
    if host is None:
        raise HTTPException(status_code=422, detail="site must be a host name, such as jobs.lever.co.")
    events.record(session, user, events.EXTENSION_FILL, detail=host, ok=body.needs_you == 0, count=body.filled)
    session.commit()
    return Response(status_code=204)
