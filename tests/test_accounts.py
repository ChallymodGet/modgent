"""Accounts: the migration from the single-user database, sign-in checks, and per-user isolation."""
import subprocess
import sys
from contextlib import contextmanager
import time

import jwt
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from src.api import auth, core, storage
from src.api.config import Settings, settings
from src.api.models import (
    LOCAL_USER,
    ApplicationAnswer,
    Job,
    LearnedAnswer,
    Profile,
    Task,
    database_url,
    get_or_create_profile,
    init_db,
    save_job,
)

ISSUER = "https://clerk.example.test"
SITE = "https://modgent.example.test"

# --- The migration ---

# The schema of a database created before accounts existed (copied from a real jobs.db).
OLD_SCHEMA = [
    """CREATE TABLE jobs (job_id TEXT PRIMARY KEY, title TEXT, company TEXT, location TEXT, url TEXT,
       description TEXT, match_score INTEGER, source TEXT, status TEXT DEFAULT 'Not Reviewed',
       date_added TEXT DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE tasks (task_id VARCHAR NOT NULL, task_type VARCHAR NOT NULL, status VARCHAR NOT NULL,
       created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, result VARCHAR, job_id VARCHAR,
       progress VARCHAR, PRIMARY KEY (task_id))""",
    """CREATE TABLE answers (answer_id INTEGER NOT NULL, job_id VARCHAR NOT NULL, question VARCHAR NOT NULL,
       draft_answer VARCHAR NOT NULL, final_answer VARCHAR, is_reviewed BOOLEAN NOT NULL, choices VARCHAR,
       kind VARCHAR, PRIMARY KEY (answer_id), FOREIGN KEY(job_id) REFERENCES jobs (job_id))""",
    """CREATE TABLE learned_answers (id INTEGER NOT NULL, question_key VARCHAR NOT NULL, question VARCHAR NOT NULL,
       answer VARCHAR NOT NULL, updated_at DATETIME NOT NULL, PRIMARY KEY (id))""",
    "CREATE UNIQUE INDEX ix_learned_answers_question_key ON learned_answers (question_key)",
    """CREATE TABLE profile (id INTEGER NOT NULL, name VARCHAR NOT NULL, email VARCHAR NOT NULL,
       phone VARCHAR NOT NULL, linkedin_url VARCHAR NOT NULL, portfolio_url VARCHAR NOT NULL,
       location VARCHAR NOT NULL, country VARCHAR NOT NULL, job_search_location VARCHAR NOT NULL,
       target_roles VARCHAR NOT NULL, min_match_score INTEGER NOT NULL, recurring_answers_json VARCHAR NOT NULL,
       cv_path VARCHAR NOT NULL, cv_filename VARCHAR NOT NULL, cv_uploaded_at DATETIME, PRIMARY KEY (id))""",
    "INSERT INTO jobs (job_id, title, company, location, url, description, match_score, source) VALUES ('42', 'Designer', 'Acme', 'Remote', 'u', 'd', 80, 'LinkedIn')",
    "INSERT INTO tasks VALUES ('t1', 'discovery', 'completed', '2026-01-01', '2026-01-01', 'ok', NULL, NULL)",
    "INSERT INTO answers VALUES (1, '42', 'Why us?', 'Because', NULL, 0, NULL, NULL)",
    "INSERT INTO learned_answers VALUES (1, 'notice period', 'Notice period', 'Two weeks', '2026-01-01')",
    "INSERT INTO profile VALUES (1, 'Ada', 'ada@example.com', '', '', '', '', '', 'UK', 'Designer', 40, '{}', '', '', NULL)",
]


