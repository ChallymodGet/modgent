"""The daily email of new matches: what it says, how it's sent, and who gets it. Resend is stubbed."""
import pytest
import requests
from sqlmodel import delete, select

from src.Agent import job_sources
from src.api import digest, discovery
from src.api.config import settings
from src.api.models import Job, Task, get_or_create_profile


def job(n, score, title="Product Designer", company="Acme", location="Remote", url=None):
    return Job(job_id=f"j{n}", title=title, company=company, location=location, url=url or f"https://x/{n}",
               description="", match_score=score)


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class Sent(list):
    """The emails sent, and `state["reply"]`: what the next send gets back."""

    def __init__(self):
        super().__init__()
        self.state = {"reply": FakeResponse(200, {"id": "1"})}


@pytest.fixture
def resend(monkeypatch):
    """Email is set up; every send is recorded and answered with `reply`."""
    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    monkeypatch.setattr(settings, "digest_from", "ModGent <jobs@example.com>")
    monkeypatch.setattr(settings, "site_url", "modgent.example.com")
    sent = Sent()
    state = sent.state

    def post(url, json, headers, timeout):
        sent.append({"url": url, "json": json, "headers": headers})
        reply = state["reply"]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(digest.requests, "post", post)
    return sent


def test_compose_lists_best_first_and_escapes():
    subject, html, text = digest.compose(
        [job(1, 50), job(2, 90, title="Lead <Designer>", company="Q&A Ltd", url='https://x/2?a=1&b="2"')],
        "https://modgent.example.com",
    )
    assert subject == "2 new job matches: Lead <Designer> at Q&A Ltd"
    assert html.index("Lead &lt;Designer&gt;") < html.index("Product Designer")
    assert "Q&amp;A Ltd" in html and 'href="https://x/2?a=1&amp;b=&quot;2&quot;"' in html
    assert "<Designer>" not in html
    assert text.splitlines()[0] == "Lead <Designer> (90% match)"
    assert "Open ModGent: https://modgent.example.com" in text


def test_compose_cuts_long_lists(monkeypatch):
    monkeypatch.setattr(digest, "MAX_LISTED", 2)
    subject, html, text = digest.compose([job(n, 40 + n) for n in range(5)])
    assert subject.startswith("5 new job matches")
    assert html.count("View job") == 2 and "…and 3 more." in text
    assert "Open ModGent" not in text  # no site link known


def test_one_job_reads_singular():
    assert digest.compose([job(1, 70)])[0] == "1 new job match: Product Designer at Acme"


def test_send_posts_to_resend(resend):
    assert digest.send("me@example.com", [job(1, 70)]) is None
    [call] = resend
    assert call["url"] == digest.RESEND_URL
    assert call["headers"] == {"Authorization": "Bearer re_test"}
    assert call["json"]["to"] == ["me@example.com"] and call["json"]["from"] == "ModGent <jobs@example.com>"
    assert "https://modgent.example.com" in call["json"]["html"]


@pytest.mark.parametrize("reply, problem", [
    (FakeResponse(403, {"message": "You can only send testing emails to your own email address."}),
     "the email service refused it (403: You can only send testing emails to your own email address)"),
    (FakeResponse(500), "the email service refused it (500)"),
    (requests.ConnectionError("down"), "could not reach the email service"),
])
def test_send_reports_failures(resend, reply, problem):
    resend.state["reply"] = reply
    assert digest.send("me@example.com", [job(1, 70)]) == problem


def test_send_needs_a_key_and_jobs(resend, monkeypatch):
    assert digest.send("me@example.com", []) == "nothing new"
    monkeypatch.setattr(settings, "resend_api_key", "")
    assert not digest.available()
    assert digest.send("me@example.com", [job(1, 70)]) == "email is not set up on this site"
    assert resend == []


@pytest.fixture
def ready_profile(session, monkeypatch):
    profile = get_or_create_profile(session)
    profile.target_roles, profile.cv_path, profile.email = "Product Designer", "cv.pdf", "me@example.com"
    session.add(profile)
    session.commit()
    monkeypatch.setattr(type(profile), "has_cv", lambda self: bool(self.cv_path))
    monkeypatch.setattr(discovery, "cv_skills", lambda profile: ["Figma", "prototyping", "research"])
    new_job = job_sources.make_job("greenhouse", "Greenhouse", 1, "Product Designer", "Acme", "Remote",
                                   "https://x/1", "Figma prototyping research")
    monkeypatch.setattr(job_sources, "fetch_all", lambda *a, **k: ([new_job], {"Greenhouse: acme": "1 jobs"}))
    return profile


def test_scheduled_scan_emails_only_who_asked(session, ready_profile, resend):
    discovery.scan_all_users()
    assert resend == []  # not ticked

    ready_profile.email_digest = True
    session.add(ready_profile)
    session.commit()
    session.exec(delete(Job))  # the same job is new again
    session.commit()

    results = discovery.scan_all_users()
    [call] = resend
    assert call["json"]["to"] == ["me@example.com"] and "Product Designer" in call["json"]["subject"]
    assert results["local"].endswith("Emailed you 1 new job(s).")
    latest = session.exec(select(Task).order_by(Task.created_at.desc())).first()
    assert latest.result.endswith("Emailed you 1 new job(s).")  # the Ledger says so too


def test_no_email_when_nothing_is_new(session, ready_profile, resend):
    ready_profile.email_digest = True
    session.add(ready_profile)
    session.commit()
    discovery.scan_all_users()
    discovery.scan_all_users()  # same job again: nothing new
    assert len(resend) == 1


def test_a_failed_email_does_not_fail_the_scan(session, ready_profile, resend):
    ready_profile.email_digest = True
    session.add(ready_profile)
    session.commit()
    resend.state["reply"] = FakeResponse(500)
    results = discovery.scan_all_users()
    assert results["local"].startswith("completed") and "No email sent: the email service refused it (500)." in results["local"]


def test_profile_toggle_round_trips(client):
    assert client.get("/profile").json()["email_digest"] is False
    assert client.put("/profile", json={"email_digest": True}).status_code == 200
    assert client.get("/profile").json()["email_digest"] is True


def test_config_says_whether_email_is_set_up(client, resend, monkeypatch):
    assert client.get("/config").json()["email_digest"] is True
    monkeypatch.setattr(settings, "resend_api_key", "")
    assert client.get("/config").json()["email_digest"] is False
