"""
Job listings from public job-board APIs. Plain HTTPS calls, no browser, so
this runs on the hosted server as well as on the user's machine.

Two kinds of source:

- Company boards: one company's careers page on an applicant-tracking system
  (Greenhouse, Lever, Workday...). The user adds the companies to watch by
  pasting the careers-page link; `parse_board_url` works out which system it
  is and the company's id on it.
- Search feeds: job boards with a public search (Remotive, RemoteOK...),
  searched with the user's target roles and places. A few (Adzuna, Jooble,
  Reed) need a free API key; they are skipped until the key is set.

Every source returns the job dict the scraper returns too: job_id, title,
company, location, url, description (plain text) and source.
"""
import hashlib
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Protocol, Tuple
from urllib.parse import parse_qs, urlparse

import requests

from src.Agent import places as geo
from src.Agent.job_scorer import contains_term

TIMEOUT = 25
HEADERS = {"User-Agent": "ModGent job agent", "Accept": "application/json"}
# Boards that list jobs without descriptions need one call per job. Only jobs
# whose title fits a target role get one, and at most this many per board.
MAX_DETAIL_CALLS = 40
# Search feeds are shared by every user, and some ask for few calls a day.
FEED_CACHE_SECONDS = 6 * 60 * 60


class SourceError(Exception):
    """A source could not be read: no such board, the site is down, or an unexpected answer."""


class Cache(Protocol):
    def get(self, key: str, max_age_seconds: int) -> Optional[str]: ...

    def put(self, key: str, value: str) -> None: ...


# --- HTTP and text helpers ---


def _request(url: str, *, method: str = "GET", body=None, accept_json: bool = True, auth=None,
             keyed: bool = False) -> requests.Response:
    """keyed: the request carries an API key (in auth, the address or the body), so a refusal means a bad key."""
    host = urlparse(url).netloc
    headers = HEADERS if accept_json else {**HEADERS, "Accept": "text/html,application/xml"}

    def send():
        return requests.request(method, url, json=body, timeout=TIMEOUT, headers=headers, auth=auth)

    try:
        response = send()
        if response.status_code == 429:  # One polite retry; some boards limit short bursts.
            time.sleep(3)
            response = send()
    except requests.RequestException as exc:
        raise SourceError(f"Could not reach {host}.") from exc
    if response.status_code in (401, 403) and (keyed or auth is not None):
        raise SourceError(f"{host} refused the API key. Check it in the server settings.")
    if response.status_code == 404:
        raise SourceError("No job board was found at that address.")
    if response.status_code == 429:
        raise SourceError(f"{host} is limiting requests. Try again later.")
    if not response.ok:
        raise SourceError(f"{host} answered with an error ({response.status_code}).")
    return response


def get_json(url: str, *, method: str = "GET", body=None, auth=None, keyed: bool = False):
    response = _request(url, method=method, body=body, auth=auth, keyed=keyed)
    try:
        return response.json()
    except ValueError as exc:
        raise SourceError(f"{urlparse(url).netloc} did not return job data.") from exc


def get_text(url: str) -> str:
    return _request(url, accept_json=False).text


_BLOCK_TAGS = re.compile(r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|section)\b[^>]*>", re.I)
_TAGS = re.compile(r"<[^>]+>")


def html_to_text(value: Optional[str]) -> str:
    """Readable plain text from an HTML fragment. Greenhouse escapes its HTML, so unescape first."""
    if not value:
        return ""
    text = html.unescape(value)
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.I | re.S)
    text = _BLOCK_TAGS.sub("\n", text)
    text = _TAGS.sub(" ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v\xa0]+", " ", text)
    text = re.sub(r" *\n[\n ]*", "\n", text)
    return text.strip()


def _join(*parts: Optional[str]) -> str:
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def _place(*parts: Optional[str]) -> str:
    seen: List[str] = []
    for part in parts:
        part = (part or "").strip()
        if part and part.lower() not in (p.lower() for p in seen):
            seen.append(part)
    return ", ".join(seen)


def _stable_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def titled(slug: str) -> str:
    return re.sub(r"[-_]+", " ", slug.split("/")[-1]).strip().title()