def test_old_single_user_database_migrates_without_losing_anything(tmp_path):
    old = sa.create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as conn:
        for statement in OLD_SCHEMA:
            conn.execute(sa.text(statement))

    init_db(old)
    init_db(old)  # runs on every start, so it must be repeatable

    with Session(old) as db:
        assert db.get(Job, "42").user_id == LOCAL_USER
        assert db.get(Task, "t1").user_id == LOCAL_USER
        assert db.get(ApplicationAnswer, 1).question == "Why us?"
        profile = db.exec(select(Profile)).one()
        assert (profile.id, profile.user_id, profile.name) == (1, LOCAL_USER, "Ada")
        assert db.exec(select(LearnedAnswer)).one().user_id == LOCAL_USER

        # Saved answers are now unique per user, not globally.
        db.add(LearnedAnswer(user_id="user_b", question_key="notice period", question="Notice period", answer="A month"))
        db.commit()
        db.add(LearnedAnswer(user_id="user_b", question_key="notice period", question="Notice period", answer="Dup"))
        with pytest.raises(sa.exc.IntegrityError):
            db.commit()
        db.rollback()
        # One profile per user.
        db.add(Profile(user_id=LOCAL_USER))
        with pytest.raises(sa.exc.IntegrityError):
            db.commit()


def test_database_url_picks_sqlite_or_postgres(monkeypatch):
    monkeypatch.setattr(settings, "database_url", "")
    assert database_url().startswith("sqlite:///")
    monkeypatch.setattr(settings, "database_url", "postgres://u:p@host/db?sslmode=require")
    assert database_url() == "postgresql+psycopg://u:p@host/db?sslmode=require"
    monkeypatch.setattr(settings, "database_url", "postgresql://u:p@host/db")
    assert database_url() == "postgresql+psycopg://u:p@host/db"


def test_hosted_mode_lists_what_is_missing():
    assert Settings(app_mode="local").hosted_config_problems() == []
    problems = Settings(app_mode="hosted", database_url="", cv_storage="local").hosted_config_problems()
    assert len(problems) == 3
    ready = Settings(app_mode="hosted", database_url="postgres://x", cv_storage="blob",
                     auth_jwks_url=f"{ISSUER}/jwks", auth_issuer=ISSUER)
    assert ready.hosted_config_problems() == []


def test_hosted_app_never_loads_browser_automation(tmp_path):
    """The hosted server must start without Playwright and without automation routes."""
    script = (
        "import sys; from src.api.main import app; "
        "paths = set(app.openapi()['paths']); "
        "assert '/automation/discovery' not in paths and '/jobs' in paths, paths; "
        "assert '/companies' in paths and '/discovery/scan' in paths, paths; "
        "assert '/extension/fill-data' in paths and '/drafts/status' in paths, paths; "
        "assert not any(m.startswith('playwright') for m in sys.modules), 'playwright imported'; "
        "print('ok')"
    )
    env = {
        "APP_MODE": "hosted",
        "DATABASE_URL": f"sqlite:///{tmp_path / 'h.db'}",
        "CV_STORAGE": "blob",
        "AUTH_JWKS_URL": f"{ISSUER}/.well-known/jwks.json",
        "AUTH_ISSUER": ISSUER,
        "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""),
        "PATH": __import__("os").environ.get("PATH", ""),
    }
    result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


# --- Sign-in ---


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def hosted(monkeypatch, signing_key, session, tmp_path):
    """Hosted mode against the test database, with a fake JWKS and an in-memory CV store."""
    monkeypatch.setattr(settings, "app_mode", "hosted")
    monkeypatch.setattr(settings, "auth_issuer", ISSUER)
    monkeypatch.setattr(settings, "auth_jwks_url", f"{ISSUER}/.well-known/jwks.json")
    monkeypatch.setattr(settings, "auth_authorized_parties", [SITE])
    monkeypatch.setattr(settings, "auth_publishable_key", "pk_test_123")

    class FakeJwks:
        def get_signing_key_from_jwt(self, token):
            return type("Key", (), {"key": signing_key.public_key()})()

    monkeypatch.setattr(auth, "_jwks_client", lambda: FakeJwks())

    class MemoryStore:
        def __init__(self):
            self.files = {}

        def save(self, user_id, data):
            ref = f"cv/{user_id}/{len(self.files)}.pdf"
            self.files[ref] = data
            return ref

        def delete(self, ref):
            self.files.pop(ref, None)

        def exists(self, ref):
            return ref in self.files

        @contextmanager
        def local_path(self, ref):
            path = tmp_path / "cv-copy.pdf"
            path.write_bytes(self.files[ref])
            yield path

    store = MemoryStore()
    from src.api import account as account_routes, drafts as draft_routes, extension as extension_routes

    monkeypatch.setattr(account_routes, "cv_store", lambda: store)
    monkeypatch.setattr(extension_routes, "cv_store", lambda: store)
    monkeypatch.setattr(draft_routes, "cv_store", lambda: store)
    monkeypatch.setattr(core, "cv_store", lambda: store)
    monkeypatch.setattr(storage, "cv_store", lambda: store)
    import src.api.models as models
    monkeypatch.setattr(models, "cv_store", lambda: store)

    # Hosted mode has the core and API-discovery routes, never the automation ones.
    from fastapi import FastAPI

    from src.api import account, discovery, drafts, extension

    hosted_app = FastAPI()
    hosted_app.include_router(account.router)
    hosted_app.include_router(core.router)
    hosted_app.include_router(discovery.router)
    hosted_app.include_router(extension.router)
    hosted_app.include_router(drafts.router)
    with TestClient(hosted_app) as client:
        client.store = store
        yield client


