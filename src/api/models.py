import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Dict, List, Optional

import sqlalchemy as sa
from pydantic import BaseModel, Field as PydanticField, StringConstraints
from sqlmodel import Field, Session, SQLModel, create_engine, select

from src.api.config import settings
from src.api.storage import cv_store

# The single user of a local install. Rows from before accounts existed
# belong to this user too, so local mode keeps working unchanged.
LOCAL_USER = "local"


def database_url() -> str:
    """Postgres when DATABASE_URL is set (hosted), otherwise the local SQLite file."""
    url = settings.database_url.strip()
    if not url:
        Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{settings.db_path}"
    # Providers hand out postgres:// or postgresql://; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


_url = database_url()
engine = create_engine(
    _url,
    echo=False,
    # Serverless instances sleep between requests; check a pooled connection before using it.
    pool_pre_ping=not _url.startswith("sqlite"),
)


def owner_field():
    return Field(default=LOCAL_USER, index=True)

# --- Models ---

# Every status a job can have. The agent sets the first four; the user sets the rest.
JOB_STATUSES = (
    "Not Reviewed",
    "Needs you",
    "Pending Review",
    "Ready to Submit",
    "Applied",
    "Interviewing",
    "Offer",
    "Ghosted",
)


class Job(SQLModel, table=True):
    __tablename__ = "jobs"

    # Globally unique. Local jobs keep the board's id; hosted jobs are
    # prefixed with their owner so two users can save the same posting.
    job_id: str = Field(primary_key=True)
    user_id: str = owner_field()
    title: str
    company: str
    location: str
    url: str
    description: str
    match_score: int
    source: str
    status: str = Field(default="Not Reviewed")
    date_added: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Task(SQLModel, table=True):
    __tablename__ = "tasks"

    task_id: str = Field(primary_key=True)
    user_id: str = owner_field()
    task_type: str  # 'discovery' or 'apply'
    status: str  # 'pending', 'running', 'completed', 'failed'
    job_id: Optional[str] = Field(default=None, foreign_key="jobs.job_id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    result: Optional[str] = None
    progress: Optional[str] = None


class ApplicationAnswer(SQLModel, table=True):
    __tablename__ = "answers"

    answer_id: Optional[int] = Field(default=None, primary_key=True)
    job_id: str = Field(foreign_key="jobs.job_id")
    question: str
    draft_answer: str
    final_answer: Optional[str] = None
    # Newline-separated options when the question is a choice (Yes/No, a dropdown).
    choices: Optional[str] = None
    # text, select, radio, or checkbox. Checkbox answers can contain more than one choice.
    kind: Optional[str] = None
    is_reviewed: bool = Field(default=False)


class LearnedAnswer(SQLModel, table=True):
    """
    An answer the user typed because the agent had no match for that
    question. The next application that asks the same thing is filled
    from this row instead of being left blank.
    """

    __tablename__ = "learned_answers"
    # One saved answer per question per user.
    __table_args__ = (sa.Index("uq_learned_answers_user_question", "user_id", "question_key", unique=True),)

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = owner_field()
    question_key: str = Field(index=True)
    question: str
    answer: str
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class WatchedCompany(SQLModel, table=True):
    """A company careers board the user follows. Scans read its open jobs through the board's API."""

    __tablename__ = "companies"
    __table_args__ = (sa.Index("uq_companies_user_board", "user_id", "provider", "slug", unique=True),)

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = owner_field()
    provider: str  # a key of job_sources.BOARDS
    slug: str  # the company's id on that board
    name: str
    added_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AiUsage(SQLModel, table=True):
    """
    One hosted AI draft. A row is written before the model is called, priced at
    the most the call could cost, so concurrent drafts can't overshoot the caps.
    The real cost replaces it when the answer comes back; a failed call removes it.
    """

    __tablename__ = "ai_usage"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = owner_field()
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    kind: str = ""  # "cover_letter" or "answer"
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class RateEvent(SQLModel, table=True):
    """One use of a rate-limited action (src/api/limits.py). Pruned after a day."""

    __tablename__ = "rate_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = owner_field()
    action: str = Field(index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)


class ExtensionToken(SQLModel, table=True):
    """
    The browser extension's key. Only its SHA-256 is stored; the key itself is
    shown once, when the user connects the extension. One per user: connecting
    again replaces it. It opens the /extension/* routes and nothing else.
    """

    __tablename__ = "extension_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = owner_field()
    token_hash: str = Field(index=True, unique=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_used_at: Optional[datetime] = None


class Event(SQLModel, table=True):
    """
    Usage and health counters for the admin panel: a visit, an extension fill,
    one job source's result in one scan, a daily email, a scheduled run.
    `detail` is short and never personal: a site's host name, a source's name,
    or a reason something failed. Nothing a user typed is ever stored here.
    """

    __tablename__ = "events"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = owner_field()
    kind: str = Field(index=True)
    detail: str = ""
    ok: bool = True
    count: int = 0
    note: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)


class SourceCache(SQLModel, table=True):
    """Recent answers from public job feeds, shared by all users so each feed is called sparingly."""

    __tablename__ = "source_cache"

    key: str = Field(primary_key=True)
    body: str = Field(sa_column=sa.Column(sa.Text, nullable=False))
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Profile(SQLModel, table=True):
    """
    One row per user: personal details, target-role preferences, recurring
    application answers, and where their CV is stored. Edited from the UI.
    """

    __tablename__ = "profile"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = Field(default=LOCAL_USER, unique=True, index=True)
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""
    location: str = ""
    country: str = ""
    job_search_location: str = "United States"
    # Places scans keep jobs from, comma separated ("Canada, Remote"). Empty keeps every place.
    scan_locations: str = ""
    target_roles: str = "Product Designer"
    min_match_score: int = 40
    # Email the jobs each daily scan finds to `email`. Opt-in.
    email_digest: bool = False
    recurring_answers_json: str = "{}"
    cv_path: str = ""
    cv_filename: str = ""
    cv_uploaded_at: Optional[datetime] = None
    # When this user first opened the app. Empty on profiles from before it was recorded.
    created_at: Optional[datetime] = Field(default_factory=lambda: datetime.now(timezone.utc))

    def recurring_answers(self) -> Dict[str, str]:
        try:
            return json.loads(self.recurring_answers_json) or {}
        except (TypeError, ValueError):
            return {}

    def set_recurring_answers(self, answers: Dict[str, str]) -> None:
        self.recurring_answers_json = json.dumps(answers or {})

    def has_cv(self) -> bool:
        return cv_store().exists(self.cv_path)


# --- API-facing schemas (not DB tables) ---


class RecurringAnswers(BaseModel):
    work_authorization: str = "Yes"
    sponsorship_required: str = "No"
    how_heard: str = "LinkedIn job posting"
    non_compete: str = "No"
    willing_to_relocate: str = "Open to remote and relocation"
    years_experience: str = ""
    salary_expectation: str = ""


ShortText = Annotated[str, StringConstraints(max_length=200)]
# Up to 30 saved answers, each a short key and an answer of a few paragraphs.
BoundedAnswers = Annotated[
    Dict[Annotated[str, StringConstraints(max_length=100)], Annotated[str, StringConstraints(max_length=2000)]],
    PydanticField(max_length=30),
]


class ProfileUpdate(BaseModel):
    """Bounded, so one account can't fill the database through its profile."""

    name: Optional[ShortText] = None
    email: Optional[ShortText] = None
    phone: Optional[Annotated[str, StringConstraints(max_length=50)]] = None
    linkedin_url: Optional[Annotated[str, StringConstraints(max_length=500)]] = None
    portfolio_url: Optional[Annotated[str, StringConstraints(max_length=500)]] = None
    location: Optional[ShortText] = None
    country: Optional[ShortText] = None
    job_search_location: Optional[ShortText] = None
    scan_locations: Optional[ShortText] = None
    target_roles: Optional[Annotated[str, StringConstraints(max_length=1000)]] = None
    min_match_score: Optional[Annotated[int, PydanticField(ge=0, le=100)]] = None
    email_digest: Optional[bool] = None
    recurring_answers: Optional[BoundedAnswers] = None


class ProfileOut(BaseModel):
    name: str
    email: str
    phone: str
    linkedin_url: str
    portfolio_url: str
    location: str
    country: str
    job_search_location: str
    scan_locations: str
    target_roles: str
    min_match_score: int
    email_digest: bool
    recurring_answers: Dict[str, str]
    cv_filename: str
    cv_uploaded_at: Optional[datetime]
    has_cv: bool


class AnswerUpdate(BaseModel):
    answer_id: int
    final_answer: str


def profile_to_out(profile: Profile) -> ProfileOut:
    return ProfileOut.model_validate({
        **profile.model_dump(),
        "recurring_answers": profile.recurring_answers(),
        "has_cv": profile.has_cv(),
    })


# --- Database Operations ---


def init_db(bind=None):
    bind = bind or engine
    SQLModel.metadata.create_all(bind)
    migrate(bind)


# Columns added after the first release, per table. create_all() never alters
# existing tables, so older databases get them here. Add-only: no data moves.
_ADDED_COLUMNS = {
    "tasks": {"job_id": "VARCHAR", "progress": "VARCHAR"},
    "answers": {"choices": "VARCHAR", "kind": "VARCHAR"},
    "profile": {
        "scan_locations": "VARCHAR NOT NULL DEFAULT ''",
        "email_digest": "BOOLEAN NOT NULL DEFAULT FALSE",
        "created_at": "TIMESTAMP",
    },
}
_OWNED_TABLES = ("jobs", "tasks", "learned_answers", "profile")


def migrate(bind) -> None:
    """Brings an existing database up to the current schema. Safe to run on every start."""
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    statements = []

    for table, columns in _ADDED_COLUMNS.items():
        if table not in tables:
            continue
        existing = {col["name"] for col in inspector.get_columns(table)}
        statements += [
            f"ALTER TABLE {table} ADD COLUMN {name} {kind}"
            for name, kind in columns.items()
            if name not in existing
        ]

    # Accounts: every row gets an owner; rows from before accounts belong to the local user.
    for table in _OWNED_TABLES:
        if table not in tables:
            continue
        existing = {col["name"] for col in inspector.get_columns(table)}
        if "user_id" not in existing:
            statements.append(f"ALTER TABLE {table} ADD COLUMN user_id VARCHAR NOT NULL DEFAULT '{LOCAL_USER}'")
        unique = table == "profile"
        statements.append(
            f"CREATE {'UNIQUE ' if unique else ''}INDEX IF NOT EXISTS ix_{table}_user_id ON {table} (user_id)"
        )

    # Saved answers used to be unique per question; now they're unique per user and question.
    if "learned_answers" in tables:
        indexes = {index["name"]: index for index in inspector.get_indexes("learned_answers")}
        old = indexes.get("ix_learned_answers_question_key")
        if old and old.get("unique"):
            statements += [
                "DROP INDEX ix_learned_answers_question_key",
                "CREATE INDEX ix_learned_answers_question_key ON learned_answers (question_key)",
            ]
        statements.append(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_learned_answers_user_question "
            "ON learned_answers (user_id, question_key)"
        )

    if statements:
        with bind.begin() as conn:
            for statement in statements:
                conn.execute(sa.text(statement))


def mark_interrupted_tasks() -> int:
    """Fails every task still pending or running. Call once at startup."""
    with Session(engine) as session:
        stuck = session.exec(select(Task).where(Task.status.in_(["pending", "running"]))).all()
        for task in stuck:
            task.status = "failed"
            task.result = "Interrupted because the server stopped. Run it again."
            task.updated_at = datetime.now(timezone.utc)
            session.add(task)
        session.commit()
        return len(stuck)


def get_session():
    with Session(engine) as session:
        yield session


def get_or_create_profile(session: Session, user_id: str = LOCAL_USER) -> Profile:
    """
    The user's Profile, created on first use. The local user is seeded from
    Settings (.env); hosted users start with only the generic defaults, so
    the operator's own details never leak into someone else's profile.
    """
    profile = session.exec(select(Profile).where(Profile.user_id == user_id)).first()
    if profile:
        return profile

    profile = Profile(
        user_id=user_id,
        job_search_location=settings.job_search_location,
        scan_locations=settings.scan_locations,
        target_roles=settings.target_roles,
        min_match_score=settings.min_match_score,
    )
    if user_id == LOCAL_USER:
        for field in ("name", "email", "phone", "linkedin_url", "portfolio_url", "location", "country"):
            setattr(profile, field, getattr(settings, field))
    profile.set_recurring_answers(settings.recurring_answers)
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile


def scoped_job_id(user_id: str, board_job_id: str) -> str:
    """Local jobs keep the board's id; other users' ids are prefixed so they never collide."""
    return board_job_id if user_id == LOCAL_USER else f"{user_id}:{board_job_id}"


def save_job(job_data: dict, score: int, user_id: str = LOCAL_USER):
    job_id = scoped_job_id(user_id, job_data["job_id"])
    with Session(engine) as session:
        if not session.get(Job, job_id):
            job = Job(
                job_id=job_id,
                user_id=user_id,
                title=job_data["title"],
                company=job_data["company"],
                location=job_data["location"],
                url=job_data["url"],
                description=job_data["description"],
                match_score=score,
                source=job_data.get("source", "Unknown"),
            )
            session.add(job)
            session.commit()
            session.refresh(job)
            return job
    return None


def update_job_status(job_id: str, status: str):
    with Session(engine) as session:
        job = session.get(Job, job_id)
        if job:
            job.status = status
            session.add(job)
            session.commit()
            session.refresh(job)
            return job
    return None


def query_jobs(session: Session, status: Optional[str] = None, user_id: str = LOCAL_USER) -> List[Job]:
    """The user's jobs, best match first, optionally limited to one status."""
    query = select(Job).where(Job.user_id == user_id).order_by(Job.match_score.desc())
    if status:
        query = query.where(Job.status == status)
    return session.exec(query).all()
