"""
Real-browser tests: headless Chromium drives local fixture pages through the
same form-filling and page-advancing code used on live applications. Only the
AI draft (Ollama) is stubbed. Nothing here touches the network.
"""
import asyncio

import pytest
from sqlmodel import select

from src.Agent import answer_generator
from src.Agent.application_runner import advance_application
from src.Agent.form_filler import (
    apply_final_answers_to_page,
    fill_known_fields,
    harvest_user_filled_fields,
    unanswered_required,
)
from src.api.models import ApplicationAnswer, Job, LearnedAnswer

playwright_api = pytest.importorskip("playwright.async_api")

pytestmark = pytest.mark.browser

BASE = "https://apply.test"

CONTACT = {
    "name": "Ada Lovelace",
    "email": "ada@example.com",
    "phone": "+10000000000",
    "linkedin_url": "",
    "portfolio_url": "",
    "location": "London",
    "country": "United Kingdom",
}
RECURRING = {"sponsorship_required": "No", "years_experience": "5"}


def page_html(body: str) -> str:
    return f"<!doctype html><html><body><main><form onsubmit='return false'>{body}</form></main></body></html>"


STEP_ONE = page_html("""
  <div><label for="first_name">First name</label><input id="first_name" type="text"></div>
  <div><label for="email">Email</label><input id="email" type="email"></div>
  <div><label for="phone">Phone</label><input id="phone" type="tel"></div>
  <div><label for="region">State / Province</label><input id="region" type="text"></div>
  <div><label for="sponsor">Will you require visa sponsorship?</label>
    <select id="sponsor"><option value="">Select...</option><option>Yes</option><option>No</option></select></div>
  <div><label for="statement">Personal statement</label><textarea id="statement"></textarea></div>
  <div><label for="ds">Describe your experience with design systems</label><input id="ds" type="text"></div>
  <button type="button" onclick="location.href='/step-two'">Next</button>
""")

# Same as STEP_ONE minus the dropdown: a page where the agent picked a dropdown
# value always pauses so the user can confirm it.
WALK_STEP_ONE = STEP_ONE.replace(
    '''  <div><label for="sponsor">Will you require visa sponsorship?</label>
    <select id="sponsor"><option value="">Select...</option><option>Yes</option><option>No</option></select></div>
''', "")

FINAL_STEP = page_html("""
  <div><label for="city">City</label><input id="city" type="text"></div>
  <div><label for="years">How many years of experience do you have?</label><input id="years" type="text"></div>
  <button type="submit" onclick="window.submitted = true">Submit application</button>
""")

REQUIRED_STEP = page_html("""
  <div><label for="notice">What is your notice period?</label><input id="notice" type="text" required></div>
  <div><label for="city">City</label><input id="city" type="text"></div>
  <button type="submit" onclick="window.submitted = true">Submit application</button>
""")


def run_in_browser(pages: dict, scenario):
    """Serves `pages` (path -> html) under BASE and runs `scenario(page)` in headless Chromium."""

    async def main():
        async with playwright_api.async_playwright() as p:
            try:
                browser = await p.chromium.launch()
            except Exception as error:  # browsers not installed
                pytest.skip(f"Chromium is not installed: {error}")
            page = await browser.new_page()

            async def serve(route):
                path = route.request.url.removeprefix(BASE) or "/"
                if path in pages:
                    await route.fulfill(status=200, content_type="text/html", body=pages[path])
                else:
                    await route.fulfill(status=404, body="not found")

            await page.route(f"{BASE}/**", serve)
            await page.goto(f"{BASE}/")
            try:
                return await scenario(page)
            finally:
                await browser.close()

    return asyncio.run(main())


async def values(page, *ids):
    return {i: await page.locator(f"#{i}").input_value() for i in ids}


@pytest.fixture
def no_ai(monkeypatch):
    drafts = []

    def fake_draft(question, job, summary):
        drafts.append(question)
        return "Drafted answer"

    monkeypatch.setattr(answer_generator, "generate_application_answer", fake_draft)
    return drafts


@pytest.fixture
def job(session):
    row = Job(job_id="j1", title="Designer", company="Acme", location="Remote", url=f"{BASE}/",
              description="Design things.", match_score=80, source="test")
    session.add(row)
    session.commit()
    return row


