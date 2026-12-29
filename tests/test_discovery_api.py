"""Watched companies and API scans, over HTTP in local mode. Board reads and the CV are stubbed."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from src.Agent import job_sources
from src.api import discovery
from src.api.models import Job, Task, get_or_create_profile


def designer_job(job_id, title="Product Designer", description="Figma prototyping research", company="Acme", location="Remote"):
    return job_sources.make_job("greenhouse", "Greenhouse", job_id, title, company, location, f"https://x/{job_id}", description)


@pytest.fixture
def boards(monkeypatch):
    """Every board read returns two Acme jobs unless a test says otherwise."""
    reads = []

    def fake_fetch(provider, slug, roles):
        reads.append((provider, slug, roles))
        if slug == "missing":
            raise job_sources.SourceError("No job board was found at that address.")
        return [designer_job(1), designer_job(2, title="Accountant", description="ledgers")]

    monkeypatch.setattr(job_sources, "fetch_board", fake_fetch)
    return reads


def test_sources_lists_boards_and_feeds(client):
    data = client.get("/discovery/sources").json()
    assert {"greenhouse", "workday", "personio"} <= {b["key"] for b in data["boards"]}
    assert {"remotive", "remoteok", "himalayas"} <= {f["key"] for f in data["feeds"]}


def test_add_list_and_remove_a_company(client, boards):
    added = client.post("/companies", json={"url": "https://boards.greenhouse.io/acme"})
    assert added.status_code == 201
    body = added.json()
    assert (body["provider"], body["slug"], body["name"], body["open_jobs"]) == ("greenhouse", "acme", "Acme", 2)
    assert body["provider_label"] == "Greenhouse"
    assert boards[0][2] == ["Product Designer"]  # The board is read with the profile's target roles.

    assert [c["slug"] for c in client.get("/companies").json()] == ["acme"]
    assert client.post("/companies", json={"url": "https://job-boards.greenhouse.io/acme"}).status_code == 409

    assert client.delete(f"/companies/{body['id']}").status_code == 204
    assert client.get("/companies").json() == []
    assert client.delete(f"/companies/{body['id']}").status_code == 404


@pytest.mark.parametrize("url, status, phrase", [
    ("https://www.linkedin.com/jobs/view/1", 422, "isn't a careers page"),
    ("https://boards.greenhouse.io/missing", 422, "No job board was found"),
])
def test_bad_links_are_refused_and_not_saved(client, boards, url, status, phrase):
    response = client.post("/companies", json={"url": url})
    assert response.status_code == status and phrase in response.json()["detail"]
    assert client.get("/companies").json() == []


def test_company_limit(client, boards, monkeypatch):
    monkeypatch.setattr(discovery, "MAX_COMPANIES", 1)
    assert client.post("/companies", json={"url": "https://jobs.lever.co/a"}).status_code == 201
    response = client.post("/companies", json={"url": "https://jobs.lever.co/b"})
    assert response.status_code == 422 and "up to 1" in response.json()["detail"]


def test_scan_without_a_cv_fails_with_a_reason(client):
    task = client.post("/discovery/scan").json()
    assert task["status"] == "failed" and "Upload a CV" in task["result"]


@pytest.fixture
def ready_profile(session, monkeypatch):
    profile = get_or_create_profile(session)
    profile.target_roles, profile.min_match_score, profile.cv_path = "Product Designer", 40, "cv.pdf"
    session.add(profile)
    session.commit()
    monkeypatch.setattr(type(profile), "has_cv", lambda self: bool(self.cv_path))
    monkeypatch.setattr(discovery, "cv_skills", lambda profile: ["Figma", "prototyping", "research"])
    return profile


def test_scan_scores_saves_and_records_a_task(client, session, ready_profile, boards, monkeypatch):
    seen = {}

    def fake_fetch_all(companies, search, feeds=None, cache=None):
        seen.update(companies=companies, roles=search.roles, cache=cache)
        return [designer_job(1), designer_job(2, title="Accountant", description="ledgers")], {
            "Greenhouse: acme": "2 jobs", "Remotive": "Could not reach remotive.com.",
        }

    monkeypatch.setattr(job_sources, "fetch_all", fake_fetch_all)
    client.post("/companies", json={"url": "https://boards.greenhouse.io/acme"})
    task = client.post("/discovery/scan").json()

    assert task["status"] == "completed" and task["task_type"] == "discovery"
    assert "found 2 job(s)" in task["result"] and "1 met your 40% match threshold; 1 are new" in task["result"]
    assert "Could not read: Remotive (Could not reach remotive.com)." in task["result"]
    assert seen["companies"] == [("greenhouse", "acme")] and seen["roles"] == ["Product Designer"]
    assert isinstance(seen["cache"], discovery.DbCache)

    saved = session.exec(select(Job)).all()
    assert [(job.job_id, job.source) for job in saved] == [("greenhouse-1", "Greenhouse")]
    assert session.get(Task, task["task_id"]).status == "completed"

    # A second scan finds the same job and saves nothing new.
    again = client.post("/discovery/scan").json()
    assert "0 are new" in again["result"]


def test_scan_all_users_scans_only_ready_profiles(session, ready_profile, monkeypatch):
    other = get_or_create_profile(session, "user_b")  # no CV: skipped
    assert other.cv_path == ""
    monkeypatch.setattr(job_sources, "fetch_all", lambda *a, **k: ([designer_job(7)], {"RemoteOK": "1 jobs"}))
    results = discovery.scan_all_users()
    assert list(results) == ["local"] and results["local"].startswith("completed")


def test_db_cache_round_trip_and_expiry(session):
    cache = discovery.DbCache()
    assert cache.get("k", 60) is None
    cache.put("k", "v1")
    cache.put("k", "v2")
    assert cache.get("k", 60) == "v2"
    assert cache.get("k", -1) is None  # older than the allowed age


def test_scheduled_scan_stops_in_time_and_puts_the_waiting_first(session, ready_profile, monkeypatch):
    from src.api.models import Profile, Task

    for user in ("user_b", "user_c"):
        session.add(Profile(user_id=user, cv_path=ready_profile.cv_path, cv_filename="cv.pdf", target_roles="Designer"))
    # user_b was scanned an hour ago; user_c and "local" never.
    session.add(Task(task_id="old", user_id="user_b", task_type="discovery", status="completed",
                     created_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    session.commit()
    scanned = []
    monkeypatch.setattr(discovery, "run_scan", lambda s, user: scanned.append(user) or (Task(task_id=user, user_id=user, task_type="discovery", status="completed", result="ok"), []))
    ticks = iter([0, 0, 100, 300, 300])  # start, then before each user

    results = discovery.scan_all_users(time_budget=240, clock=lambda: next(ticks))
    assert scanned[0] != "user_b" and len(scanned) == 2
    assert results["user_b"] == "skipped: out of time, first in line next run"


def test_scan_keeps_only_jobs_in_the_users_places(client, session, ready_profile, monkeypatch):
    seen = {}
    ready_profile.scan_locations = "Canada, Remote"
    ready_profile.country = "Canada"
    session.add(ready_profile)
    session.commit()

    def fake_fetch_all(companies, search, feeds=None, cache=None):
        seen["search"] = search
        return [
            designer_job(1, location="Toronto, ON"),
            designer_job(2, location="Remote"),
            designer_job(3, location="New York, NY"),
        ], {"RemoteOK": "3 jobs"}

    monkeypatch.setattr(job_sources, "fetch_all", fake_fetch_all)
    task = client.post("/discovery/scan").json()
    assert "found 2 job(s) in your locations (1 elsewhere skipped)" in task["result"]
    assert seen["search"].places == ["Canada", "Remote"] and seen["search"].home == "Canada"
    assert sorted(job.job_id for job in session.exec(select(Job)).all()) == ["greenhouse-1", "greenhouse-2"]


def test_sources_list_keyed_feeds_only_when_their_key_is_set(client, monkeypatch):
    from src.api.config import settings

    assert "Reed" not in [f["label"] for f in client.get("/discovery/sources").json()["feeds"]]
    monkeypatch.setattr(settings, "reed_api_key", "k")
    assert "Reed" in [f["label"] for f in client.get("/discovery/sources").json()["feeds"]]
