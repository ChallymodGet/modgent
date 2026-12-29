"""Job-board API sources, with every HTTP call replaced by canned answers shaped like the real ones."""
import json

import pytest

from src.Agent import job_sources as js

ROLES = ["Product Designer"]


@pytest.fixture
def web(monkeypatch):
    """Maps URL -> canned answer for get_json/get_text; unknown URLs act like a missing board."""
    answers = {}
    calls = []

    def fake_json(url, *, method="GET", body=None, auth=None, keyed=False):
        calls.append((method, url, body))
        if url not in answers:
            raise js.SourceError("No job board was found at that address.")
        return answers[url]

    def fake_text(url):
        calls.append(("GET", url, None))
        if url not in answers:
            raise js.SourceError("No job board was found at that address.")
        return answers[url]

    monkeypatch.setattr(js, "get_json", fake_json)
    monkeypatch.setattr(js, "get_text", fake_text)
    monkeypatch.setattr(js.time, "sleep", lambda _s: None)
    answers["calls"] = calls
    return answers


# --- Helpers ---


@pytest.mark.parametrize("url, expected", [
    ("https://boards.greenhouse.io/stripe", ("greenhouse", "stripe")),
    ("https://job-boards.greenhouse.io/Stripe/jobs/123", ("greenhouse", "stripe")),
    ("https://boards.greenhouse.io/embed/job_board?for=figma", ("greenhouse", "figma")),
    ("boards-api.greenhouse.io/v1/boards/vercel/jobs", ("greenhouse", "vercel")),
    ("https://jobs.lever.co/palantir/abc-123", ("lever", "palantir")),
    ("https://jobs.eu.lever.co/mistral", ("lever", "eu/mistral")),
    ("https://jobs.ashbyhq.com/openai", ("ashby", "openai")),
    ("https://apply.workable.com/huggingface/", ("workable", "huggingface")),
    ("https://jobs.smartrecruiters.com/Ubisoft2", ("smartrecruiters", "ubisoft2")),
    ("https://careers.smartrecruiters.com/Visa", ("smartrecruiters", "visa")),
    ("https://bunq.recruitee.com/o/designer", ("recruitee", "bunq")),
    ("https://lush.pinpointhq.com", ("pinpoint", "lush")),
    ("https://acme.jobs.personio.de/job/42", ("personio", "acme.jobs.personio.de")),
    ("https://acme.jobs.personio.com", ("personio", "acme.jobs.personio.com")),
    ("https://ats.rippling.com/rippling/jobs", ("rippling", "rippling")),
    ("https://acme.breezy.hr/p/123-designer", ("breezy", "acme")),
    ("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite", ("workday", "nvidia.wd5/NVIDIAExternalCareerSite")),
    ("https://acme.wd1.myworkdayjobs.com/Careers/job/London/Designer_R1", ("workday", "acme.wd1/Careers")),
])
def test_parse_board_url_recognises_each_system(url, expected):
    assert js.parse_board_url(url) == expected


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/jobs/view/123",
    "https://example.com/careers",
    "https://www.breezy.hr",
    "https://nvidia.wd5.myworkdayjobs.com/",
    "not a url",
])
def test_parse_board_url_refuses_other_links(url):
    assert js.parse_board_url(url) is None


def test_html_to_text_unescapes_and_keeps_lines():
    escaped = "&lt;p&gt;Design &amp;amp; build&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Figma&lt;/li&gt;&lt;li&gt;Research&lt;/li&gt;&lt;/ul&gt;"
    assert js.html_to_text(escaped) == "Design & build\nFigma\nResearch"
    assert js.html_to_text("<script>x()</script><b>Hi</b>") == "Hi"
    assert js.html_to_text(None) == ""


@pytest.mark.parametrize("title, fits", [
    ("Senior Product Designer, Growth", True),
    ("Product Designer II", True),
    ("Designer, Product Systems", True),
    ("Product Manager", False),
    ("Graphic Designer", False),
])
def test_title_fits_needs_every_word_of_a_role(title, fits):
    assert js.title_fits(title, ROLES) is fits


def test_page_description_prefers_job_posting_data():
    page = (
        '<script type="application/ld+json">{"@type": "JobPosting", "description": "<p>Own the design system</p>"}</script>'
        '<div class="description"><p>Other text</p></div>'
    )
    assert js.page_description(page) == "Own the design system"
    assert js.page_description('<div class="description"><p>Roses</p></div>') == "Roses"
    assert js.page_description('<meta name="description" content="Short summary">') == "Short summary"


# --- Company boards ---