def token_for(key, sub="user_a", **overrides):
    now = int(time.time())
    claims = {"sub": sub, "iss": ISSUER, "iat": now, "exp": now + 300, "azp": SITE, **overrides}
    return jwt.encode(claims, key, algorithm="RS256")


def as_user(key, sub="user_a", **overrides):
    return {"Authorization": f"Bearer {token_for(key, sub, **overrides)}"}


def test_hosted_config_exposes_mode_and_publishable_key(hosted):
    assert hosted.get("/config").json() == {
        "mode": "hosted",
        "automation": False,
        "auth": {"publishable_key": "pk_test_123"},
        "privacy_contact": "",
        "email_digest": False,
    }


def test_local_mode_needs_no_sign_in(client):
    assert client.get("/profile").status_code == 200
    assert client.get("/config").json()["automation"] is True


@pytest.mark.parametrize("path", ["/jobs", "/profile", "/automation/tasks", "/learned-answers"])
def test_hosted_requests_without_a_token_are_refused(hosted, path):
    response = hosted.get(path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": int(time.time()) - 600},  # expired
        {"iss": "https://someone-else.test"},  # another issuer
        {"azp": "https://evil.example"},  # issued for another site
        {"sub": LOCAL_USER},  # reserved for the single-user install
    ],
    ids=["expired", "wrong-issuer", "wrong-site", "reserved-user"],
)
def test_bad_tokens_are_refused(hosted, signing_key, overrides):
    assert hosted.get("/profile", headers=as_user(signing_key, **overrides)).status_code == 401


def test_tokens_signed_by_another_key_are_refused(hosted):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert hosted.get("/profile", headers=as_user(other)).status_code == 401


def test_hosted_profiles_are_per_user_and_not_seeded_with_the_operators_details(hosted, signing_key, monkeypatch):
    monkeypatch.setattr(settings, "name", "Site Owner")
    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")

    assert hosted.get("/profile", headers=a).json()["name"] == ""
    hosted.put("/profile", headers=a, json={"name": "Ada"})

    assert hosted.get("/profile", headers=a).json()["name"] == "Ada"
    assert hosted.get("/profile", headers=b).json()["name"] == ""


def test_users_cannot_see_or_change_each_others_data(hosted, signing_key, session):
    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")
    save_job({"job_id": "99", "title": "Designer", "company": "Acme", "location": "Remote",
              "url": "u", "description": "d"}, 80, user_id="user_a")
    session.add(Task(task_id="ta", user_id="user_a", task_type="discovery", status="completed"))
    session.add(LearnedAnswer(id=7, user_id="user_a", question_key="q", question="Q", answer="secret"))
    session.commit()

    job_id = hosted.get("/jobs", headers=a).json()[0]["job_id"]
    assert job_id == "user_a:99"

    assert hosted.get("/jobs", headers=b).json() == []
    assert hosted.get(f"/jobs/{job_id}", headers=b).status_code == 404
    assert hosted.patch(f"/jobs/{job_id}", headers=b, params={"status": "Applied"}).status_code == 404
    assert hosted.get(f"/automation/apply/{job_id}/questions", headers=b).status_code == 404
    assert hosted.get("/automation/tasks", headers=b).json() == []
    assert hosted.get("/automation/tasks/ta", headers=b).status_code == 404
    assert hosted.get("/learned-answers", headers=b).json() == []
    assert hosted.delete("/learned-answers/7", headers=b).status_code == 404

    # The owner still can.
    assert hosted.patch(f"/jobs/{job_id}", headers=a, params={"status": "Applied"}).json()["status"] == "Applied"
    assert hosted.delete("/learned-answers/7", headers=a).status_code == 200