def test_fills_known_fields_and_leaves_the_rest_alone(session):
    async def scenario(page):
        await fill_known_fields(page, CONTACT, RECURRING, session=session)
        return await values(page, "first_name", "email", "phone", "region", "sponsor", "statement", "ds")

    filled = run_in_browser({"/": STEP_ONE}, scenario)

    assert filled == {
        "first_name": "Ada",
        "email": "ada@example.com",
        "phone": "+10000000000",
        "region": "London",
        "sponsor": "No",
        "statement": "",  # not a location field
        "ds": "",  # open-ended, not years of experience
    }


def test_optional_protected_fields_are_left_blank(session, job, no_ai):
    html = page_html("""
      <div><label for="gender">Gender</label>
        <select id="gender"><option value="">Select...</option><option>Female</option><option>Male</option></select></div>
      <div><label for="city">City</label><input id="city" type="text"></div>
      <button type="submit" onclick="window.submitted = true">Submit application</button>
    """)

    async def scenario(page):
        outcome = await advance_application(page, job, "summary", CONTACT, RECURRING, "", session)
        return outcome, await page.locator("#gender").input_value(), await page.evaluate("window.submitted === true")

    outcome, gender, submitted = run_in_browser({"/": html}, scenario)

    assert (outcome, gender, submitted) == ("review", "", False)


def test_required_blank_is_reported(session):
    async def scenario(page):
        return await unanswered_required(page)

    blockers = run_in_browser({"/": REQUIRED_STEP}, scenario)

    assert [b["question"] for b in blockers] == ["What is your notice period?"]


def test_reviewed_answers_are_typed_into_the_matching_textarea():
    html = page_html('<div><label for="why">Why do you want to work here?</label><textarea id="why"></textarea></div>')

    async def scenario(page):
        result = await apply_final_answers_to_page(page, [("Why do you want to work here?", "The mission.")])
        return result, await page.locator("#why").input_value()

    result, typed = run_in_browser({"/": html}, scenario)

    assert typed == "The mission."
    assert "Why do you want to work here?" in result["applied"]


def test_answers_the_user_typed_are_learned(session):
    html = page_html('<div><label for="notice">What is your notice period?</label><input id="notice" type="text"></div>'
                     '<div><label for="email">Email</label><input id="email" type="email" value="ada@example.com"></div>')

    async def scenario(page):
        await page.fill("#notice", "Two weeks")
        return await harvest_user_filled_fields(page, CONTACT, RECURRING, session)

    assert run_in_browser({"/": html}, scenario) == 1
    learned = session.exec(select(LearnedAnswer)).all()
    # The key is the field's whole identifier text; lookups later match by containment.
    assert len(learned) == 1
    assert "what is your notice period?" in learned[0].question_key
    assert learned[0].answer == "Two weeks"


def test_walks_to_the_final_page_and_stops_before_submit(session, job, no_ai):
    async def scenario(page):
        outcome = await advance_application(page, job, "summary", CONTACT, RECURRING, "", session)
        return outcome, page.url, await page.evaluate("window.submitted === true"), await values(page, "city", "years")

    outcome, url, submitted, final_values = run_in_browser({"/": WALK_STEP_ONE, "/step-two": FINAL_STEP}, scenario)

    assert outcome == "review"
    assert url == f"{BASE}/step-two"
    assert submitted is False, "the agent must never click Submit"
    assert final_values == {"city": "London", "years": "5"}
    assert no_ai == ["personal statement"]  # the AI gets the clean question, not repeated clues
    session.expire_all()
    assert session.get(Job, "j1").status == "Pending Review"


def test_pauses_to_confirm_a_dropdown_the_agent_picked(session, job, no_ai):
    async def scenario(page):
        return await advance_application(page, job, "summary", CONTACT, RECURRING, "", session)

    assert run_in_browser({"/": STEP_ONE}, scenario) == "needs_you"
    row = session.exec(select(ApplicationAnswer).where(ApplicationAnswer.job_id == "j1")).one()
    assert (row.question, row.draft_answer, row.kind) == ("Will you require visa sponsorship?", "No", "select")


def test_pauses_for_a_required_blank_without_submitting(session, job, no_ai):
    async def scenario(page):
        outcome = await advance_application(page, job, "summary", CONTACT, RECURRING, "", session)
        return outcome, await page.evaluate("window.submitted === true")

    outcome, submitted = run_in_browser({"/": REQUIRED_STEP}, scenario)

    assert (outcome, submitted) == ("needs_you", False)
    questions = session.exec(select(ApplicationAnswer.question).where(ApplicationAnswer.job_id == "j1")).all()
    assert questions == ["What is your notice period?"]
    session.expire_all()
    assert session.get(Job, "j1").status == "Needs you"