def test_greenhouse(web):
    web["https://boards-api.greenhouse.io/v1/boards/stripe/jobs?content=true"] = {"jobs": [{
        "id": 1, "title": "Product Designer", "company_name": "Stripe", "location": {"name": "Dublin"},
        "absolute_url": "https://stripe.com/jobs/1", "content": "&lt;p&gt;Design payments&lt;/p&gt;",
    }]}
    [job] = js.fetch_board("greenhouse", "stripe", ROLES)
    assert job == {
        "job_id": "greenhouse-1", "title": "Product Designer", "company": "Stripe", "location": "Dublin",
        "url": "https://stripe.com/jobs/1", "description": "Design payments", "source": "Greenhouse",
    }


def test_lever_reads_lists_and_the_eu_region(web):
    web["https://api.eu.lever.co/v0/postings/mistral?mode=json"] = [{
        "id": "a1", "text": "Product Designer", "categories": {"location": "Paris"},
        "hostedUrl": "https://jobs.eu.lever.co/mistral/a1", "descriptionPlain": "About us",
        "lists": [{"text": "You will", "content": "<li>Ship</li>"}], "additionalPlain": "Benefits",
    }]
    [job] = js.fetch_board("lever", "eu/mistral", ROLES)
    assert job["company"] == "Mistral" and job["location"] == "Paris"
    assert job["description"] == "About us\n\nYou will\nShip\n\nBenefits"


def test_ashby_skips_unlisted_and_marks_remote(web):
    web["https://api.ashbyhq.com/posting-api/job-board/openai"] = {"jobs": [
        {"id": "x", "title": "Product Designer", "location": "San Francisco", "isRemote": True,
         "jobUrl": "https://jobs.ashbyhq.com/openai/x", "descriptionPlain": "Design"},
        {"id": "y", "title": "Hidden", "isListed": False},
    ]}
    [job] = js.fetch_board("ashby", "openai", ROLES)
    assert job["location"] == "San Francisco, Remote"


def test_workable(web):
    web["https://apply.workable.com/api/v1/widget/accounts/hf?details=true"] = {"name": "Hugging Face", "jobs": [{
        "shortcode": "AB12", "title": "Product Designer", "city": "Paris", "country": "France", "telecommuting": True,
        "url": "https://apply.workable.com/j/AB12", "description": "<p>Design</p>",
    }]}
    [job] = js.fetch_board("workable", "hf", ROLES)
    assert (job["job_id"], job["company"], job["location"]) == ("workable-AB12", "Hugging Face", "Paris, France, Remote")


def test_smartrecruiters_fetches_details_only_for_fitting_titles(web):
    web["https://api.smartrecruiters.com/v1/companies/acme/postings?limit=100&offset=0"] = {"totalFound": 2, "content": [
        {"id": "1", "name": "Product Designer", "ref": "https://api.smartrecruiters.com/v1/companies/acme/postings/1",
         "location": {"city": "Berlin", "country": "de", "remote": False}, "company": {"name": "Acme"}},
        {"id": "2", "name": "Accountant", "ref": "https://api.smartrecruiters.com/v1/companies/acme/postings/2"},
    ]}
    web["https://api.smartrecruiters.com/v1/companies/acme/postings/1"] = {
        "postingUrl": "https://jobs.smartrecruiters.com/acme/1",
        "jobAd": {"sections": {"jobDescription": {"title": "The role", "text": "<p>Design</p>"}}},
    }
    [job] = js.fetch_board("smartrecruiters", "acme", ROLES)
    assert job["description"] == "The role\nDesign" and job["location"] == "Berlin, de"
    assert not any("postings/2" in url for _m, url, _b in web["calls"])


def test_recruitee_and_pinpoint(web):
    web["https://bunq.recruitee.com/api/offers/"] = {"offers": [{
        "id": 9, "title": "Product Designer", "company_name": "bunq", "location": "Amsterdam", "remote": False,
        "careers_url": "https://careers.bunq.com/o/pd", "description": "<p>Design</p>", "requirements": "<p>Figma</p>",
    }]}
    web["https://lush.pinpointhq.com/postings.json"] = {"data": [{
        "id": "7", "title": "Product Designer", "location": {"name": "Poole"}, "url": "https://lush.pinpointhq.com/p/7",
        "description": "<p>Design</p>",
    }]}
    [recruitee] = js.fetch_board("recruitee", "bunq", ROLES)
    [pinpoint] = js.fetch_board("pinpoint", "lush", ROLES)
    assert recruitee["description"] == "Design\n\nFigma"
    assert (pinpoint["company"], pinpoint["location"]) == ("Lush", "Poole")


def test_personio_reads_xml(web):
    web["https://acme.jobs.personio.de/xml"] = (
        "<workzag-jobs><position><id>42</id><subcompany>Acme GmbH</subcompany><office>Munich</office>"
        "<name>Product Designer</name><jobDescriptions><jobDescription><name>Tasks</name>"
        "<value>&lt;p&gt;Design&lt;/p&gt;</value></jobDescription></jobDescriptions></position></workzag-jobs>"
    )
    [job] = js.fetch_board("personio", "acme.jobs.personio.de", ROLES)
    assert job["url"] == "https://acme.jobs.personio.de/job/42" and job["description"] == "Tasks\nDesign"


