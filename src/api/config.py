from pathlib import Path
from typing import Dict, List, Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root, computed relative to this file so the app is portable across
# machines/users instead of relying on a hardcoded absolute path.
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """
    Infrastructure defaults only. Personal/candidate information (name,
    contact details, recurring answers, CV, target roles, etc.) is NOT
    hardcoded here anymore — it lives in the `Profile` database row and is
    editable from the frontend (Settings/Lab page). These fields are used
    only to seed that row the very first time the app starts.
    """

    # Seed values for the first-run Profile row. Safe, generic defaults —
    # update them from the UI after first launch.
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""
    location: str = ""
    country: str = ""
    job_search_location: str = "United States"
    scan_locations: str = ""
    target_roles: str = "Product Designer"
    min_match_score: int = 40

    recurring_answers: Dict[str, str] = {
        "work_authorization": "Yes",
        "sponsorship_required": "No",
        "how_heard": "LinkedIn job posting",
        "non_compete": "No",
        "willing_to_relocate": "Open to remote and relocation",
        "years_experience": "",
        "salary_expectation": "",
    }

    # Storage locations — all relative to the project root so the app works
    # the same regardless of which machine/user account runs it.
    db_path: str = str(BASE_DIR / "jobs.db")
    uploads_dir: str = str(BASE_DIR / "data" / "cv")
    browser_profile_path: str = str(BASE_DIR / "browser_profile" / "app_session")
    # Separate from the logged-in apply profile. LinkedIn challenges that
    # saved login, and a signed-out profile can still read public listings.
    browser_search_profile_path: str = str(BASE_DIR / "browser_profile" / "search_session")
    # Discovery searches every board at once, and a browser profile folder can
    # only be open in one browser at a time, so each board gets its own.
    # Indeed keeps search_session so its cleared human check carries over.
    browser_linkedin_profile_path: str = str(BASE_DIR / "browser_profile" / "search_linkedin")
    browser_wellfound_profile_path: str = str(BASE_DIR / "browser_profile" / "search_wellfound")
    browser_channel: str = "msedge"

    # --- Deployment ---
    # "local": one person on their own machine, no sign-in, browser automation on.
    # "hosted": many signed-in users; automation runs in the browser extension instead.
    app_mode: Literal["local", "hosted"] = "local"
    # Postgres URL in hosted mode (set by the database integration). Empty means
    # the SQLite file at db_path.
    database_url: str = ""
    # Where uploaded CVs live: the uploads_dir folder, or private Vercel Blob.
    cv_storage: Literal["local", "blob"] = "local"

    # --- Sign-in (hosted mode) ---
    # The API accepts RS256 session tokens signed by the sign-in provider:
    # its JWKS URL, issuer, and the site origins allowed to use them.
    auth_jwks_url: str = ""
    auth_issuer: str = ""
    auth_authorized_parties: List[str] = []
    # Handed to the frontend so it can render sign-in. Public by design.
    auth_publishable_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "AUTH_PUBLISHABLE_KEY", "CLERK_PUBLISHABLE_KEY", "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY"
        ),
    )

    # --- AI drafts (hosted mode) ---
    # Local mode drafts with Ollama on the user's machine and costs nothing.
    # Hosted drafts go through Vercel AI Gateway and are capped twice: a monthly
    # dollar budget for the whole site (0 turns hosted drafting off), and a
    # number of drafts per user per day.
    ai_monthly_budget_usd: float = 0.0
    ai_daily_drafts_per_user: int = 10
    # A model ID from https://ai-gateway.vercel.sh/v1/models, and its prices in
    # US dollars per million tokens. Update the prices when you change the model.
    ai_model: str = "anthropic/claude-haiku-5.5"
    ai_input_usd_per_mtok: float = 0.10
    ai_output_usd_per_mtok: float = 0.50
    ai_gateway_url: str = "https://ai-gateway.vercel.sh/v1/chat/completions"
    # Optional. Without it, a Vercel deployment authenticates with its OIDC token.
    ai_gateway_api_key: str = ""

    # --- Job feeds that need a free API key ---
    # Each feed is skipped until its keys are set. Sign-up links: docs/hosting.md.
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    jooble_api_key: str = ""
    reed_api_key: str = ""

    # --- Daily email of new matches ---
    # Off until the key is set. The sender must be on a domain verified in
    # Resend; Resend's test sender only delivers to the Resend account's own address.
    resend_api_key: str = ""
    digest_from: str = "ModGent <onboarding@resend.dev>"
    # The link at the bottom of the email. Vercel sets the production domain for us.
    site_url: str = Field(default="", validation_alias=AliasChoices("SITE_URL", "VERCEL_PROJECT_PRODUCTION_URL"))

    # --- Admin panel (hosted mode) ---
    # Sign-in user ids (Clerk's "user_..." ids), comma separated, who may open
    # the Admin tab. Local mode's single user always can.
    admin_user_ids: str = ""
    # Lets the admin panel count sign-ups and list accounts. Set by the Clerk integration.
    clerk_secret_key: str = ""
    clerk_api_url: str = "https://api.clerk.com/v1"

    # --- Privacy notice ---
    # The address shown on /privacy.html for questions about personal data. Empty hides the line.
    privacy_contact: str = ""

    @property
    def feed_keys(self) -> Dict[str, str]:
        """The job-feed API keys that are set, by setting name."""
        names = ("adzuna_app_id", "adzuna_app_key", "jooble_api_key", "reed_api_key")
        return {name: getattr(self, name) for name in names if getattr(self, name)}

    @property
    def admins(self) -> List[str]:
        return [part.strip() for part in self.admin_user_ids.split(",") if part.strip()]

    @property
    def automation_enabled(self) -> bool:
        return self.app_mode == "local"

    def hosted_config_problems(self) -> List[str]:
        """What a hosted deployment is missing. Empty means it can start."""
        if self.app_mode != "hosted":
            return []
        problems = []
        if not self.database_url:
            problems.append("DATABASE_URL is not set (hosted mode needs Postgres, not the SQLite file).")
        if self.cv_storage != "blob":
            problems.append("CV_STORAGE must be 'blob' (function disks are temporary).")
        if not (self.auth_jwks_url and self.auth_issuer):
            problems.append("AUTH_JWKS_URL and AUTH_ISSUER are required to verify sign-ins.")
        return problems

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", populate_by_name=True, extra="ignore")


settings = Settings()
