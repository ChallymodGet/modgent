"""The admin panel: who may open it, what it counts, and the events that feed it."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import select

from src.api import admin, discovery, events
from src.api.auth import current_user
from src.api.config import settings
from src.api.models import Event, ExtensionToken, Job, Profile, Task, get_or_create_profile


def _hosted_app(monkeypatch, user: str) -> TestClient:
    monkeypatch.setattr(settings, "app_mode", "hosted")
    monkeypatch.setattr(settings, "admin_user_ids", "user_admin, user_other_admin")
    monkeypatch.setattr(settings, "clerk_secret_key", "")
    app = FastAPI()
    app.include_router(admin.router)
    app.dependency_overrides[current_user] = lambda: user
    return TestClient(app)


@pytest.mark.parametrize("path", ["/admin/stats", "/admin/users", "/admin/health"])
def test_admin_routes_are_a_404_for_everyone_else(monkeypatch, session, path):
    client = _hosted_app(monkeypatch, "user_someone")
    assert client.get(path).status_code == 404
    assert client.get("/admin/me").json() == {"admin": False}


def test_listed_admins_can_open_the_panel(monkeypatch, session):
    client = _hosted_app(monkeypatch, "user_other_admin")
    assert client.get("/admin/me").json() == {"admin": True}
    assert client.get("/admin/stats").status_code == 200
    assert client.get("/admin/users").status_code == 200


def test_local_user_is_always_admin(client):
    assert client.get("/admin/me").json() == {"admin": True}


def _seed(session):
    now = datetime.now(timezone.utc)
    for user, cv in (("user_a", "cv/a.pdf"), ("user_b", "")):
        profile = get_or_create_profile(session, user)
        profile.cv_path, profile.target_roles = cv, "Designer"
        session.add(profile)
    session.add(Job(job_id="j1", user_id="user_a", title="t", company="c", location="l", url="u", description="d", match_score=80, source="s", status="Applied"))
    session.add(Job(job_id="j2", user_id="user_a", title="t", company="c", location="l", url="u", description="d", match_score=60, source="s"))
    session.add(Task(task_id="t1", user_id="user_a", task_type="discovery", status="completed"))
    session.add(Task(task_id="t2", user_id="user_b", task_type="discovery", status="failed"))
    session.add(ExtensionToken(user_id="user_a", token_hash="h"))
    events.record(session, "user_a", events.VISIT)
    events.record(session, "user_b", events.VISIT)
    events.record(session, "user_a", events.EXTENSION_FILL, detail="jobs.lever.co", ok=True, count=12)
    events.record(session, "user_a", events.EXTENSION_FILL, detail="jobs.lever.co", ok=False, count=8)
    events.record_sources(session, "user_a", {"Remotive": "14 jobs", "Adzuna": "api.adzuna.com refused the API key."})
    # An old visit, outside every window.
    session.add(Event(user_id="user_c", kind=events.VISIT, created_at=now - timedelta(days=90)))
    session.commit()


def test_stats_count_people_usage_and_sources(client, session):
    _seed(session)
    body = client.get("/admin/stats", params={"days": 7}).json()
    totals = body["totals"]

    # Local mode has no Clerk, so accounts are the profiles (the local one included).
    assert totals["accounts_source"] == "profiles"
    assert totals["profiles"] == totals["accounts"]
    assert totals["ready"] == 1
    assert totals["active_7d"] == 2 and totals["active_30d"] == 2
    assert totals["extension_connected"] == 1 and totals["extension_active_7d"] == 1
    assert totals["fills"] == 2
    assert (totals["scans"], totals["scans_failed"]) == (2, 1)
    assert (totals["jobs_found"], totals["jobs_applied"]) == (2, 1)

    assert len(body["daily"]) == 7
    today = body["daily"][-1]
    assert (today["active"], today["scans"], today["scans_failed"], today["fills"], today["jobs"]) == (2, 2, 1, 2, 2)

    assert body["sites"] == [{"site": "jobs.lever.co", "fills": 2, "users": 1, "complete_pct": 50}]
    funnel = {row["label"]: row["count"] for row in body["funnel"]}
    assert funnel["Ran a scan"] == 2 and funnel["Marked a job applied"] == 1
    statuses = {row["label"]: row["count"] for row in body["job_statuses"]}
    assert statuses["Applied"] == 1 and statuses["Not Reviewed"] == 1

    # Worst source first, with its last reason.
    adzuna, remotive = body["sources"]
    assert (adzuna["name"], adzuna["success_pct"], adzuna["last_error"]) == ("Adzuna", 0, "api.adzuna.com refused the API key")
    assert (remotive["name"], remotive["jobs"], remotive["success_pct"]) == ("Remotive", 14, 100)


def test_users_list_counts_without_content(client, session):
    _seed(session)
    rows = {row["user_id"]: row for row in client.get("/admin/users").json()["users"]}
    a = rows["user_a"]
    assert (a["jobs"], a["applied"], a["scans"], a["fills"], a["extension"], a["has_cv"]) == (2, 1, 1, 2, True, True)
    assert rows["user_b"]["has_cv"] is False
    assert "cv_path" not in a and "recurring_answers" not in a


def test_health_lists_every_check(client, session):
    body = client.get("/admin/health").json()
    names = [check["name"] for check in body["checks"]]
    assert names[0] == "Database" and body["checks"][0]["state"] == "ok"
    assert {"CV storage", "Daily email", "AI drafts", "Daily scan", "Job sources (24 h)"} <= set(names)
    assert all(check["state"] in {"ok", "warn", "fail", "off"} for check in body["checks"])


def test_clerk_accounts_are_read_and_a_refused_key_is_not_echoed(monkeypatch):
    monkeypatch.setattr(settings, "clerk_secret_key", "sk_secret_value")
    admin._clerk_cache.clear()

    class Reply:
        def __init__(self, status, body):
            self.status_code, self._body = status, body

        def json(self):
            return self._body

    calls = []

    def fake_get(url, params, headers, timeout):
        calls.append(headers["Authorization"])
        return Reply(200, [{
            "id": "user_1", "first_name": "Ada", "last_name": "L", "created_at": 1_767_225_600_000,
            "last_active_at": None, "last_sign_in_at": 1_767_312_000_000, "primary_email_address_id": "e2",
            "email_addresses": [{"id": "e1", "email_address": "old@example.com"}, {"id": "e2", "email_address": "ada@example.com"}],
        }])

    monkeypatch.setattr(admin.requests, "get", fake_get)
    users, problem = admin.clerk_users()
    assert problem == "" and calls == ["Bearer sk_secret_value"]
    assert (users[0].email, users[0].name, users[0].created_at.year) == ("ada@example.com", "Ada L", 2026)
    admin.clerk_users()
    assert len(calls) == 1  # cached

    admin._clerk_cache.clear()
    monkeypatch.setattr(admin.requests, "get", lambda *a, **k: Reply(401, {}))
    users, problem = admin.clerk_users()
    assert users is None and "refused" in problem and "sk_secret_value" not in problem


def test_extension_reports_a_fill_by_host_only(client, session):
    assert client.post("/extension/activity", json={"site": "www.Jobs.Lever.co", "filled": 9, "needs_you": 0}).status_code == 204
    row = session.exec(select(Event).where(Event.kind == events.EXTENSION_FILL)).one()
    assert (row.detail, row.count, row.ok) == ("jobs.lever.co", 9, True)
    assert client.post("/extension/activity", json={"site": "https://x.com/apply?id=1", "filled": 1, "needs_you": 0}).status_code == 422


def test_opening_the_app_counts_one_visit_a_day(client, session):
    # The app loads the job list on every open; the profile only in The Lab.
    assert client.get("/jobs").status_code == 200
    client.get("/jobs")
    client.get("/profile")
    assert len(session.exec(select(Event).where(Event.kind == events.VISIT)).all()) == 1


def test_daily_run_is_recorded_and_old_events_pruned(session, monkeypatch):
    session.add(Event(user_id="user_a", kind=events.VISIT, created_at=datetime.now(timezone.utc) - timedelta(days=400)))
    session.commit()
    discovery.scan_all_users()
    kinds = [row.kind for row in session.exec(select(Event)).all()]
    assert kinds == [events.DAILY_RUN]
    assert session.exec(select(Profile)).all() == []
