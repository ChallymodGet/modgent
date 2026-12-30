"""
Renders the daily email's images to PNG (mail apps such as Gmail don't show SVG).

    python scripts/make_email_images.py

Writes frontend/public/email/*.png, which the site serves at /email/*.png and
src/api/digest.py links to. Needs Playwright's Chromium (python -m playwright install chromium).
Images are drawn at twice their size in the email so they stay sharp on high-density screens.
"""
import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LOGOS = ROOT / "frontend" / "public" / "Logos"
OUT = ROOT / "frontend" / "public" / "email"

ACCENT = "#7C3AED"
SOFT = "#A78BFA"
CHARCOAL = "#0F172A"

# Lucide icons, the set the app uses (frontend: lucide-react).
ICONS = {
    "discover": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "apply": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
             '<path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "grow": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
}


def svg_uri(name: str) -> str:
    """A logo as a data URI: a page set from a string can't load local files."""
    return "data:image/svg+xml;base64," + base64.b64encode((LOGOS / name).read_bytes()).decode()


PAGE = """<!doctype html><html><head><style>
  html, body {{ margin: 0; background: transparent; }}
  #shot {{ display: inline-block; }}
</style></head><body><div id="shot">{body}</div></body></html>"""

# 600x200 in the email. A dark panel with a soft purple sweep, as on the brand sheet's dark lockup.
HERO = f"""
<div style="position:relative;width:1200px;height:400px;overflow:hidden;font-family:Inter,Segoe UI,Arial,sans-serif;
            background:radial-gradient(ellipse 720px 520px at 92% 115%, rgba(124,58,237,.95), rgba(124,58,237,0) 70%),
                       radial-gradient(ellipse 560px 380px at 70% -20%, rgba(109,40,217,.55), rgba(109,40,217,0) 70%),
                       {CHARCOAL}">
  <div style="position:absolute;left:-200px;top:250px;width:1700px;height:700px;border-radius:50%;
              border-top:3px solid rgba(167,139,250,.5);transform:rotate(-8deg)"></div>
  <div style="position:absolute;left:-200px;top:292px;width:1700px;height:700px;border-radius:50%;
              border-top:2px solid rgba(167,139,250,.22);transform:rotate(-8deg)"></div>
  <img src="{svg_uri('Dark-background logo.svg')}" style="position:absolute;left:80px;top:92px;width:560px">
  <div style="position:absolute;left:84px;top:270px;color:#E2E8F0;font-size:40px;font-weight:600;letter-spacing:-.5px">
    More opportunity. <span style="color:{SOFT}">Less effort.</span>
  </div>
</div>"""


def icon(paths: str) -> str:
    """48x48 in the email: the icon in white on a brand-purple tile."""
    return f"""
<div style="width:96px;height:96px;border-radius:24px;background:{ACCENT};display:flex;align-items:center;
            justify-content:center">
  <svg xmlns="http://www.w3.org/2000/svg" width="52" height="52" viewBox="0 0 24 24" fill="none" stroke="#fff"
       stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>
</div>"""


MARK = f'<img src="{svg_uri("Icon mark.svg")}" style="width:64px;height:64px;display:block">'


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    shots = {"hero": HERO, "mark": MARK, **{name: icon(paths) for name, paths in ICONS.items()}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=1)
        for name, body in shots.items():
            page.set_content(PAGE.format(body=body))
            page.wait_for_load_state("networkidle")
            page.locator("#shot").screenshot(path=str(OUT / f"{name}.png"), omit_background=True)
            print("wrote", OUT / f"{name}.png")
        browser.close()


if __name__ == "__main__":
    main()