def test_two_users_can_save_the_same_posting(session):
    posting = {"job_id": "123", "title": "T", "company": "C", "location": "L", "url": "u", "description": "d"}
    assert save_job(posting, 70, user_id="user_a")
    assert save_job(posting, 70, user_id="user_b")
    assert save_job(posting, 70, user_id="user_a") is None  # already saved for this user
    assert {job.job_id for job in session.exec(select(Job)).all()} == {"user_a:123", "user_b:123"}


# --- CVs ---

PDF = b"%PDF-1.4 test"


def test_cv_upload_is_stored_per_user_and_replaces_the_old_file(hosted, signing_key):
    a = as_user(signing_key, "user_a")
    first = hosted.post("/profile/cv", headers=a, files={"file": ("cv.pdf", PDF, "application/pdf")})
    assert first.status_code == 200 and first.json()["has_cv"] is True
    hosted.post("/profile/cv", headers=a, files={"file": ("cv2.pdf", PDF, "application/pdf")})

    assert list(hosted.store.files) == ["cv/user_a/1.pdf"]  # the first file was deleted
    assert hosted.get("/profile", headers=as_user(signing_key, "user_b")).json()["has_cv"] is False


@pytest.mark.parametrize(
    "name, body, status",
    [("cv.pdf", b"not a pdf", 400), ("cv.pdf", b"%PDF" + b"x" * (5 * 1024 * 1024), 413)],
    ids=["not-a-pdf", "too-large"],
)
def test_cv_upload_checks_content_and_size(hosted, signing_key, name, body, status):
    response = hosted.post("/profile/cv", headers=as_user(signing_key), files={"file": (name, body, "application/pdf")})
    assert response.status_code == status


def test_local_cv_store_round_trip(tmp_path):
    store = storage.LocalCvStore(str(tmp_path / "cv"))
    ref = store.save("anyone", PDF)
    assert store.exists(ref)
    with store.local_path(ref) as path:
        assert path.read_bytes() == PDF
    store.delete(ref)
    store.delete(ref)  # missing files are fine
    assert not store.exists(ref)


def test_blob_cv_store_keeps_files_private_and_under_the_user(monkeypatch):
    import vercel.blob.sync as blob

    calls = {}

    def fake_put(pathname, body, *, access, content_type=None, **_):
        calls["put"] = (pathname, access, content_type)
        return type("Put", (), {"pathname": pathname})()

    monkeypatch.setattr(blob, "put_blob", fake_put)
    monkeypatch.setattr(blob, "delete_blob", lambda ref: calls.setdefault("delete", ref))

    store = storage.BlobCvStore()
    ref = store.save("user_a", PDF)
    store.delete(ref)

    pathname, access, content_type = calls["put"]
    assert pathname.startswith("cv/user_a/") and pathname.endswith(".pdf")
    assert (access, content_type) == ("private", "application/pdf")
    assert calls["delete"] == ref


def test_local_user_profile_is_still_seeded_from_settings(session, monkeypatch):
    monkeypatch.setattr(settings, "name", "Ada From Env")
    assert get_or_create_profile(session).name == "Ada From Env"


