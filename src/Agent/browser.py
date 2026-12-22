from src.api.config import settings


async def open_browser(playwright, *, headless=True, user_data_dir=None, offscreen=False):
    """
    Persistent Edge context, shared by discovery and applying.
    Discovery passes the signed-out search profile; applying uses the saved
    login profile in a visible window.
    """
    args = ["--disable-blink-features=AutomationControlled"]
    if offscreen:
        args += ["--window-position=-2400,-2400", "--window-size=1280,900"]
    kwargs = dict(
        user_data_dir=user_data_dir or settings.browser_profile_path,
        headless=headless,
        channel=settings.browser_channel,
        args=args,
    )
    if not headless:
        kwargs["ignore_default_args"] = ["--enable-automation"]
    context = await playwright.chromium.launch_persistent_context(**kwargs)
    page = context.pages[0] if context.pages else await context.new_page()
    return context, page