def make_job(source_key: str, label: str, job_id, title, company, location, url, description) -> dict:
    return {
        "job_id": f"{source_key}-{job_id}",
        "title": (title or "").strip(),
        "company": (company or "").strip() or "Unknown company",
        "location": (location or "").strip() or "Not listed",
        "url": url or "",
        "description": description or "",
        "source": label,
    }


def role_words(roles: Iterable[str]) -> List[List[str]]:
    return [words for words in ([w for w in re.findall(r"[\w+#.]+", role.lower()) if len(w) > 1] for role in roles) if words]


def title_fits(title: str, roles: Iterable[str]) -> bool:
    """True when every word of some target role is in the title: "Product Designer" fits "Senior Product Designer, Growth"."""
    return any(all(contains_term(title, word) for word in words) for words in role_words(roles))


def page_description(page: str) -> str:
    """
    The job description on a job's web page: its schema.org JobPosting data,
    which most career pages include, else a block with class "description",
    else the page's meta description.
    """
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting" and item.get("description"):
                return html_to_text(item["description"])
    for pattern in (r'<div[^>]+class="description"[^>]*>(.*?)</div>', r'<div[^>]+class="[^"]*\bdescription\b[^"]*"[^>]*>(.*?)</div>'):
        block = re.search(pattern, page, re.S | re.I)
        if block and html_to_text(block.group(1)):
            return html_to_text(block.group(1))
    meta = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', page, re.I)
    return html_to_text(meta.group(1)) if meta else ""


def _with_details(items: List[dict], detail: Callable[[dict], Optional[dict]]) -> List[dict]:
    """Runs `detail` on up to MAX_DETAIL_CALLS items, a few at a time; items it can't read are skipped."""
    def safe(item):
        try:
            return detail(item)
        except SourceError:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        return [job for job in pool.map(safe, items[:MAX_DETAIL_CALLS]) if job]


# --- Company boards ---


@dataclass(frozen=True)
class Board:
    key: str
    label: str
    example: str
    # Returns the company's id on this system from a careers-page URL, or None.
    parse: Callable[[str], Optional[str]]
    # (company id, target roles) -> jobs
    fetch: Callable[[str, List[str]], List[dict]]


def _first_path_segment(url: str, *hosts: str) -> Optional[str]:
    parsed = urlparse(url)
    if parsed.netloc.lower() not in hosts:
        return None
    segment = parsed.path.strip("/").split("/")[0]
    return segment.lower() if re.fullmatch(r"[\w.-]+", segment or "") else None


def _subdomain(url: str, suffix: str) -> Optional[str]:
    host = urlparse(url).netloc.lower()
    if host.endswith(suffix) and host != suffix.lstrip("."):
        sub = host[: -len(suffix)]
        if re.fullmatch(r"[\w-]+", sub) and sub not in ("www", "api", "app"):
            return sub
    return None


# Greenhouse: boards.greenhouse.io/<company>, job-boards.greenhouse.io/<company>,
# or an embedded board with ?for=<company>.
def _greenhouse_parse(url: str) -> Optional[str]:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if not host.endswith("greenhouse.io"):
        return None
    for_param = parse_qs(parsed.query).get("for")
    if for_param:
        return for_param[0].lower()
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if host.startswith("boards-api.") and len(parts) >= 3 and parts[:2] == ["v1", "boards"]:
        return parts[2].lower()
    if parts and parts[0] != "embed":
        return parts[0].lower()
    return None


def _greenhouse_fetch(slug: str, roles: List[str]) -> List[dict]:
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    return [
        make_job(
            "greenhouse", "Greenhouse", item["id"], item.get("title"),
            item.get("company_name") or titled(slug),
            (item.get("location") or {}).get("name"),
            item.get("absolute_url"), html_to_text(item.get("content")),
        )
        for item in data.get("jobs", [])
    ]


# Lever: jobs.lever.co/<company>, or jobs.eu.lever.co/<company> for the EU region ("eu/<company>").
def _lever_parse(url: str) -> Optional[str]:
    slug = _first_path_segment(url, "jobs.lever.co")
    if slug:
        return slug
    slug = _first_path_segment(url, "jobs.eu.lever.co")
    return f"eu/{slug}" if slug else None