def test_rippling_and_breezy_read_details(web):
    api = "https://api.rippling.com/platform/api/ats/v1/board/acme/jobs"
    web[api] = [{"uuid": "u1", "name": "Product Designer", "url": "https://ats.rippling.com/acme/jobs/u1",
                 "workLocation": {"label": "Remote"}}]
    web[f"{api}/u1"] = {"companyName": "Acme", "description": {"role": "<p>Design</p>", "company": "<p>About</p>"}}
    web["https://acme.breezy.hr/json"] = [{"id": "b1", "name": "Product Designer", "url": "https://acme.breezy.hr/p/b1",
                                         "location": {"name": "Austin, TX", "is_remote": True}, "company": {"name": "Acme"}}]
    web["https://acme.breezy.hr/p/b1"] = '<div class="description"><p>Design</p></div>'
    [rippling] = js.fetch_board("rippling", "acme", ROLES)
    [breezy] = js.fetch_board("breezy", "acme", ROLES)
    assert rippling["description"] == "Design\n\nAbout"
    assert (breezy["location"], breezy["description"]) == ("Austin, TX, Remote", "Design")


def test_workday_searches_by_role_and_keeps_jobs_found_before_a_limit(web):
    api = "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Careers"
    web[f"{api}/jobs"] = {"jobPostings": [
        {"title": "Product Designer", "externalPath": "/job/London/Product-Designer_R1", "locationsText": "London"},
        {"title": "Senior Product Designer", "externalPath": "/job/Paris/Senior-Product-Designer_R2"},
        {"title": "Payroll Analyst", "externalPath": "/job/x/Payroll_R3"},
    ]}
    web[f"{api}/job/London/Product-Designer_R1"] = {"jobPostingInfo": {
        "title": "Product Designer", "jobReqId": "R1", "location": "London", "jobDescription": "<p>Design</p>",
        "externalUrl": "https://acme.wd1.myworkdayjobs.com/Careers/job/London/Product-Designer_R1",
    }}
    # R2's detail is missing, as if Workday started refusing: R1 is kept, the scan isn't sunk.
    jobs = js.fetch_board("workday", "acme.wd1/Careers", ROLES)
    assert [job["job_id"] for job in jobs] == ["workday-acme-R1"]
    method, _url, body = web["calls"][0]
    assert method == "POST" and body["searchText"] == "Product Designer"


# --- Feeds and fetch_all ---


class MemoryCache:
    def __init__(self):
        self.rows = {}

    def get(self, key, max_age_seconds):
        return self.rows.get(key)

    def put(self, key, value):
        self.rows[key] = value


def test_feeds_keep_fitting_titles_and_use_the_cache(web):
    web["https://remoteok.com/api"] = [
        {"legal": "terms of use"},
        {"id": "1", "position": "Product Designer", "company": "Acme", "url": "https://remoteok.com/1", "description": "<p>Design</p>"},
        {"id": "2", "position": "Backend Engineer", "company": "Acme", "url": "https://remoteok.com/2"},
    ]
    cache = MemoryCache()
    first = js.fetch_feed("remoteok", js.Search(ROLES), cache)
    web.pop("https://remoteok.com/api")  # A second read must come from the cache.
    second = js.fetch_feed("remoteok", js.Search(ROLES), cache)
    assert [job["title"] for job in first] == ["Product Designer"] == [job["title"] for job in second]
    assert first[0]["location"] == "Remote" and first[0]["source"] == "RemoteOK"
    assert json.loads(cache.rows["https://remoteok.com/api"])[0] == {"legal": "terms of use"}


def test_fetch_all_dedupes_and_reports_each_source(web, monkeypatch):
    monkeypatch.setattr(js, "fetch_board", lambda key, slug, roles: [
        js.make_job("greenhouse", "Greenhouse", 1, "Product Designer", "Acme", "Remote", "u", "board copy"),
    ])
    monkeypatch.setattr(js, "fetch_feed", lambda key, search, cache=None: {
        "remoteok": [js.make_job("remoteok", "RemoteOK", 5, "Product  designer", "ACME", "Remote", "u", "feed copy")],
        "himalayas": [js.make_job("himalayas", "Himalayas", 6, "Product Designer", "Other Co", "Remote", "u", "d")],
    }.get(key) or (_ for _ in ()).throw(RuntimeError("format changed")))

    jobs, status = js.fetch_all([("greenhouse", "acme"), ("nope", "x")], js.Search(ROLES), feeds=["remoteok", "himalayas", "jobicy"])
    assert [(job["source"], job["company"]) for job in jobs] == [("Greenhouse", "Acme"), ("Himalayas", "Other Co")]
    assert status["Greenhouse: acme"] == "1 jobs" and status["RemoteOK"] == "1 jobs"
    assert status["Jobicy"].startswith("Could not read this source")
    assert not any(name.startswith("nope") for name in status)


