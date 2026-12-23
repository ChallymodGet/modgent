"""
Scans that run on their own, on Vercel. vercel.json lists this module under
`schedules`; Vercel imports it at build time and runs each @schedule function
as a private service with no public URL.

Daily rather than more often: feeds are cached for hours anyway, the Hobby
plan delays each run by up to 15 minutes, and company boards change slowly.
"""
from vercel.schedules import schedule

from src.api.discovery import scan_all_users
from src.api.models import init_db


@schedule(cron="0 6 * * *", name="daily-scan")
def daily_scan() -> None:
    init_db()
    for user_id, outcome in scan_all_users().items():
        print(f"{user_id}: {outcome}")