def _lever_fetch(slug: str, roles: List[str]) -> List[dict]:
    region, _, company = slug.rpartition("/")
    api = "https://api.eu.lever.co" if region == "eu" else "https://api.lever.co"
    jobs = []
    for item in get_json(f"{api}/v0/postings/{company}?mode=json"):
        categories = item.get("categories") or {}
        lists = "\n\n".join(
            f"{entry.get('text', '')}\n{html_to_text(entry.get('content'))}" for entry in item.get("lists") or []
        )
        jobs.append(make_job(
            "lever", "Lever", item["id"], item.get("text"), titled(company),
            categories.get("location") or ", ".join(categories.get("allLocations") or []),
            item.get("hostedUrl"),
            _join(item.get("descriptionPlain"), lists, item.get("additionalPlain")),
        ))
    return jobs


# Ashby: jobs.ashbyhq.com/<company>
def _ashby_fetch(slug: str, roles: List[str]) -> List[dict]:
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    jobs = []
    for item in data.get("jobs", []):
        if item.get("isListed") is False:
            continue
        location = item.get("location") or ""
        if item.get("isRemote") and "remote" not in location.lower():
            location = _place(location, "Remote")
        jobs.append(make_job(
            "ashby", "Ashby", item["id"], item.get("title"), titled(slug), location,
            item.get("jobUrl"), item.get("descriptionPlain") or html_to_text(item.get("descriptionHtml")),
        ))
    return jobs


# Workable: apply.workable.com/<company>
def _workable_fetch(slug: str, roles: List[str]) -> List[dict]:
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true")
    company = data.get("name") or titled(slug)
    jobs = []
    for item in data.get("jobs", []):
        location = _place(item.get("city"), item.get("state"), item.get("country"))
        if item.get("telecommuting"):
            location = _place(location, "Remote")
        jobs.append(make_job(
            "workable", "Workable", item.get("shortcode") or _stable_id(item.get("url", ""), item.get("title", "")),
            item.get("title"), company, location,
            item.get("url") or item.get("shortlink") or f"https://apply.workable.com/{slug}/j/{item.get('shortcode')}/",
            html_to_text(item.get("description")),
        ))
    return jobs


# SmartRecruiters: jobs.smartrecruiters.com/<company> or careers.smartrecruiters.com/<company>.
# Listings have no description, so fitting titles get a detail call.
def _smartrecruiters_fetch(slug: str, roles: List[str]) -> List[dict]:
    postings, offset = [], 0
    while offset < 1000:
        page = get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}")
        postings += page.get("content", [])
        offset += 100
        if offset >= page.get("totalFound", 0):
            break
    def detail(item):
        info = get_json(item["ref"])
        sections = (info.get("jobAd") or {}).get("sections") or {}
        place = item.get("location") or {}
        location = _place(place.get("city"), place.get("region"), place.get("country"))
        if place.get("remote"):
            location = _place(location, "Remote")
        return make_job(
            "smartrecruiters", "SmartRecruiters", item["id"], item.get("name"),
            (item.get("company") or {}).get("name") or titled(slug), location,
            info.get("postingUrl") or info.get("applyUrl") or f"https://jobs.smartrecruiters.com/{slug}/{item['id']}",
            _join(*(f"{s.get('title', '')}\n{html_to_text(s.get('text'))}" for s in sections.values() if isinstance(s, dict))),
        )

    return _with_details([p for p in postings if title_fits(p.get("name", ""), roles)], detail)


# Recruitee: <company>.recruitee.com
def _recruitee_fetch(slug: str, roles: List[str]) -> List[dict]:
    data = get_json(f"https://{slug}.recruitee.com/api/offers/")
    jobs = []
    for item in data.get("offers", []):
        location = item.get("location") or _place(item.get("city"), item.get("country"))
        if item.get("remote"):
            location = _place(location, "Remote")
        jobs.append(make_job(
            "recruitee", "Recruitee", item["id"], item.get("title"),
            item.get("company_name") or titled(slug), location, item.get("careers_url"),
            _join(html_to_text(item.get("description")), html_to_text(item.get("requirements"))),
        ))
    return jobs