def test_users_only_see_and_remove_their_own_companies(hosted, signing_key, monkeypatch):
    from src.Agent import job_sources

    monkeypatch.setattr(job_sources, "fetch_board", lambda provider, slug, roles: [])
    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")

    added = hosted.post("/companies", json={"url": "https://jobs.lever.co/acme"}, headers=a)
    assert added.status_code == 201
    # user_b can follow the same company separately, and sees only their own list.
    assert hosted.post("/companies", json={"url": "https://jobs.lever.co/acme"}, headers=b).status_code == 201
    assert len(hosted.get("/companies", headers=a).json()) == 1
    assert hosted.delete(f"/companies/{added.json()['id']}", headers=b).status_code == 404
    assert hosted.get("/companies").status_code == 401
    assert hosted.post("/discovery/scan").status_code == 401


# --- Browser extension keys ---


def test_extension_key_opens_only_the_extension_routes(hosted, signing_key):
    a = as_user(signing_key, "user_a")
    assert hosted.get("/extension/token", headers=a).json() == {"connected": False, "created_at": None, "last_used_at": None}
    hosted.put("/profile", json={"name": "Ada Lovelace"}, headers=a)

    token = hosted.post("/extension/token", headers=a).json()["token"]
    assert token.startswith("mgx_")
    key = {"Authorization": f"Bearer {token}"}

    data = hosted.get("/extension/fill-data", headers=key).json()
    assert data["contact"]["name"] == "Ada Lovelace" and data["has_cv"] is False
    assert hosted.get("/extension/cv", headers=key).status_code == 404
    status = hosted.get("/extension/token", headers=a).json()
    assert status["connected"] is True and status["last_used_at"]

    # The key is not a session: no jobs, no profile edits, no new keys.
    for method, path in (("GET", "/jobs"), ("GET", "/profile"), ("PUT", "/profile"), ("POST", "/extension/token"), ("POST", "/discovery/scan")):
        assert hosted.request(method, path, headers=key, json={}).status_code == 401, path
    # And a session is not a key.
    assert hosted.get("/extension/fill-data", headers=a).status_code == 401
    assert hosted.get("/extension/fill-data").status_code == 401
    assert hosted.get("/extension/fill-data", headers={"Authorization": "Bearer mgx_guess"}).status_code == 401


def test_extension_keys_are_replaced_and_revoked(hosted, signing_key):
    a = as_user(signing_key, "user_a")
    first = {"Authorization": f"Bearer {hosted.post('/extension/token', headers=a).json()['token']}"}
    second = {"Authorization": f"Bearer {hosted.post('/extension/token', headers=a).json()['token']}"}
    assert hosted.get("/extension/fill-data", headers=first).status_code == 401
    assert hosted.get("/extension/fill-data", headers=second).status_code == 200

    assert hosted.delete("/extension/token", headers=a).status_code == 204
    assert hosted.get("/extension/fill-data", headers=second).status_code == 401
    assert hosted.get("/extension/token", headers=a).json()["connected"] is False


def test_extension_saves_answers_for_its_own_user(hosted, signing_key, session):
    from src.api.models import ExtensionToken, LearnedAnswer

    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")
    key_b = {"Authorization": f"Bearer {hosted.post('/extension/token', headers=b).json()['token']}"}
    saved = hosted.post("/extension/learned-answers", headers=key_b, json={"items": [
        {"question": "What is your notice period?", "answer": "One month"},
        {"question": "Gender", "answer": "Prefer not to say"},  # protected: never stored
        {"question": "Empty", "answer": "  "},
    ]}).json()
    assert saved == {"saved": 1}

    rows = session.exec(select(LearnedAnswer)).all()
    assert [(row.user_id, row.question_key, row.answer) for row in rows] == [("user_b", "what is your notice period?", "One month")]
    assert hosted.get("/learned-answers", headers=a).json() == []
    assert hosted.get("/extension/fill-data", headers=key_b).json()["learned"] == {"what is your notice period?": "One month"}
    # Only a hash of the key is stored.
    stored = session.exec(select(ExtensionToken)).one()
    assert len(stored.token_hash) == 64 and not stored.token_hash.startswith("mgx_")