def upload_step(inside: str) -> str:
    """A Greenhouse-style resume upload; `inside` is what the site shows in it."""
    return page_html(f"""
      <div role="group" aria-labelledby="up" class="file-upload">
        <div id="up">Resume/CV</div>
        <div>{inside}<p class="file-upload__filetypes">Accepted file types: pdf, doc, docx</p></div>
        <label for="resume">Resume</label><input id="resume" type="file">
      </div>
    """)


@pytest.mark.parametrize("shown, attached", [
    ('<p>Ada Resume 2026.pdf</p><button type="button" aria-label="Remove file">x</button>', False),
    ("", True),
])
def test_cv_is_attached_only_when_the_site_has_none(session, tmp_path, shown, attached):
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4\n%%EOF\n")

    async def scenario(page):
        result = await fill_known_fields(page, CONTACT, RECURRING, session=session, cv_path=str(cv), cv_name="Ada CV.pdf")
        count = await page.locator("#resume").evaluate("el => el.files.length")
        return result, count

    result, count = run_in_browser({"/": upload_step(shown)}, scenario)
    assert count == (1 if attached else 0)
    if not attached:
        assert any("kept Ada Resume 2026.pdf" in line for line in result["filled"])


# --- Markup from other application systems (shapes copied from live forms) ---

LEVER_STEP = page_html("""
  <ul>
    <li class="application-question custom-question"><div>
      <div class="application-label"><div class="text">Are you legally authorized to work in the country for which you are applying?<span class="required">&#10033;</span></div></div>
      <div class="application-field"><ul data-qa="multiple-choice">
        <li><label><input type="radio" name="cards[a][field0]" value="Yes" required><span>Yes</span></label></li>
        <li><label><input type="radio" name="cards[a][field0]" value="No" required><span>No</span></label></li>
      </ul></div>
    </div></li>
    <li class="application-question custom-question"><div>
      <div class="application-label"><div class="text">Please tell us how you heard about this opportunity.<span class="required">&#10033;</span></div></div>
      <div class="application-field"><select name="cards[b][field0]" required>
        <option value="">Select...</option><option>Glassdoor</option><option>LinkedIn job posting</option></select></div>
    </div></li>
    <li class="application-question custom-question"><div>
      <div class="application-label"><div class="text">Why do you want to work here?<span class="required">&#10033;</span></div></div>
      <div class="application-field"><textarea name="cards[c][field0]" required></textarea></div>
    </div></li>
  </ul>
""")


def test_lever_questions_written_above_their_fields(session):
    recurring = {**RECURRING, "work_authorization": "Yes", "how_heard": "LinkedIn job posting"}

    async def scenario(page):
        await fill_known_fields(page, CONTACT, recurring, session=session)
        blockers = await unanswered_required(page)
        return (
            await page.locator("input[value='Yes']").is_checked(),
            await page.locator("select").input_value(),
            [b["question"] for b in blockers],
        )

    authorized, heard, blockers = run_in_browser({"/": LEVER_STEP}, scenario)
    assert authorized and heard == "LinkedIn job posting"
    # Picked choices are listed to confirm; every question is named as written, without the ✱.
    assert blockers == [
        "Please tell us how you heard about this opportunity.",
        "Are you legally authorized to work in the country for which you are applying?",
        "Why do you want to work here?",
    ]


def test_ashby_cv_goes_to_the_labelled_resume_field(session, tmp_path):
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4\n%%EOF\n")
    step = page_html("""
      <div class="autofill"><input type="file" id="autofill"><h3>Autofill from resume</h3>
        <p>Upload your resume here to autofill key application fields.</p></div>
      <div><label for="resume">Resume</label><input id="resume" type="file" required></div>
    """)

    async def scenario(page):
        await fill_known_fields(page, CONTACT, RECURRING, session=session, cv_path=str(cv), cv_name="Ada CV.pdf")
        return [await page.locator(f"#{i}").evaluate("el => el.files.length") for i in ("autofill", "resume")]

    assert run_in_browser({"/": step}, scenario) == [0, 1]


def test_workable_radios_drawn_by_the_site_are_selected(session):
    # Workable hides the real radio, keeps its own selected state, and ignores clicks on the hidden input.
    step = page_html("""
      <span id="q"><strong>Are you eligible to work in the country you are applying?</strong></span>
      <fieldset role="radiogroup" aria-labelledby="q">
        <div role="radio" aria-checked="false" id="yes" onclick="this.setAttribute('aria-checked', 'true')">
          <label><input type="radio" name="CA_1" value="true" aria-hidden="true" style="opacity:0;width:0;height:0"
                        onclick="event.preventDefault()"><span>YES</span></label></div>
        <div role="radio" aria-checked="false">
          <label><input type="radio" name="CA_1" value="false" aria-hidden="true" style="opacity:0;width:0;height:0"
                        onclick="event.preventDefault()"><span>NO</span></label></div>
      </fieldset>
    """)

    async def scenario(page):
        await fill_known_fields(page, CONTACT, {"work_authorization": "YES"}, session=session)
        return await page.locator("#yes").get_attribute("aria-checked")

    assert run_in_browser({"/": step}, scenario) == "true"