# Pinpoint: <company>.pinpointhq.com
def _pinpoint_fetch(slug: str, roles: List[str]) -> List[dict]:
    data = get_json(f"https://{slug}.pinpointhq.com/postings.json")
    jobs = []
    for item in data.get("data", []):
        place = item.get("location") or {}
        location = place.get("name") if isinstance(place, dict) else str(place)
        if isinstance(place, dict) and not location:
            location = _place(place.get("city"), place.get("province"), place.get("country"))
        jobs.append(make_job(
            "pinpoint", "Pinpoint", item["id"], item.get("title"), titled(slug), location,
            item.get("url") or f"https://{slug}.pinpointhq.com/postings/{item['id']}",
            _join(html_to_text(item.get("description")), html_to_text(item.get("key_responsibilities")),
                  html_to_text(item.get("skills_knowledge_expertise"))),
        ))
    return jobs


# Personio: <company>.jobs.personio.de or .com. The id kept is the full host.
def _personio_parse(url: str) -> Optional[str]:
    host = urlparse(url).netloc.lower()
    return host if re.fullmatch(r"[\w-]+\.jobs\.personio\.(de|com)", host) else None


def _personio_fetch(host: str, roles: List[str]) -> List[dict]:
    try:
        root = ET.fromstring(get_text(f"https://{host}/xml"))
    except ET.ParseError as exc:
        raise SourceError(f"{host} did not return job data.") from exc
    jobs = []
    for position in root.iter("position"):
        def text(tag: str) -> str:
            return (position.findtext(tag) or "").strip()

        sections = [
            f"{(d.findtext('name') or '').strip()}\n{html_to_text(d.findtext('value'))}"
            for d in position.iter("jobDescription")
        ]
        job_id = text("id")
        jobs.append(make_job(
            "personio", "Personio", job_id, text("name"), text("subcompany") or titled(host.split(".")[0]),
            text("office"), f"https://{host}/job/{job_id}", _join(*sections),
        ))
    return jobs


# Rippling: ats.rippling.com/<company>/jobs. Listings have no description.
def _rippling_fetch(slug: str, roles: List[str]) -> List[dict]:
    api = f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs"
    def detail(item):
        info = get_json(f"{api}/{item['uuid']}")
        description = info.get("description")
        if isinstance(description, dict):
            description = _join(*(html_to_text(v) for v in description.values() if isinstance(v, str)))
        else:
            description = html_to_text(description)
        return make_job(
            "rippling", "Rippling", item["uuid"], item.get("name"), info.get("companyName") or titled(slug),
            (item.get("workLocation") or {}).get("label"), item.get("url"), description,
        )

    return _with_details([j for j in get_json(api) if title_fits(j.get("name", ""), roles)], detail)


# Breezy: <company>.breezy.hr. Listings have no description; each job page
# carries one in its JobPosting data.
def _breezy_fetch(slug: str, roles: List[str]) -> List[dict]:
    def detail(item):
        place = item.get("location") or {}
        location = place.get("name") or ""
        if place.get("is_remote"):
            location = _place(location, "Remote")
        return make_job(
            "breezy", "Breezy", item.get("id") or item.get("friendly_id"), item.get("name"),
            (item.get("company") or {}).get("name") or titled(slug), location, item.get("url"),
            page_description(get_text(item["url"])),
        )

    listings = get_json(f"https://{slug}.breezy.hr/json")
    return _with_details([j for j in listings if title_fits(j.get("name", ""), roles)], detail)


# Workday: <tenant>.wd<N>.myworkdayjobs.com/[<locale>/]<site>. The id kept is
# "<tenant>.wd<N>/<site>". Workday limits request rates, so it is searched by
# role and detail calls are spaced out; a limit stops the details, not the scan.
_WORKDAY = re.compile(r"^([\w-]+)\.(wd\d+)\.myworkdayjobs\.com$")


def _workday_parse(url: str) -> Optional[str]:
    parsed = urlparse(url)
    match = _WORKDAY.match(parsed.netloc.lower())
    if not match:
        return None
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
        parts = parts[1:]
    if not parts or parts[0] in ("wday", "job"):
        return None
    return f"{match.group(1)}.{match.group(2)}/{parts[0]}"


