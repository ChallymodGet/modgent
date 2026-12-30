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


# Brand colours (frontend/src/styles/globals.css) and a font stack mail apps can show.
ACCENT, ACCENT_DARK, ACCENT_TINT = "#7C3AED", "#6D28D9", "#EDE9FE"
INK, SLATE, MUTED, LINE, PAGE = "#0F172A", "#475569", "#94A3B8", "#E2E8F0", "#F1F5F9"
FONT = "Inter,'Segoe UI',Helvetica,Arial,sans-serif"
FOOTER = "You get this email because you ticked Email me new matches in The Lab. Untick it there to stop."
# What ModGent does, under the jobs. The images are rendered by scripts/make_email_images.py.
STEPS = (
    ("discover", "Discover", "Every morning ModGent reads your job sources and scores each job against your CV."),
    ("apply", "Apply", "It fills in applications and drafts answers. You check them and click Submit."),
    ("grow", "Grow", "It remembers your answers and keeps every application in the Ledger."),
)


def _where(job: Job) -> str:
    return f"{job.company} · {job.location}" if job.location else job.company


def _job_card(job: Job) -> str:
    url, score = escape(job.url, quote=True), max(0, min(100, job.match_score))
    return f"""
<tr><td style="padding:0 32px 12px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="border:1px solid {LINE};border-radius:12px;border-collapse:separate">
    <tr><td style="padding:16px 18px">
      <a href="{url}" style="font-size:16px;line-height:22px;font-weight:600;color:{INK};text-decoration:none">{escape(job.title)}</a>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:4px">
        <tr>
          <td style="font-size:13px;line-height:18px;color:{SLATE}">{escape(_where(job))}</td>
          <td align="right" style="font-size:13px;line-height:18px;white-space:nowrap;padding-left:12px">
            <a href="{url}" style="color:{ACCENT};font-weight:600;text-decoration:none">View job &rarr;</a></td>
        </tr>
      </table>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:12px">
        <tr>
          <td style="padding-right:12px">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                   style="background:{ACCENT_TINT};border-radius:99px"><tr>
              <td width="{max(score, 3)}%" style="background:{ACCENT};height:6px;border-radius:99px;font-size:0;line-height:0">&nbsp;</td>
              <td style="font-size:0;line-height:0">&nbsp;</td>
            </tr></table>
          </td>
          <td width="90" align="right" style="font-size:12px;line-height:16px;font-weight:600;color:{ACCENT_DARK};white-space:nowrap">{score}% match</td>
        </tr>
      </table>
    </td></tr>
  </table>
</td></tr>"""


def _steps(site_url: str) -> str:
    cells = []
    for image, title, text in STEPS:
        icon = (f'<img src="{escape(site_url, quote=True)}/email/{image}.png" width="40" height="40" alt="" '
                f'style="display:block;border:0;margin:0 auto 10px">') if site_url else ""
        cells.append(f"""
<td width="33%" valign="top" align="center" style="padding:0 8px">
  {icon}<div style="font-size:14px;line-height:20px;font-weight:600;color:{INK}">{title}</div>
  <div style="font-size:12px;line-height:18px;color:{SLATE};margin-top:4px">{text}</div>
</td>""")
    return f"""
<tr><td style="padding:28px 24px 32px;border-top:1px solid {LINE}">
  <div style="text-align:center;font-size:11px;line-height:16px;letter-spacing:2px;font-weight:600;color:{MUTED};margin-bottom:18px">HOW MODGENT WORKS</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{"".join(cells)}</tr></table>
</td></tr>"""


def compose(jobs: Sequence[Job], site_url: str = "") -> Tuple[str, str, str]:
    """The subject, HTML body and plain-text body for a list of new jobs."""
    ranked = sorted(jobs, key=lambda job: job.match_score, reverse=True)
    listed, rest = ranked[:MAX_LISTED], len(ranked) - MAX_LISTED
    count = len(ranked)
    plural = "s" if count != 1 else ""
    subject = f"{count} new job match{'es' if count != 1 else ''}"
    if ranked:
        subject += f": {ranked[0].title} at {ranked[0].company}"

    text_lines = [f"{job.title} ({job.match_score}% match)\n{_where(job)}\n{job.url}" for job in listed]
    more = f"…and {rest} more." if rest > 0 else ""
    open_app = f"Open ModGent: {site_url}" if site_url else ""
    text = "\n\n".join(line for line in [*text_lines, more, open_app, FOOTER] if line)

    site = escape(site_url, quote=True)
    top = (f'<tr><td style="background:{INK};font-size:0;line-height:0"><img src="{site}/email/hero.png" width="600" '
           f'alt="ModGent. More opportunity, less effort." style="display:block;width:100%;height:auto;border:0;'
           f'color:#E2E8F0;font-size:20px;font-weight:600"></td></tr>') if site_url else (
           f'<tr><td style="background:{INK};padding:28px 32px;color:#fff;font-size:22px;font-weight:700">'
           f'Mod<span style="color:#A78BFA">Gent</span></td></tr>')
    best = f"Best match: {ranked[0].title} at {ranked[0].company} ({ranked[0].match_score}%)." if ranked else ""
    button = f"""
<tr><td align="center" style="padding:12px 32px 32px">
  <a href="{site}" style="display:inline-block;background:{ACCENT};color:#fff;font-size:15px;font-weight:600;
     line-height:20px;padding:13px 28px;border-radius:10px;text-decoration:none">Review your matches</a>
</td></tr>""" if site_url else ""
    mark = (f'<img src="{site}/email/mark.png" width="24" height="24" alt="" '
            f'style="display:inline-block;vertical-align:middle;border:0;margin-right:8px">') if site_url else ""

    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:{PAGE}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(best)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAGE};font-family:{FONT}">
<tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0"
       style="width:100%;max-width:600px;background:#fff;border-radius:16px;overflow:hidden;border-collapse:separate">
{top}
<tr><td style="padding:32px 32px 20px">
  <div style="font-size:11px;line-height:16px;letter-spacing:2px;font-weight:600;color:{ACCENT}">YOUR DAILY MATCHES</div>
  <div style="font-size:24px;line-height:32px;font-weight:700;color:{INK};margin-top:6px">{count} new job{plural} for you</div>
  <div style="font-size:14px;line-height:22px;color:{SLATE};margin-top:6px">This morning's scan found {count} new job{plural} that meet your match score. Best match first.</div>
</td></tr>
{"".join(_job_card(job) for job in listed)}
{f'<tr><td style="padding:4px 32px 8px;font-size:13px;color:{SLATE}">{escape(more)} They are waiting in ModGent.</td></tr>' if more else ""}
{button}
{_steps(site_url)}
<tr><td style="background:#F8FAFC;padding:20px 32px;border-top:1px solid {LINE}">
  <div style="font-size:13px;line-height:20px;font-weight:600;color:{INK}">{mark}ModGent<span style="color:{MUTED};font-weight:400"> · Your AI career agent</span></div>
  <div style="font-size:12px;line-height:18px;color:{MUTED};margin-top:8px">{escape(FOOTER)}</div>
</td></tr>
</table>
</td></tr>
</table>
</body></html>"""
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
