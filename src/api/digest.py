"""
The daily email of new matches. After the scheduled scan, each user who asked
for it gets the jobs that scan newly saved, best match first, at their profile
email. Sent through Resend's HTTPS API; off until RESEND_API_KEY is set.

Only the scheduled scan emails. A scan the user starts shows its results on
the page, so it doesn't need an email too.
"""
from html import escape
from typing import List, Optional, Sequence, Tuple

import requests

from src.api.config import settings
from src.api.models import Job, Profile

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT = 15
# Longer lists are cut here; the rest are waiting in the app.
MAX_LISTED = 25


def available() -> bool:
    """Whether this site can send the email at all."""
    return bool(settings.resend_api_key and settings.digest_from)


def wants_digest(profile: Profile) -> bool:
    return profile.email_digest and "@" in profile.email


def compose(jobs: Sequence[Job], site_url: str = "") -> Tuple[str, str, str]:
    """The subject, HTML body and plain-text body for a list of new jobs."""
    ranked = sorted(jobs, key=lambda job: job.match_score, reverse=True)
    listed, rest = ranked[:MAX_LISTED], len(ranked) - MAX_LISTED
    count = len(ranked)
    subject = f"{count} new job match{'es' if count != 1 else ''}"
    if ranked:
        subject += f": {ranked[0].title} at {ranked[0].company}"

    def where(job: Job) -> str:
        return f"{job.company} · {job.location}" if job.location else job.company

    text_lines = [f"{job.title} ({job.match_score}% match)\n{where(job)}\n{job.url}" for job in listed]
    html_items = [
        f'<li style="margin:0 0 14px"><a href="{escape(job.url, quote=True)}" style="color:#7C3AED;font-weight:600">'
        f"{escape(job.title)}</a> <span style=\"color:#666\">{job.match_score}% match</span><br>"
        f'<span style="color:#444">{escape(where(job))}</span></li>'
        for job in listed
    ]
    more = f"…and {rest} more." if rest > 0 else ""
    footer = "You get this email because you ticked Email Me New Matches in your Profile. Untick it there to stop."
    open_app = f"Open ModGent: {site_url}" if site_url else ""

    text = "\n\n".join(line for line in [*text_lines, more, open_app, footer] if line)
    html = (
        '<div style="font-family:Inter,Arial,sans-serif;font-size:14px;line-height:1.5;color:#111">'
        f"<p>The daily scan found {count} new job{'s' if count != 1 else ''} that meet your match score.</p>"
        f'<ul style="padding-left:18px">{"".join(html_items)}</ul>'
        + (f"<p>{escape(more)}</p>" if more else "")
        + (f'<p><a href="{escape(site_url, quote=True)}" style="color:#7C3AED">Open ModGent</a></p>' if site_url else "")
        + f'<p style="color:#888;font-size:12px">{escape(footer)}</p></div>'
    )
    return subject, html, text


def site_url() -> str:
    url = settings.site_url.strip().rstrip("/")
    if url and not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    return url


def send(to: str, jobs: Sequence[Job]) -> Optional[str]:
    """Emails the jobs to `to`. Returns None when sent, or a short reason it wasn't."""
    if not jobs:
        return "nothing new"
    if not available():
        return "email is not set up on this site"
    subject, html, text = compose(jobs, site_url())
    try:
        response = requests.post(
            RESEND_URL,
            json={"from": settings.digest_from, "to": [to], "subject": subject, "html": html, "text": text},
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            timeout=TIMEOUT,
        )
    except requests.RequestException:
        return "could not reach the email service"
    if response.status_code >= 400:
        try:
            reason = str(response.json().get("message", ""))[:200].rstrip(".")
        except ValueError:
            reason = ""
        return f"the email service refused it ({response.status_code}{': ' + reason if reason else ''})"
    return None


def describe(jobs: List[Job], problem: Optional[str]) -> str:
    """How the email went, for the scan's log line."""
    if problem is None:
        return f"Emailed you {len(jobs)} new job(s)."
    return f"No email sent: {problem}."