def test_extension_can_fetch_the_cv(hosted, signing_key):
    a = as_user(signing_key, "user_a")
    hosted.post("/profile/cv", headers=a, files={"file": ("cv.pdf", PDF, "application/pdf")})
    key = {"Authorization": f"Bearer {hosted.post('/extension/token', headers=a).json()['token']}"}
    response = hosted.get("/extension/cv", headers=key)
    assert response.status_code == 200 and response.content == PDF
    assert response.headers["content-type"] == "application/pdf"


# --- AI drafts ---


def test_hosted_drafts_are_off_until_a_budget_is_set(hosted, signing_key, session):
    a = as_user(signing_key, "user_a")
    status = hosted.get("/drafts/status", headers=a).json()
    assert status["enabled"] is False and status["provider"] == "gateway" and "switched off" in status["reason"]
    assert hosted.get("/drafts/status").status_code == 401


def test_hosted_drafts_only_for_your_own_jobs(hosted, signing_key, session, monkeypatch):
    from src.api import drafts

    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 5.0)
    monkeypatch.setattr(settings, "ai_gateway_api_key", "test-key")
    monkeypatch.setattr(drafts, "call_gateway", lambda *args: ("Drafted.", 100, 50))
    monkeypatch.setattr(drafts, "_cv_text", lambda session, user: "A CV.")
    session.add(Job(job_id="b-1", user_id="user_b", title="Designer", company="Acme", location="Remote",
                    url="https://example.com", description="", match_score=80, source="Job APIs", status="Not Reviewed"))
    session.commit()

    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")
    assert hosted.post("/drafts/answer", headers=a, json={"job_id": "b-1", "question": "Why us?"}).status_code == 404
    reply = hosted.post("/drafts/answer", headers=b, json={"job_id": "b-1", "question": "Why us?"}).json()
    assert reply["text"] == "Drafted." and reply["status"]["used_today"] == 1 and reply["status"]["daily_limit"] == 10
    # The extension key is not a session, so it can't spend the AI budget.
    key = {"Authorization": f"Bearer {hosted.post('/extension/token', headers=b).json()['token']}"}
    assert hosted.post("/drafts/answer", headers=key, json={"job_id": "b-1", "question": "Why us?"}).status_code == 401


# --- Your data: export and delete ---


def test_export_holds_only_your_data(hosted, signing_key, session):
    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")
    hosted.put("/profile", json={"name": "Ada"}, headers=a)
    hosted.put("/profile", json={"name": "Bob"}, headers=b)
    session.add(Job(job_id="a-1", user_id="user_a", title="Designer", company="Acme", location="Remote",
                    url="https://example.com", description="", match_score=80, source="Job APIs", status="Not Reviewed"))
    session.add(ApplicationAnswer(job_id="a-1", question="Why us?", draft_answer="Because"))
    session.commit()

    response = hosted.get("/account/export", headers=b)
    assert response.headers["content-disposition"] == 'attachment; filename="modgent-data.json"'
    data = response.json()
    assert data["profile"]["name"] == "Bob" and data["jobs"] == [] and data["application_answers"] == []

    data = hosted.get("/account/export", headers=a).json()
    assert data["profile"]["name"] == "Ada"
    assert [job["job_id"] for job in data["jobs"]] == ["a-1"]
    assert [row["question"] for row in data["application_answers"]] == ["Why us?"]
    assert "cv_path" not in data["profile"]