# --- Feeds that need a key ---

KEYS = {"adzuna_app_id": "id1", "adzuna_app_key": "secret1", "jooble_api_key": "secret2", "reed_api_key": "secret3"}


def test_keyed_feeds_run_only_when_their_keys_are_set():
    assert {f.key for f in js.ready_feeds({})}.isdisjoint({"adzuna", "jooble", "reed"})
    assert {"adzuna", "jooble", "reed"} <= {f.key for f in js.ready_feeds(KEYS)}
    assert "adzuna" not in {f.key for f in js.ready_feeds({"adzuna_app_id": "id1"})}  # both keys needed


def test_adzuna_searches_each_country_and_keeps_keys_out_of_the_cache(web):
    base = "https://api.adzuna.com/v1/api/jobs/{}/search/1?app_id=id1&app_key=secret1&what_phrase=Product%20Designer&results_per_page=50&content-type=application/json"
    web[base.format("ca")] = {"results": [{"id": "9", "title": "<strong>Product</strong> Designer", "company": {"display_name": "Maple"},
                                           "location": {"display_name": "Toronto, Ontario"}, "redirect_url": "https://adzuna/9", "description": "Design"}]}
    web[base.format("gb")] = {"results": []}
    cache = MemoryCache()
    jobs = js.fetch_feed("adzuna", js.Search(ROLES, ["Canada", "UK", "Remote"], KEYS), cache)
    assert [(j["title"], j["company"], j["location"], j["source"]) for j in jobs] == [("Product Designer", "Maple", "Toronto, Ontario", "Adzuna")]
    assert not any("secret" in key for key in cache.rows)


def test_adzuna_needs_a_country():
    with pytest.raises(js.SourceError, match="country"):
        js.fetch_feed("adzuna", js.Search(ROLES, ["Remote"], KEYS))



def test_adzuna_falls_back_to_the_users_country(web):
    url = "https://api.adzuna.com/v1/api/jobs/us/search/1?app_id=id1&app_key=secret1&what_phrase=Product%20Designer&results_per_page=50&content-type=application/json"
    web[url] = {"results": []}
    assert js.fetch_feed("adzuna", js.Search(ROLES, ["Remote"], KEYS, home="United States")) == []
    assert web["calls"][0][1] == url


def test_jooble_posts_a_search_per_place(web):
    web["https://jooble.org/api/secret2"] = {"jobs": [{"id": 3, "title": "Product Designer", "company": "Acme", "location": "Toronto, ON",
                                                       "link": "https://jooble/3", "snippet": "<b>Figma</b>"}]}
    jobs = js.fetch_feed("jooble", js.Search(ROLES, ["Toronto", "Remote"], KEYS), MemoryCache())
    assert [(j["job_id"], j["description"]) for j in jobs] == [("jooble-3", "Figma")]
    assert web["calls"] == [("POST", "https://jooble.org/api/secret2", {"keywords": "Product Designer", "location": "Toronto"})]


def test_reed_runs_only_for_uk_places(web):
    url = "https://www.reed.co.uk/api/1.0/search?keywords=Product%20Designer&resultsToTake=100&locationName=London"
    web[url] = {"results": [{"jobId": 1, "jobTitle": "Product Designer", "employerName": "Tea Co", "locationName": "London",
                             "jobUrl": "https://reed/1", "jobDescription": "Design"}]}
    assert js.fetch_feed("reed", js.Search(ROLES, ["Canada"], KEYS)) == [] and web["calls"] == []
    jobs = js.fetch_feed("reed", js.Search(ROLES, ["London", "Remote"], KEYS))
    assert [j["company"] for j in jobs] == ["Tea Co"]


def test_a_refused_key_is_reported(monkeypatch):
    class Refused:
        status_code, ok = 401, False

    monkeypatch.setattr(js.requests, "request", lambda *a, **k: Refused())
    with pytest.raises(js.SourceError, match="refused the API key"):
        js.get_json("https://www.reed.co.uk/api/1.0/search", auth=("k", ""))


def test_a_key_refused_in_the_address_is_reported_without_the_key(monkeypatch):
    class Refused:
        status_code, ok = 401, False

    monkeypatch.setattr(js.requests, "request", lambda *a, **k: Refused())
    with pytest.raises(js.SourceError, match="api.adzuna.com refused the API key") as error:
        js.fetch_feed("adzuna", js.Search(ROLES, ["Canada"], KEYS))
    assert "secret" not in str(error.value)
