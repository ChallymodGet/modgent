"""
AI drafts: cover letters and answers to application questions, on request.

Local mode drafts with Ollama on the user's machine: free, so no caps.
Hosted mode drafts through Vercel AI Gateway, capped twice:
- a monthly dollar budget for the whole site (AI_MONTHLY_BUDGET_USD; 0 = off), and
- a number of drafts per user per day (AI_DAILY_DRAFTS_PER_USER).

Each hosted draft is recorded in `ai_usage` before the model is called, priced
at the most it could cost, so drafts running at the same time can't overshoot.
The real cost replaces that estimate when the answer arrives; a failed call
removes the row and isn't counted.

Drafts are only ever shown to the user to edit and copy. Nothing is submitted.
"""
import os
from datetime import datetime, timezone
from typing import Callable, Optional

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field as PydanticField
from sqlalchemy import func
from sqlmodel import Session, select

from src.api.auth import current_user
from src.api.config import settings
from src.api.core import owned_job
from src.api.models import AiUsage, get_or_create_profile, get_session
from src.api.storage import cv_store

router = APIRouter()

Generate = Callable[[str, int], Optional[str]]


class DraftError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Caps ---


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def spent_this_month(session: Session, now: Optional[datetime] = None) -> float:
    now = now or datetime.now(timezone.utc)
    total = session.exec(select(func.coalesce(func.sum(AiUsage.cost_usd), 0.0)).where(AiUsage.created_at >= _month_start(now))).one()
    return float(total or 0.0)


def drafts_today(session: Session, user_id: str, now: Optional[datetime] = None) -> int:
    now = now or datetime.now(timezone.utc)
    return int(session.exec(select(func.count()).select_from(AiUsage).where(AiUsage.user_id == user_id, AiUsage.created_at >= _day_start(now))).one())


def price(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * settings.ai_input_usd_per_mtok + output_tokens * settings.ai_output_usd_per_mtok) / 1_000_000


