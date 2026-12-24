"""
Makes the Chrome Web Store images from the real extension: the filler runs on
a made-up application form with the test profile from extension/field-cases.json,
and the popup is drawn beside it with what the filler reported.

    python docs/chrome-web-store/make_images.py

Writes screenshot-1-fill.png, screenshot-2-save.png and screenshot-3-connect.png
(1280x800) and promo-small.png (440x280) next to this file. Needs Playwright's
Chromium (python -m playwright install chromium). Nothing is sent anywhere.
"""
import base64
import json
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
EXTENSION = HERE.parents[1] / "extension"
PDF = base64.b64encode(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n").decode()

# A made-up company and job. The page is drawn to look like a generic careers site, not any real one.
FORM = """<!doctype html><html><head><meta charset="utf-8"><title>Senior Product Designer · Northwind Labs</title>
<style>
  body { margin: 0; font: 14px/1.5 Inter, "Segoe UI", system-ui, sans-serif; color: #1f2937; background: #f6f7f9; }
  .bar { height: 44px; background: #fff; border-bottom: 1px solid #e5e7eb; display: flex; align-items: center; padding: 0 28px; gap: 10px; }
  .logo { width: 22px; height: 22px; border-radius: 6px; background: #0f766e; }
  .bar b { font-size: 15px; }
  main { max-width: 760px; margin: 22px 0 0 64px; background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 22px 28px; }
  h1 { font-size: 20px; margin: 0; } .meta { color: #6b7280; margin: 2px 0 16px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; }
  label { display: block; font-size: 12px; font-weight: 600; color: #374151; margin-bottom: 4px; }
  input[type=text], input[type=email], input[type=tel], input[type=url], select, textarea {
    width: 100%; box-sizing: border-box; border: 1px solid #d1d5db; border-radius: 8px; padding: 7px 10px; font: inherit; background: #fff; }
  textarea { height: 54px; resize: none; }
  .full { grid-column: 1 / -1; } .radios { display: flex; gap: 18px; font-size: 13px; } .radios label { display: inline; font-weight: 400; }
  .submit { margin-top: 16px; background: #0f766e; color: #fff; border: 0; border-radius: 8px; padding: 9px 18px; font: inherit; font-weight: 600; }
</style></head><body>
<div class="bar"><span class="logo"></span><b>Northwind Labs</b><span style="color:#6b7280">Careers</span></div>
<main>
  <h1>Senior Product Designer</h1><p class="meta">London or Remote (UK) · Full time</p>
  <form class="grid" onsubmit="return false">
    <div><label for="fn">First name *</label><input id="fn" type="text" required></div>
    <div><label for="ln">Last name *</label><input id="ln" type="text" required></div>
    <div><label for="em">Email *</label><input id="em" type="email" required></div>
    <div><label for="ph">Phone</label><input id="ph" type="tel"></div>
    <div><label for="li">LinkedIn profile</label><input id="li" type="url"></div>
    <div><label for="pf">Portfolio</label><input id="pf" type="url"></div>
    <div><label for="loc">Current location *</label><input id="loc" type="text" required></div>
    <div><label for="cv">Resume / CV *</label><input id="cv" type="file" required></div>
    <div><label for="auth">Are you legally authorized to work in the UK? *</label>
      <select id="auth" required><option value="">Select…</option><option>Yes</option><option>No</option></select></div>
    <div><label>Will you now or in the future require sponsorship? *</label>
      <div class="radios"><span><input type="radio" name="sp" id="sp1" required><label for="sp1">Yes</label></span>
      <span><input type="radio" name="sp" id="sp2"><label for="sp2">No</label></span></div></div>
    <div><label for="hh">How did you hear about us?</label><input id="hh" type="text"></div>
    <div><label for="sal">Salary expectation</label><input id="sal" type="text"></div>
    <div class="full"><label for="why">Why do you want to join Northwind Labs? *</label><textarea id="why" required></textarea></div>
    <div class="full"><button class="submit" type="submit">Submit application</button></div>
  </form>
</main></body></html>"""

POPUP_FRAME = """<iframe id="popup" style="position:fixed; top:8px; right:16px; width:352px; height:{height}px; border:0;
  border-radius:10px; box-shadow:0 12px 40px rgba(0,0,0,.22), 0 0 0 1px rgba(0,0,0,.06); background:#fff"></iframe>"""


def popup_html(section: str, result: str = "") -> str:
    """The real popup.html in one of its states, with its script left out so it draws without the extension."""
    page = (EXTENSION / "popup.html").read_text(encoding="utf-8")
    page = page.replace('<script src="popup.js"></script>', "")
    page = page.replace("<head>", f'<head><base href="{EXTENSION.as_uri()}/">', 1)
    page = page.replace('<span id="status" class="status">Checking…</span>',
                        '<span id="status" class="status ok">Connected</span>' if section == "connected"
                        else '<span id="status" class="status">Not connected</span>')
    page = page.replace(f'<section id="{section}" hidden>', f'<section id="{section}">')
    if result:
        page = page.replace('<section id="result" hidden aria-live="polite"></section>',
                            f'<section id="result" aria-live="polite">{result}</section>')
    return page


def listed(title: str, items) -> str:
    return f"<h2>{escape(title)}</h2><ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>" if items else ""


def show_popup(page, html: str, height: int) -> None:
    page.evaluate("([frame, html]) => { document.body.insertAdjacentHTML('beforeend', frame); document.getElementById('popup').srcdoc = html; }",
                  [POPUP_FRAME.format(height=height), html])
    page.wait_for_timeout(400)


def main() -> None:
    data = json.loads((EXTENSION / "field-cases.json").read_text(encoding="utf-8"))["data"]
    data["cv"] = {"name": "Ada Lovelace CV.pdf", "base64": PDF}
    form_file = HERE / "_form.html"
    form_file.write_text(FORM, encoding="utf-8")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 800})

            # 1. Filling a form.
            page.goto(form_file.as_uri())
            page.add_script_tag(path=str(EXTENSION / "filler.js"))
            result = page.evaluate("(d) => ModGentFiller.fill(d)", data)
            filled = f"<p>Filled {len(result['filled'])} fields. Check them before you submit.</p>"
            show_popup(page, popup_html("connected", filled + listed("Needs you (outlined in purple)", result["needsYou"])
                                        + listed("Filled (outlined in green)", result["filled"])), 530)
            page.screenshot(path=str(HERE / "screenshot-1-fill.png"))

            # 2. Saving the answers the user typed.
            page.goto(form_file.as_uri())
            page.add_script_tag(path=str(EXTENSION / "filler.js"))
            page.evaluate("(d) => ModGentFiller.fill(d)", data)
            page.fill("#why", "Your design team ships to millions of people, and I want to help shape that work.")
            show_popup(page, popup_html("connected", "<p>Saved 1 answer. You'll find them under Remembered answers in ModGent.</p>"), 330)
            page.screenshot(path=str(HERE / "screenshot-2-save.png"))

            # 3. Before connecting.
            page.goto(form_file.as_uri())
            show_popup(page, popup_html("disconnected"), 250)
            page.screenshot(path=str(HERE / "screenshot-3-connect.png"))

            # Small promo tile.
            icon = base64.b64encode((EXTENSION / "icons" / "icon-128.png").read_bytes()).decode()
            tile = browser.new_page(viewport={"width": 440, "height": 280})
            tile.set_content(f"""<body style="margin:0;width:440px;height:280px;display:flex;align-items:center;gap:22px;padding:0 34px;
              box-sizing:border-box;background:linear-gradient(135deg,#7C3AED,#5B21B6);color:#fff;font-family:Inter,'Segoe UI',sans-serif">
              <img src="data:image/png;base64,{icon}" width="88" height="88" style="border-radius:20px;background:#fff;padding:6px">
              <div><div style="font-size:30px;font-weight:700;letter-spacing:-.5px">ModGent</div>
              <div style="font-size:16px;line-height:1.35;margin-top:6px;opacity:.92">Fills job applications<br>from your profile.<br>You click Submit.</div></div></body>""")
            tile.screenshot(path=str(HERE / "promo-small.png"))
            browser.close()
    finally:
        form_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