def _workday_fetch(slug: str, roles: List[str]) -> List[dict]:
    host_part, site = slug.split("/", 1)
    tenant = host_part.split(".")[0]
    base = f"https://{host_part}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{tenant}/{site}"
    postings: Dict[str, dict] = {}
    for role in roles[:3] or [""]:
        page = get_json(f"{api}/jobs", method="POST", body={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": role})
        for item in page.get("jobPostings", []):
            if item.get("externalPath") and title_fits(item.get("title", ""), roles):
                postings.setdefault(item["externalPath"], item)
    jobs = []
    for path, item in list(postings.items())[:MAX_DETAIL_CALLS]:
        try:
            info = get_json(f"{api}{path}").get("jobPostingInfo") or {}
        except SourceError:
            break
        jobs.append(make_job(
            "workday", "Workday", f"{tenant}-{info.get('jobReqId') or _stable_id(path)}",
            info.get("title") or item.get("title"), titled(tenant),
            info.get("location") or item.get("locationsText"),
            info.get("externalUrl") or f"{base}/{site}{path}", html_to_text(info.get("jobDescription")),
        ))
        time.sleep(0.5)
    return jobs


BOARDS: Dict[str, Board] = {
    board.key: board
    for board in (
        Board("greenhouse", "Greenhouse", "https://boards.greenhouse.io/stripe", _greenhouse_parse, _greenhouse_fetch),
        Board("lever", "Lever", "https://jobs.lever.co/palantir", _lever_parse, _lever_fetch),
        Board("ashby", "Ashby", "https://jobs.ashbyhq.com/openai",
              lambda url: _first_path_segment(url, "jobs.ashbyhq.com"), _ashby_fetch),
        Board("workable", "Workable", "https://apply.workable.com/huggingface",
              lambda url: _first_path_segment(url, "apply.workable.com"), _workable_fetch),
        Board("smartrecruiters", "SmartRecruiters", "https://jobs.smartrecruiters.com/<company>",
              lambda url: _first_path_segment(url, "jobs.smartrecruiters.com", "careers.smartrecruiters.com"),
              _smartrecruiters_fetch),
        Board("recruitee", "Recruitee", "https://bunq.recruitee.com",
              lambda url: _subdomain(url, ".recruitee.com"), _recruitee_fetch),
        Board("pinpoint", "Pinpoint", "https://lush.pinpointhq.com",
              lambda url: _subdomain(url, ".pinpointhq.com"), _pinpoint_fetch),
        Board("personio", "Personio", "https://personio.jobs.personio.de", _personio_parse, _personio_fetch),
        Board("rippling", "Rippling", "https://ats.rippling.com/rippling/jobs",
              lambda url: _first_path_segment(url, "ats.rippling.com"), _rippling_fetch),
        Board("breezy", "Breezy", "https://<company>.breezy.hr",
              lambda url: _subdomain(url, ".breezy.hr"), _breezy_fetch),
        Board("workday", "Workday", "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite",
              _workday_parse, _workday_fetch),
    )
}


def parse_board_url(url: str) -> Optional[Tuple[str, str]]:
    """(board key, company id) for a careers-page link on a supported system, else None."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    for board in BOARDS.values():
        slug = board.parse(url)
        if slug:
            return board.key, slug
    return None


def fetch_board(board_key: str, slug: str, roles: List[str]) -> List[dict]:
    return BOARDS[board_key].fetch(slug, roles)


# --- Search feeds ---


@dataclass(frozen=True)
class Search:
    """What a scan looks for. `keys` holds the API keys that are set, by setting name."""

    roles: List[str]
    places: List[str] = field(default_factory=list)
    keys: Dict[str, str] = field(default_factory=dict)
    # The user's own country, for feeds that need one when no place names a country.
    home: str = ""

    def towns(self) -> List[str]:
        """The places to search in by name: everything but "Remote"."""
        return [p for p in self.places if p.strip().lower() != geo.REMOTE]


@dataclass(frozen=True)
class Feed:
    key: str
    label: str
    # (search, cached getter) -> jobs. Results are kept only when the title fits a role.
    fetch: Callable[[Search, Callable[..., object]], List[dict]]
    # Settings that must all be set for the feed to run, e.g. its API key.
    keys: Tuple[str, ...] = ()

    def ready(self, keys: Dict[str, str]) -> bool:
        return all(keys.get(name) for name in self.keys)


def _remotive(search, get):
    jobs = []
    for role in search.roles[:3]:
        for item in get(f"https://remotive.com/api/remote-jobs?search={requests.utils.quote(role)}&limit=100").get("jobs", []):
            jobs.append(make_job("remotive", "Remotive", item["id"], item.get("title"), item.get("company_name"),
                                 item.get("candidate_required_location") or "Remote", item.get("url"),
                                 html_to_text(item.get("description"))))
    return jobs


def _remoteok(search, get):
    # The first element is the API's terms of use, not a job.
    return [
        make_job("remoteok", "RemoteOK", item["id"], item.get("position"), item.get("company"),
                 item.get("location") or "Remote", item.get("url"), html_to_text(item.get("description")))
        for item in get("https://remoteok.com/api")
        if isinstance(item, dict) and item.get("id") and item.get("position")
    ]


def _himalayas(search, get):
    jobs = []
    for role in search.roles[:3]:
        for item in get(f"https://himalayas.app/jobs/api/search?q={requests.utils.quote(role)}").get("jobs", []):
            jobs.append(make_job("himalayas", "Himalayas", item.get("guid") or _stable_id(item.get("applicationLink", "")),
                                 item.get("title"), item.get("companyName"),
                                 ", ".join(item.get("locationRestrictions") or []) or "Remote",
                                 item.get("applicationLink"), html_to_text(item.get("description"))))
    return jobs


def _jobicy(search, get):
    jobs = []
    for role in search.roles[:3]:
        for item in get(f"https://jobicy.com/api/v2/remote-jobs?count=50&tag={requests.utils.quote(role)}").get("jobs", []):
            jobs.append(make_job("jobicy", "Jobicy", item["id"], html.unescape(item.get("jobTitle") or ""),
                                 item.get("companyName"), item.get("jobGeo") or "Remote", item.get("url"),
                                 html_to_text(item.get("jobDescription"))))
    return jobs


def _arbeitnow(search, get):
    jobs = []
    for page in (1, 2):
        for item in get(f"https://www.arbeitnow.com/api/job-board-api?page={page}").get("data", []):
            location = item.get("location") or ""
            if item.get("remote"):
                location = _place(location, "Remote")
            jobs.append(make_job("arbeitnow", "Arbeitnow", item.get("slug"), item.get("title"), item.get("company_name"),
                                 location, item.get("url"), html_to_text(item.get("description"))))
    return jobs


def _workingnomads(search, get):
    return [
        make_job("workingnomads", "Working Nomads", _stable_id(item.get("url", "")), item.get("title"),
                 item.get("company_name"), item.get("location") or "Remote", item.get("url"),
                 html_to_text(item.get("description")))
        for item in get("https://www.workingnomads.com/api/exposed_jobs/")
    ]


# --- Feeds that need a free API key ---


def _adzuna(search, get):
    countries = geo.adzuna_countries(search.places, search.home)
    if not countries:
        raise SourceError("Adzuna searches one country at a time. Add a country to your scan locations.")
    app = f"app_id={search.keys['adzuna_app_id']}&app_key={search.keys['adzuna_app_key']}"
    jobs = []
    for country in countries[:3]:
        for role in search.roles[:3]:
            query = f"what_phrase={requests.utils.quote(role)}&results_per_page=50&content-type=application/json"
            data = get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1?{app}&{query}",
                       cache_key=f"adzuna|{country}|{role}")
            for item in data.get("results", []):
                jobs.append(make_job("adzuna", "Adzuna", item.get("id"), html_to_text(item.get("title")),
                                     (item.get("company") or {}).get("display_name"),
                                     (item.get("location") or {}).get("display_name"), item.get("redirect_url"),
                                     html_to_text(item.get("description"))))
    return jobs


def _jooble(search, get):
    jobs = []
    for role in search.roles[:3]:
        for town in search.towns()[:3] or [""]:
            data = get(f"https://jooble.org/api/{search.keys['jooble_api_key']}", method="POST",
                       body={"keywords": role, "location": town}, cache_key=f"jooble|{role}|{town}")
            for item in data.get("jobs", []):
                jobs.append(make_job("jooble", "Jooble", item.get("id") or _stable_id(item.get("link", "")),
                                     html_to_text(item.get("title")), item.get("company"), item.get("location"),
                                     item.get("link"), html_to_text(item.get("snippet"))))
    return jobs


def _reed(search, get):
    """UK jobs only, so it runs when no places are set or one of them is in the UK."""
    uk = geo.country_of("United Kingdom")
    in_uk = [town for town in search.towns() if geo.location_fits(town, ["United Kingdom"])]
    if search.towns() and not in_uk:
        return []
    jobs = []
    for role in search.roles[:3]:
        for town in [t for t in in_uk if geo.country_of(t) is not uk][:2] or [""]:
            where = f"&locationName={requests.utils.quote(town)}" if town else ""
            data = get(f"https://www.reed.co.uk/api/1.0/search?keywords={requests.utils.quote(role)}&resultsToTake=100{where}",
                       auth=(search.keys["reed_api_key"], ""))
            for item in data.get("results", []):
                jobs.append(make_job("reed", "Reed", item.get("jobId"), item.get("jobTitle"), item.get("employerName"),
                                     item.get("locationName"), item.get("jobUrl"), html_to_text(item.get("jobDescription"))))
    return jobs


FEEDS: Dict[str, Feed] = {
    feed.key: feed
    for feed in (
        Feed("remotive", "Remotive", _remotive),
        Feed("remoteok", "RemoteOK", _remoteok),
        Feed("himalayas", "Himalayas", _himalayas),
        Feed("jobicy", "Jobicy", _jobicy),
        Feed("arbeitnow", "Arbeitnow", _arbeitnow),
        Feed("workingnomads", "Working Nomads", _workingnomads),
        Feed("adzuna", "Adzuna", _adzuna, ("adzuna_app_id", "adzuna_app_key")),
        Feed("jooble", "Jooble", _jooble, ("jooble_api_key",)),
        Feed("reed", "Reed", _reed, ("reed_api_key",)),
    )
}


def ready_feeds(keys: Dict[str, str]) -> List[Feed]:
    """The feeds that can run: every keyless one, and keyed ones whose keys are set."""
    return [feed for feed in FEEDS.values() if feed.ready(keys)]


def fetch_feed(feed_key: str, search: Search, cache: Optional[Cache] = None) -> List[dict]:
    def cached_get(url: str, *, method: str = "GET", body=None, auth=None, cache_key: Optional[str] = None):
        # Keyed feeds pass a cache_key so their API keys never land in the cache table.
        key = cache_key or url
        if cache is not None:
            hit = cache.get(key, FEED_CACHE_SECONDS)
            if hit is not None:
                return json.loads(hit)
        data = get_json(url, method=method, body=body, auth=auth, keyed=bool(FEEDS[feed_key].keys))
        if cache is not None:
            cache.put(key, json.dumps(data))
        return data

    roles = search.roles
    return [job for job in FEEDS[feed_key].fetch(search, cached_get) if job["title"] and title_fits(job["title"], roles)]


# --- Everything at once ---


def _dedupe_key(job: dict) -> Tuple[str, str]:
    def norm(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

    return norm(job["company"]), norm(job["title"])


def fetch_all(
    companies: List[Tuple[str, str]],
    search: Search,
    feeds: Optional[Iterable[str]] = None,
    cache: Optional[Cache] = None,
) -> Tuple[List[dict], Dict[str, str]]:
    """
    Every watched company board and search feed, read in parallel. `feeds`
    defaults to every feed that can run with the keys in `search`.

    Returns the jobs (a posting found on several sources kept once, company
    boards first) and a status per source: "<n> jobs" or the error.
    """
    roles = search.roles
    feeds = [feed.key for feed in ready_feeds(search.keys)] if feeds is None else feeds
    work: List[Tuple[str, Callable[[], List[dict]]]] = [
        (f"{BOARDS[key].label}: {slug}", lambda key=key, slug=slug: fetch_board(key, slug, roles))
        for key, slug in companies
        if key in BOARDS
    ]
    work += [(FEEDS[key].label, lambda key=key: fetch_feed(key, search, cache)) for key in feeds if key in FEEDS]

    def run(item):
        name, call = item
        try:
            return name, call(), None
        except SourceError as exc:
            return name, [], str(exc)
        except Exception as exc:  # A source changing its format must not sink the whole scan.
            return name, [], f"Could not read this source ({exc.__class__.__name__})."

    status: Dict[str, str] = {}
    jobs: List[dict] = []
    seen = set()
    if not work:
        return jobs, status
    with ThreadPoolExecutor(max_workers=8) as pool:
        for name, found, error in pool.map(run, work):
            status[name] = error or f"{len(found)} jobs"
            for job in found:
                key = _dedupe_key(job)
                if key not in seen:
                    seen.add(key)
                    jobs.append(job)
    return jobs, status