def worst_case_cost(prompt: str, max_tokens: int) -> float:
    # A token is at least ~3 characters of English, so this over-counts the prompt.
    return price(len(prompt) // 3 + 50, max_tokens)


def blocked_reason(session: Session, user_id: str) -> Optional[DraftError]:
    """Why this user can't draft right now, or None. Hosted mode only."""
    if settings.ai_monthly_budget_usd <= 0:
        return DraftError(403, "AI drafts are switched off on this site.")
    if spent_this_month(session) >= settings.ai_monthly_budget_usd:
        return DraftError(429, "This month's AI budget for the site is used up. Drafts come back on the 1st.")
    limit = settings.ai_daily_drafts_per_user
    if drafts_today(session, user_id) >= limit:
        return DraftError(429, f"You've used today's {limit} drafts. They reset at midnight UTC.")
    return None


# --- AI Gateway ---


def gateway_token(request_headers) -> str:
    """An AI Gateway API key if one is set, else the deployment's OIDC token."""
    token = settings.ai_gateway_api_key or request_headers.get("x-vercel-oidc-token") or os.environ.get("VERCEL_OIDC_TOKEN", "")
    if not token:
        raise DraftError(503, "AI drafts aren't set up on this deployment (no AI Gateway credentials).")
    return token


def call_gateway(prompt: str, max_tokens: int, token: str, user_id: str) -> tuple[str, int, int]:
    """Returns (text, input_tokens, output_tokens)."""
    try:
        response = requests.post(
            settings.ai_gateway_url,
            headers={"Authorization": f"Bearer {token}"},
            json={
                "model": settings.ai_model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                # Reporting only: lets AI Gateway Logs show spend per user.
                "user": user_id,
            },
            timeout=60,
        )
    except requests.RequestException:
        raise DraftError(502, "Couldn't reach the AI service. Try again in a minute.")
    if response.status_code in (402, 429):
        raise DraftError(429, "The AI service is out of credit or busy. Try again later.")
    if not response.ok:
        raise DraftError(502, f"The AI service answered with an error ({response.status_code}).")
    body = response.json()
    text = ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    usage = body.get("usage") or {}
    return text.strip(), int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


def hosted_generator(session: Session, user_id: str, kind: str, request_headers) -> Generate:
    """A generate(prompt, max_tokens) that enforces the caps and records the cost."""

    def generate(prompt: str, max_tokens: int) -> Optional[str]:
        blocked = blocked_reason(session, user_id)
        if blocked:
            raise blocked
        estimate = worst_case_cost(prompt, max_tokens)
        if spent_this_month(session) + estimate > settings.ai_monthly_budget_usd:
            raise DraftError(429, "This month's AI budget for the site is used up. Drafts come back on the 1st.")
        token = gateway_token(request_headers)

        row = AiUsage(user_id=user_id, kind=kind, model=settings.ai_model, cost_usd=estimate)
        session.add(row)
        session.commit()
        try:
            text, used_in, used_out = call_gateway(prompt, max_tokens, token, user_id)
        except Exception:
            session.delete(row)
            session.commit()
            raise
        row.input_tokens, row.output_tokens = used_in, used_out
        # No usage reported: keep the estimate, so the budget errs on the safe side.
        if used_in or used_out:
            row.cost_usd = price(used_in, used_out)
        session.add(row)
        session.commit()
        return text

    return generate


def local_generator() -> Generate:
    from src.Agent.ai_generator import generate_answer

    return lambda prompt, max_tokens: generate_answer(prompt, max_tokens=max_tokens)


# --- Routes ---


class DraftStatus(BaseModel):
    enabled: bool
    provider: str  # "ollama" or "gateway"
    reason: Optional[str] = None
    used_today: int = 0
    daily_limit: Optional[int] = None


class AnswerIn(BaseModel):
    job_id: str
    question: str = PydanticField(min_length=3, max_length=500)


class CoverLetterIn(BaseModel):
    job_id: str


class DraftOut(BaseModel):
    text: str
    status: DraftStatus


def draft_status(session: Session, user: str) -> DraftStatus:
    if settings.app_mode == "local":
        return DraftStatus(enabled=True, provider="ollama")
    blocked = blocked_reason(session, user)
    return DraftStatus(
        enabled=blocked is None,
        provider="gateway",
        reason=blocked.message if blocked else None,
        used_today=drafts_today(session, user),
        daily_limit=settings.ai_daily_drafts_per_user,
    )


def _cv_text(session: Session, user: str) -> str:
    from src.Agent.read_cv import extract_cv_text

    profile = get_or_create_profile(session, user)
    if not profile.has_cv():
        raise HTTPException(status_code=400, detail="Upload your CV in the Profile tab first. Drafts use only facts from it.")
    with cv_store().local_path(profile.cv_path) as path:
        return extract_cv_text(str(path)) or ""


def _generator(session: Session, user: str, kind: str, request: Request) -> Generate:
    if settings.app_mode == "local":
        return local_generator()
    return hosted_generator(session, user, kind, request.headers)


@router.get("/drafts/status", response_model=DraftStatus)
def get_draft_status(session: Session = Depends(get_session), user: str = Depends(current_user)):
    return draft_status(session, user)


@router.post("/drafts/cover-letter", response_model=DraftOut)
def draft_cover_letter_route(body: CoverLetterIn, request: Request, session: Session = Depends(get_session), user: str = Depends(current_user)):
    from src.Agent.form_filler import draft_cover_letter

    job = owned_job(session, body.job_id, user)
    cv_text = _cv_text(session, user)
    try:
        text = draft_cover_letter(job, cv_text, generate=_generator(session, user, "cover_letter", request))
    except DraftError as err:
        raise HTTPException(status_code=err.status, detail=err.message)
    return DraftOut(text=text, status=draft_status(session, user))


@router.post("/drafts/answer", response_model=DraftOut)
def draft_answer_route(body: AnswerIn, request: Request, session: Session = Depends(get_session), user: str = Depends(current_user)):
    from src.Agent.answer_generator import generate_application_answer
    from src.Agent.form_filler import is_protected_field
    from src.Agent.parse_cv import build_candidate_summary

    if is_protected_field(body.question):
        raise HTTPException(status_code=400, detail="ModGent doesn't draft answers to equal-opportunity or demographic questions. Answer those yourself.")
    job = owned_job(session, body.job_id, user)
    summary = build_candidate_summary(_cv_text(session, user))
    context = {"title": job.title, "company": job.company, "description": job.description or ""}
    try:
        text = generate_application_answer(body.question, context, summary, generate=_generator(session, user, "answer", request))
    except DraftError as err:
        raise HTTPException(status_code=err.status, detail=err.message)
    if not text:
        raise HTTPException(status_code=503, detail="Couldn't reach Ollama. Start it with 'ollama serve' and try again.")
    return DraftOut(text=text.strip(), status=draft_status(session, user))
