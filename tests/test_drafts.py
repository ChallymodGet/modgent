"""AI drafts: the hosted caps, the AI Gateway call, and the local (Ollama) routes. No network."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from src.api import drafts
from src.api.config import settings
from src.api.drafts import DraftError, hosted_generator
from src.api.models import AiUsage, Job


@pytest.fixture
def hosted_caps(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "hosted")
    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 5.0)
    monkeypatch.setattr(settings, "ai_daily_drafts_per_user", 10)
    monkeypatch.setattr(settings, "ai_gateway_api_key", "test-key")
    monkeypatch.setattr(settings, "ai_input_usd_per_mtok", 0.10)
    monkeypatch.setattr(settings, "ai_output_usd_per_mtok", 0.50)


@pytest.fixture
def gateway(monkeypatch):
    """Stands in for AI Gateway and records what it was asked."""
    calls = []

    def fake(prompt, max_tokens, token, user_id):
        calls.append({"prompt": prompt, "max_tokens": max_tokens, "token": token, "user": user_id})
        return "A drafted reply.", 1000, 200

    monkeypatch.setattr(drafts, "call_gateway", fake)
    return calls


def spend(session, user_id="user_a", cost=0.0, when=None):
    session.add(AiUsage(user_id=user_id, kind="answer", cost_usd=cost, created_at=when or datetime.now(timezone.utc)))
    session.commit()


# --- Caps ---


def test_hosted_drafting_is_off_without_a_budget(session, monkeypatch, hosted_caps, gateway):
    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 0.0)
    status = drafts.draft_status(session, "user_a")
    assert status.enabled is False and "switched off" in status.reason
    with pytest.raises(DraftError) as err:
        hosted_generator(session, "user_a", "answer", {})("prompt", 200)
    assert err.value.status == 403
    assert gateway == [] and session.exec(select(AiUsage)).all() == []


def test_a_draft_records_its_real_cost(session, hosted_caps, gateway):
    text = hosted_generator(session, "user_a", "cover_letter", {})("Write a letter.", 500)
    assert text == "A drafted reply."
    assert gateway == [{"prompt": "Write a letter.", "max_tokens": 500, "token": "test-key", "user": "user_a"}]
    row = session.exec(select(AiUsage)).one()
    assert (row.user_id, row.kind, row.model, row.input_tokens, row.output_tokens) == ("user_a", "cover_letter", settings.ai_model, 1000, 200)
    assert row.cost_usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1_000_000)


def test_a_failed_call_is_not_counted(session, monkeypatch, hosted_caps):
    def broken(*args):
        raise DraftError(502, "The AI service answered with an error (500).")

    monkeypatch.setattr(drafts, "call_gateway", broken)
    with pytest.raises(DraftError):
        hosted_generator(session, "user_a", "answer", {})("prompt", 200)
    assert session.exec(select(AiUsage)).all() == []


def test_each_user_has_a_daily_limit(session, monkeypatch, hosted_caps, gateway):
    monkeypatch.setattr(settings, "ai_daily_drafts_per_user", 2)
    spend(session, "user_a")
    spend(session, "user_a")
    spend(session, "user_a", when=datetime.now(timezone.utc) - timedelta(days=1))  # yesterday doesn't count
    with pytest.raises(DraftError) as err:
        hosted_generator(session, "user_a", "answer", {})("prompt", 200)
    assert err.value.status == 429 and "2 drafts" in err.value.message
    # Another user is unaffected.
    assert hosted_generator(session, "user_b", "answer", {})("prompt", 200) == "A drafted reply."
    assert drafts.draft_status(session, "user_a").used_today == 2


def test_the_monthly_budget_covers_every_user(session, monkeypatch, hosted_caps, gateway):
    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 1.0)
    spend(session, "user_b", cost=1.0)
    with pytest.raises(DraftError) as err:
        hosted_generator(session, "user_a", "answer", {})("prompt", 200)
    assert err.value.status == 429 and "budget" in err.value.message
    assert drafts.draft_status(session, "user_a").enabled is False
    assert gateway == []


def test_last_months_spend_does_not_count(session, monkeypatch, hosted_caps, gateway):
    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 1.0)
    first_of_month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spend(session, cost=5.0, when=first_of_month - timedelta(minutes=1))
    assert drafts.spent_this_month(session) == 0
    assert hosted_generator(session, "user_a", "answer", {})("prompt", 200) == "A drafted reply."


def test_a_draft_that_could_overshoot_the_budget_is_refused(session, monkeypatch, hosted_caps, gateway):
    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 0.0005)
    spend(session, cost=0.0004)
    # Worst case: ~(3000/3 + 50) input tokens and 500 output tokens is more than the $0.0001 left.
    with pytest.raises(DraftError) as err:
        hosted_generator(session, "user_a", "cover_letter", {})("x" * 3000, 500)
    assert err.value.status == 429 and gateway == []


# --- AI Gateway call ---


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}
        self.ok = status < 400

    def json(self):
        return self._body


def test_gateway_request_and_reply(monkeypatch, hosted_caps):
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json)
        return FakeResponse(200, {"choices": [{"message": {"content": "  Hello.  "}}], "usage": {"prompt_tokens": 12, "completion_tokens": 3}})

    monkeypatch.setattr(drafts.requests, "post", post)
    assert drafts.call_gateway("Say hi", 50, "tok", "user_a") == ("Hello.", 12, 3)
    assert sent["url"] == "https://ai-gateway.vercel.sh/v1/chat/completions"
    assert sent["headers"] == {"Authorization": "Bearer tok"}
    assert sent["json"] == {"model": settings.ai_model, "messages": [{"role": "user", "content": "Say hi"}], "max_tokens": 50, "user": "user_a"}


@pytest.mark.parametrize("status,expected", [(402, 429), (429, 429), (500, 502)])
def test_gateway_errors_become_clear_messages(monkeypatch, status, expected):
    monkeypatch.setattr(drafts.requests, "post", lambda *a, **k: FakeResponse(status))
    with pytest.raises(DraftError) as err:
        drafts.call_gateway("prompt", 50, "tok", "user_a")
    assert err.value.status == expected


def test_gateway_credentials(monkeypatch):
    monkeypatch.setattr(settings, "ai_gateway_api_key", "")
    monkeypatch.delenv("VERCEL_OIDC_TOKEN", raising=False)
    assert drafts.gateway_token({"x-vercel-oidc-token": "oidc"}) == "oidc"
    monkeypatch.setenv("VERCEL_OIDC_TOKEN", "env-oidc")
    assert drafts.gateway_token({}) == "env-oidc"
    monkeypatch.setattr(settings, "ai_gateway_api_key", "key")
    assert drafts.gateway_token({"x-vercel-oidc-token": "oidc"}) == "key"
    monkeypatch.setattr(settings, "ai_gateway_api_key", "")
    monkeypatch.delenv("VERCEL_OIDC_TOKEN")
    with pytest.raises(DraftError) as err:
        drafts.gateway_token({})
    assert err.value.status == 503


# --- Local routes (Ollama, no caps) ---


@pytest.fixture
def local_job(session, monkeypatch):
    session.add(Job(job_id="1", title="Designer", company="Acme", location="Remote", url="https://example.com",
                    description="Design things.", match_score=80, source="LinkedIn", status="Not Reviewed"))
    session.commit()
    monkeypatch.setattr(drafts, "_cv_text", lambda session, user: "Ada Lovelace. Designed the Analytical Engine notes.")
    prompts = []

    def ollama(prompt, max_tokens=150):
        prompts.append((prompt, max_tokens))
        return "I would like to help Acme design things."

    import src.Agent.ai_generator as ai_generator

    monkeypatch.setattr(ai_generator, "generate_answer", ollama)
    return prompts


def test_local_status_uses_ollama(client):
    assert client.get("/drafts/status").json() == {"enabled": True, "provider": "ollama", "reason": None, "used_today": 0, "daily_limit": None}


def test_local_cover_letter_and_answer(client, session, local_job):
    letter = client.post("/drafts/cover-letter", json={"job_id": "1"}).json()
    assert letter["text"] == "I would like to help Acme design things."
    answer = client.post("/drafts/answer", json={"job_id": "1", "question": "Why do you want this job?"}).json()
    assert answer["text"] == "I would like to help Acme design things."
    assert [tokens for _, tokens in local_job] == [500, 200]
    assert "Designer role at Acme" in local_job[0][0] and "Why do you want this job?" in local_job[1][0]
    assert session.exec(select(AiUsage)).all() == []  # local drafts are free and unrecorded


def test_drafts_refuse_protected_questions_and_unknown_jobs(client, local_job):
    response = client.post("/drafts/answer", json={"job_id": "1", "question": "What is your Gender?"})
    assert response.status_code == 400 and "demographic" in response.json()["detail"]
    assert client.post("/drafts/cover-letter", json={"job_id": "nope"}).status_code == 404
    assert local_job == []


def test_drafts_need_a_cv(client, session):
    session.add(Job(job_id="1", title="Designer", company="Acme", location="Remote", url="https://example.com",
                    description="", match_score=80, source="LinkedIn", status="Not Reviewed"))
    session.commit()
    response = client.post("/drafts/cover-letter", json={"job_id": "1"})
    assert response.status_code == 400 and "CV" in response.json()["detail"]