def test_cookie_banner_and_hidden_dropdown_inputs_are_left_alone(session):
    # Lever's cookie banner is role="dialog" but holds no fields; Greenhouse keeps a hidden
    # required input under each dropdown that must never be typed into.
    step = page_html("""
      <div role="dialog" class="cc-window"><span>This website uses cookies.</span><a>accept</a></div>
      <div><div>Location (City)</div>
        <div><input id="standin" required tabindex="-1" aria-hidden="true" style="width:1px;height:1px"></div></div>
      <div><label for="notice">What is your notice period?</label><input id="notice" type="text" required></div>
    """)

    async def scenario(page):
        await fill_known_fields(page, CONTACT, RECURRING, session=session)
        blockers = await unanswered_required(page)
        return await page.locator("#standin").input_value(), [b["question"] for b in blockers]

    standin, blockers = run_in_browser({"/": step}, scenario)
    assert standin == ""
    assert blockers == ["What is your notice period?"]


def test_a_dropdown_that_searches_as_you_type_gets_the_matching_place(session):
    # Ashby and Greenhouse fill a location list only after letters are typed.
    step = page_html("""
      <div><label>Where are you currently located?</label>
        <div><input id="where" role="combobox" aria-autocomplete="list" placeholder="Start typing..."
                    oninput="setTimeout(() => {
                      const list = document.getElementById('places');
                      list.innerHTML = this.value ? '<div role=option>Toronto, Ontario, Canada</div><div role=option>Torino, Italy</div>' : '';
                      list.querySelectorAll('[role=option]').forEach((o) => o.onclick = () => { this.value = o.textContent; list.innerHTML = ''; });
                    }, 200)">
          <div id="places" role="listbox"></div></div></div>
    """)

    async def scenario(page):
        await fill_known_fields(page, {**CONTACT, "location": "Toronto"}, RECURRING, session=session)
        return await page.locator("#where").input_value()

    assert run_in_browser({"/": step}, scenario) == "Toronto, Ontario, Canada"


def test_lever_location_is_picked_from_its_suggestions(session):
    # Lever keeps a location only when a suggestion is clicked; typing alone is wiped on blur.
    step = page_html("""
      <label><div class="application-label">Current location</div>
        <div class="application-field">
          <input id="location-input" name="location" type="text" required
                 oninput="const box = this.parentElement.querySelector('.dropdown-results');
                          setTimeout(() => { box.innerHTML = this.value ? '<div>Toronto, ON, CAN</div><div>Toronto, OH, USA</div>' : '';
                            [...box.children].forEach((o) => o.onclick = () => {
                              this.value = o.textContent; document.getElementById('selected-location').value = o.textContent; box.innerHTML = ''; });
                          }, 150)">
          <input id="selected-location" type="hidden" name="selectedLocation">
          <div class="dropdown-container"><div class="dropdown-results"></div></div>
        </div></label>
    """)

    async def scenario(page):
        await fill_known_fields(page, {**CONTACT, "location": "Toronto"}, RECURRING, session=session)
        return await page.locator("#selected-location").input_value()

    assert run_in_browser({"/": step}, scenario) == "Toronto, ON, CAN"


def test_review_shows_a_dropdowns_full_choice_not_its_short_display(session):
    # Greenhouse's phone country shows "+44" once picked; its list marks "United Kingdom +44" selected.
    step = page_html("""
      <div><label for="country">Country</label>
        <div class="select__control"><div class="select__single-value">+44</div>
          <input id="country" role="combobox" aria-controls="country-list" aria-required="true"
                 onclick="document.getElementById('country-list').hidden = false"></div>
        <div id="country-list" role="listbox" hidden>
          <div role="option" aria-selected="false">United States +1</div>
          <div role="option" aria-selected="true">United Kingdom +44</div>
        </div></div>
    """)

    async def scenario(page):
        return {b["question"]: b["draft"] for b in await unanswered_required(page)}

    assert run_in_browser({"/": step}, scenario)["Country"] == "United Kingdom +44"
