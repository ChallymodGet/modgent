"""HTTP-level tests for src/api/main.py. No browser: anything that would open one is stubbed."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.api.models import ApplicationAnswer, Job, Task, get_or_create_profile


@pytest.fixture
def client(session):
    with TestClient(main.app) as test_client:
        yield test_client


def add_job(session, job_id="1", score=80, status="Not Reviewed"):
    session.add(Job(job_id=job_id, title="Designer", company="Acme", location="Remote",
                    url="https://example.com", description="", match_score=score,
                    source="LinkedIn", status=status))
    session.commit()


@pytest.fixture
def with_cv(session, tmp_path):
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    profile = get_or_create_profile(session)
    profile.cv_path = str(cv)
    profile.cv_filename = "cv.pdf"
    session.add(profile)
    session.commit()
    return cv


# --- Jobs ---


def test_jobs_are_listed_best_match_first_and_filter_by_status(client, session):
    add_job(session, "low", score=40)
    add_job(session, "high", score=90)
    add_job(session, "done", score=70, status="Applied")

    assert [job["job_id"] for job in client.get("/jobs").json()] == ["high", "done", "low"]
    assert [job["job_id"] for job in client.get("/jobs", params={"status": "Applied"}).json()] == ["done"]


def test_missing_job_is_404(client):
    assert client.get("/jobs/nope").status_code == 404
    assert client.post("/automation/apply/nope/continue").status_code == 404
    assert client.post("/automation/apply/nope/answers", json=[]).status_code == 404


# --- Profile ---


def test_profile_update_round_trips_including_recurring_answers(client):
    response = client.put("/profile", json={
        "name": "Ada",
        "min_match_score": 55,
        "recurring_answers": {"how_heard": "Referral"},
    })
    assert response.status_code == 200

    profile = client.get("/profile").json()
    assert profile["name"] == "Ada"
    assert profile["min_match_score"] == 55
    assert profile["recurring_answers"] == {"how_heard": "Referral"}
    assert profile["has_cv"] is False


def test_cv_upload_rejects_non_pdf(client):
    response = client.post("/profile/cv", files={"file": ("cv.docx", b"x", "application/octet-stream")})
    assert response.status_code == 400


# --- Starting tasks ---


def test_apply_needs_a_cv(client, session):
    add_job(session)
    response = client.post("/automation/apply/1")
    assert response.status_code == 400
    assert "CV" in response.json()["detail"]


def test_apply_and_continue_create_tasks_and_hand_off_to_the_runner(client, session, with_cv, monkeypatch):
    calls = []

    async def fake_runner(task_id, job_id, resume=False):
        calls.append((job_id, resume))

    monkeypatch.setattr(main, "run_application_task", fake_runner)
    add_job(session)

    started = client.post("/automation/apply/1").json()
    continued = client.post("/automation/apply/1/continue").json()

    assert started["status"] == continued["status"] == "started"
    assert calls == [("1", False), ("1", True)]
    session.expire_all()
    task = session.get(Task, started["task_id"])
    assert (task.task_type, task.job_id) == ("apply", "1")


def test_discovery_creates_a_task(client, session, monkeypatch):
    seen = []

    async def fake_discovery(task_id):
        seen.append(task_id)

    monkeypatch.setattr(main, "run_discovery_task", fake_discovery)

    body = client.post("/automation/discovery").json()

    assert seen == [body["task_id"]]
    assert session.get(Task, body["task_id"]).task_type == "discovery"


def test_discovery_without_cv_fails_with_a_readable_message(session):
    session.add(Task(task_id="d", task_type="discovery", status="pending"))
    session.commit()

    asyncio.run(main.run_discovery_task("d"))

    session.expire_all()
    task = session.get(Task, "d")
    assert task.status == "failed"
    assert "No CV uploaded" in task.result


# --- The apply runner ---


@pytest.fixture
def stub_automation(monkeypatch):
    """Replaces the browser-driving pieces of the apply runner and records what ran."""
    record = {"harvested": 0, "opened": 0, "advanced": 0, "live": None, "outcome": "needs_you"}

    async def load_candidate(session):
        return "summary", {"name": "Ada"}, {}, "cv.pdf", "cv.pdf", "cv text"

    async def live_page(job_id):
        return record["live"], False

    async def harvest(page, contact, recurring, session):
        record["harvested"] += 1
        return 0

    async def apply_to_job(*args, **kwargs):
        record["opened"] += 1
        return record["outcome"]

    async def advance(*args, **kwargs):
        record["advanced"] += 1
        return record["outcome"]

    monkeypatch.setattr(main, "_load_candidate", load_candidate)
    monkeypatch.setattr(main, "_live_page", live_page)
    monkeypatch.setattr(main, "harvest_user_filled_fields", harvest)
    monkeypatch.setattr(main, "apply_to_job", apply_to_job)
    monkeypatch.setattr(main, "advance_application", advance)
    return record


def _run(session, resume=False):
    session.add(Task(task_id="t", task_type="apply", status="pending", job_id="1"))
    session.commit()
    asyncio.run(main.run_application_task("t", "1", resume))
    session.expire_all()
    return session.get(Task, "t")


def test_runner_opens_a_new_window_when_none_is_live(session, stub_automation):
    add_job(session)

    task = _run(session)

    assert stub_automation["opened"] == 1 and stub_automation["advanced"] == 0
    assert task.status == "completed"
    assert json.loads(task.progress)["phase"] == "needs_you"


def test_runner_reuses_the_live_window_and_only_resume_harvests(session, stub_automation):
    add_job(session)
    stub_automation["live"] = object()

    _run(session, resume=False)
    assert stub_automation["harvested"] == 0

    session.delete(session.get(Task, "t"))
    session.commit()
    _run(session, resume=True)

    assert stub_automation["opened"] == 0
    assert stub_automation["advanced"] == 2
    assert stub_automation["harvested"] == 1


def test_runner_marks_the_task_failed_with_a_public_error(session, stub_automation):
    task = _run(session)  # no job row

    assert task.status == "failed"
    assert task.result == "Job not found"


def test_public_error_explains_a_busy_browser_profile():
    message = main._public_error(RuntimeError("Profile already in use by another process"))
    assert "already open" in message


# --- Review answers ---


def test_submitting_answers_saves_them_and_reports_no_live_window(client, session, monkeypatch):
    async def no_live_page(job_id):
        return None, False

    monkeypatch.setattr(main, "_live_page", no_live_page)
    add_job(session)
    session.add(ApplicationAnswer(answer_id=1, job_id="1", question="Why us?", draft_answer="Draft"))
    session.commit()

    body = client.post("/automation/apply/1/answers", json=[{"answer_id": 1, "final_answer": "Mine"}]).json()

    assert body["typed_into_live_form"] is False
    assert body["learned"] == 1
    session.expire_all()
    assert session.get(ApplicationAnswer, 1).final_answer == "Mine"
    assert session.get(Job, "1").status == "Ready to Submit"