def test_delete_removes_everything_you_stored(hosted, signing_key, session):
    from src.api.models import AiUsage, ExtensionToken, Profile, RateEvent, Task, WatchedCompany

    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")
    hosted.post("/profile/cv", headers=a, files={"file": ("cv.pdf", PDF, "application/pdf")})
    hosted.post("/profile/cv", headers=b, files={"file": ("cv.pdf", PDF, "application/pdf")})
    hosted.post("/extension/token", headers=a)
    session.add(Job(job_id="a-1", user_id="user_a", title="Designer", company="Acme", location="Remote",
                    url="https://example.com", description="", match_score=80, source="Job APIs", status="Not Reviewed"))
    session.add(Task(task_id="t1", user_id="user_a", task_type="apply", status="completed", job_id="a-1"))
    session.add(ApplicationAnswer(job_id="a-1", question="Why us?", draft_answer="Because"))
    session.add(LearnedAnswer(user_id="user_a", question_key="notice", question="Notice?", answer="1 month"))
    session.add(WatchedCompany(user_id="user_a", provider="greenhouse", slug="acme", name="Acme"))
    session.add(AiUsage(user_id="user_a", kind="answer", cost_usd=0.01))
    session.commit()

    assert hosted.request("DELETE", "/account", headers=a, json={"confirm": "yes"}).status_code == 400
    assert hosted.request("DELETE", "/account", headers=a, json={"confirm": "DELETE"}).status_code == 204

    for model in (Job, Task, LearnedAnswer, WatchedCompany, ExtensionToken, RateEvent, Profile):
        assert session.exec(select(model).where(model.user_id == "user_a")).all() == [], model.__name__
    assert session.exec(select(ApplicationAnswer)).all() == []
    # The spend still counts toward the site's budget, but no longer names the user.
    assert [(row.user_id, row.cost_usd) for row in session.exec(select(AiUsage)).all()] == [("deleted", 0.01)]
    # Only user_a's CV file is gone.
    assert list(hosted.store.files) == ["cv/user_b/1.pdf"]
    assert hosted.get("/profile", headers=b).json()["cv_filename"] == "cv.pdf"
    # Signing in again starts empty.
    assert hosted.get("/profile", headers=a).json()["cv_filename"] == ""


# --- Rate limits ---


def test_rate_limits_are_per_user_and_say_when_to_retry(hosted, signing_key, session, monkeypatch):
    from src.api import limits

    monkeypatch.setattr(limits, "EXTENSION_TOKEN", limits.Limit("extension_token", 2, 3600, "extension connections"))
    a, b = as_user(signing_key, "user_a"), as_user(signing_key, "user_b")
    assert hosted.post("/extension/token", headers=a).status_code == 201
    assert hosted.post("/extension/token", headers=a).status_code == 201
    refused = hosted.post("/extension/token", headers=a)
    assert refused.status_code == 429
    assert refused.json()["detail"] == "Too many extension connections for now. Try again in 60 minutes."
    assert 3500 < int(refused.headers["retry-after"]) <= 3600
    assert hosted.post("/extension/token", headers=b).status_code == 201


def test_rate_limit_window_moves_on(session, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from fastapi import HTTPException

    from src.api import limits
    from src.api.models import RateEvent

    monkeypatch.setattr(settings, "app_mode", "hosted")
    scan = limits.Limit("scan", 1, 600, "scans")
    limits.check(session, "user_a", scan)
    with pytest.raises(HTTPException):
        limits.check(session, "user_a", scan)
    # An hour-old use is outside the 10-minute window; a two-day-old one is pruned.
    for row in session.exec(select(RateEvent)).all():
        row.created_at = datetime.now(timezone.utc) - timedelta(hours=1)
    session.add(RateEvent(user_id="user_a", action="scan", created_at=datetime.now(timezone.utc) - timedelta(days=2)))
    session.commit()
    limits.check(session, "user_a", scan)
    assert len(session.exec(select(RateEvent)).all()) == 2


def test_cv_must_fit_under_the_hosting_request_limit(hosted, signing_key):
    a = as_user(signing_key, "user_a")
    too_big = b"%PDF" + b"0" * (4 * 1024 * 1024)
    response = hosted.post("/profile/cv", headers=a, files={"file": ("cv.pdf", too_big, "application/pdf")})
    assert response.status_code == 413 and "4 MB" in response.json()["detail"]


def test_profile_fields_are_bounded(hosted, signing_key):
    a = as_user(signing_key, "user_a")
    assert hosted.put("/profile", headers=a, json={"name": "x" * 201}).status_code == 422
    assert hosted.put("/profile", headers=a, json={"min_match_score": 101}).status_code == 422
    many = {f"q{i}": "a" for i in range(31)}
    assert hosted.put("/profile", headers=a, json={"recurring_answers": many}).status_code == 422
    assert hosted.put("/profile", headers=a, json={"name": "Ada Lovelace", "min_match_score": 60}).status_code == 200
