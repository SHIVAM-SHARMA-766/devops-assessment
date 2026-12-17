from __future__ import annotations

import re

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth ----- #
class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=32)


class LoginIn(BaseModel):
    # Candidates sign in with all three. Administrators leave exam_code empty.
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)
    exam_code: str | None = Field(default=None, max_length=64)


class PublicRegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    # Required: an email address bounces silently, and a phone number is how a
    # panel actually reaches a fresher on interview day.
    phone: str = Field(min_length=6, max_length=32)
    exam_code: str = Field(min_length=1, max_length=64)
    # Chosen by the candidate, not issued. Nothing to lose before exam day.
    password: str = Field(min_length=8, max_length=128)
    # Answers to the exam's registration form, keyed by field key. A file field
    # holds the id of an upload made just before this call.
    form_values: dict[str, object] = Field(default_factory=dict)

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, value: str) -> str:
        """Accept the spellings people actually type; store one of them.

        `+91 98765 43210`, `098765-43210` and `9876543210` are the same number
        written by three different candidates. Separators are dropped and the
        country prefix is kept when it was given, so what the panel dials is
        consistent without anyone being told off for using spaces.
        """
        raw = (value or "").strip()
        plus = raw.startswith("+")
        digits = re.sub(r"\D", "", raw)
        if not 8 <= len(digits) <= 15:
            raise ValueError("Enter a phone number we can reach you on")
        return ("+" if plus else "") + digits

class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    phone: str | None = None
    candidate_id: str | None = None
    exam_id: int | None = None
    created_at: datetime


# ------------------------------------------------------------ questions ---- #
class OptionIn(BaseModel):
    text: str = Field(min_length=1)
    is_correct: bool = False


class OptionOut(ORMModel):
    id: int
    text: str
    position: int


class OptionAdminOut(OptionOut):
    is_correct: bool


class TestCaseIn(BaseModel):
    name: str = ""
    stdin: str = ""
    expected_stdout: str = ""
    is_hidden: bool = True
    weight: float = 1.0


class TestCaseOut(ORMModel):
    id: int
    name: str
    stdin: str
    expected_stdout: str
    is_hidden: bool
    weight: float


class AcceptedAnswerIn(BaseModel):
    value: str
    kind: Literal["text", "regex", "number"] = "text"
    # How far off a number may be and still be right. 0 means exactly.
    tolerance: float = Field(default=0.0, ge=0)


class QuestionIn(BaseModel):
    # Blank means "work one out from the first tag".
    code: str = Field(default="", max_length=64)
    type: Literal["mcq", "msq", "short", "practical", "programming"]
    difficulty: Literal["basic", "medium", "advanced"] = "basic"
    title: str = Field(min_length=3, max_length=255)
    body_md: str = ""
    hint: str | None = None
    marks: float = Field(default=1.0, gt=0)
    negative_marks: float = Field(default=0.0, ge=0)
    # When given, negative_marks is derived from it on save, so editing the
    # marks carries the penalty along instead of stranding it.
    negative_percent: float | None = Field(default=None, ge=0, le=100)
    expected_time_minutes: int | None = Field(default=None, ge=0, le=240)
    explanation: str | None = None
    snippet: str | None = None
    tags: list[str] = Field(default_factory=list)
    subject_id: int | None = None
    time_limit_seconds: int | None = None
    is_draft: bool = False

    # Either "text" or {"value": ..., "kind": "text" | "regex"}.
    accepted_answers: list[AcceptedAnswerIn | str] = Field(default_factory=list)
    case_sensitive: bool = False
    ignore_trailing_slash: bool = False
    collapse_whitespace: bool = True
    max_answer_length: int | None = Field(default=None, ge=1, le=2000)
    review_unmatched: bool = True
    msq_scoring: Literal["all_or_nothing", "partial", "partial_strict"] = "all_or_nothing"
    shuffle_options: bool = True
    pin_last_option: bool = False

    environment_id: int | None = None
    per_candidate_flag: bool = True
    static_answer: str | None = None

    input_format: str | None = None
    output_format: str | None = None
    constraints: str | None = None
    time_limit_ms: int | None = Field(default=None, ge=100, le=30_000)
    memory_mb: int | None = Field(default=None, ge=16, le=2048)
    # {"java": 2.0}. Anything not listed runs at 1x.
    language_multipliers: dict[str, float] = Field(default_factory=dict)
    compare_mode: Literal["trim", "exact", "tokens", "numeric", "checker"] = "trim"
    checker_code: str | None = None
    partial_scoring: bool = True
    reference_language: str | None = None
    # Which runtimes a candidate may answer in. Empty means every supported one.
    allowed_languages: list[str] = Field(default_factory=list)
    # Optional per-language starter; anything missing falls back to the runtime's.
    starters: dict[str, str] = Field(default_factory=dict)
    reference_solution: str | None = None

    options: list[OptionIn] = Field(default_factory=list)
    test_cases: list[TestCaseIn] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str]) -> list[str]:
        # Normalised and de-duplicated, order kept: "Linux", "linux " and
        # "LINUX" are one tag, not three that never match each other.
        seen, out = set(), []
        for raw in value:
            tag = (raw or "").strip().lower()
            if tag and tag not in seen:
                seen.add(tag)
                out.append(tag)
        return out


class QuestionAdminOut(ORMModel):
    id: int
    code: str
    type: str
    difficulty: str
    title: str
    body_md: str
    hint: str | None
    marks: float
    negative_marks: float
    negative_percent: float | None
    expected_time_minutes: int | None
    explanation: str | None
    snippet: str | None
    tags: list
    subject_id: int | None = None
    time_limit_seconds: int | None
    accepted_answers: list
    case_sensitive: bool
    ignore_trailing_slash: bool
    max_answer_length: int | None
    review_unmatched: bool
    msq_scoring: str
    shuffle_options: bool
    pin_last_option: bool
    environment_id: int | None
    per_candidate_flag: bool
    static_answer: str | None
    allowed_languages: list
    starters: dict
    reference_solution: str | None = None
    input_format: str | None = None
    output_format: str | None = None
    constraints: str | None = None
    time_limit_ms: int | None = None
    memory_mb: int | None = None
    language_multipliers: dict = {}
    compare_mode: str = "trim"
    checker_code: str | None = None
    partial_scoring: bool = True
    reference_language: str | None = None
    collapse_whitespace: bool = True
    is_draft: bool = False
    is_active: bool
    # True while the question is in a live exam, or one still being sat, so the
    # editor can warn before an edit the server will refuse. Only the single
    # GET fills this in; it defaults false everywhere else.
    in_use: bool = False
    options: list[OptionAdminOut] = []
    test_cases: list[TestCaseOut] = []


# ----------------------------------------------------------------- exam ---- #
class SectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    position: int = 0


class SectionOut(ORMModel):
    id: int
    name: str
    description: str
    position: int


class FormFieldIn(BaseModel):
    key: str = ""
    label: str
    help_text: str = ""
    type: str = "text"
    required: bool = False
    options: list[str] = Field(default_factory=list)


class FormFieldOut(ORMModel):
    id: int
    key: str
    label: str
    help_text: str
    type: str
    required: bool
    options: list
    position: int


class FormIn(BaseModel):
    name: str
    description: str = ""
    is_active: bool = True
    fields: list[FormFieldIn] = Field(default_factory=list)


class FormOut(ORMModel):
    id: int
    name: str
    description: str
    is_active: bool
    created_at: datetime
    fields: list[FormFieldOut] = []


class RowIn(BaseModel):
    id: int | None = None
    tags: list[str] = Field(default_factory=list)
    type: str
    # Null means any level.
    level: str | None = None
    pick_count: int = Field(default=1, gt=0, le=200)
    serve_count: int = Field(default=1, gt=0, le=200)
    marks: float = Field(default=1.0, gt=0, le=100)


class RowsIn(BaseModel):
    rows: list[RowIn] = Field(default_factory=list)
    freshness_exams: int = Field(default=0, ge=0, le=20)
    skip_retaker_seen: bool = True


class ExamIn(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    # Watching the people who sit it. Off unless somebody turns it on for this
    # particular exam.
    require_camera: bool = False
    require_screen: bool = False
    require_mic: bool = False
    description: str = ""
    duration_minutes: int = Field(default=90, gt=0, le=600)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    max_attempts: int = Field(default=1, gt=0, le=10)
    passing_percent: float = Field(default=50.0, ge=0, le=100)
    shuffle_questions: bool = True
    shuffle_options: bool = True
    allow_navigation: bool = True
    show_results_to_candidate: bool = False
    reveal_correct_answers: bool = False
    negative_marking: bool = True
    restrict_to_window: bool = True
    require_fullscreen: bool = True
    violation_warn_at: int = 1
    violation_flag_at: int = 3
    violation_autosubmit_at: int = 0
    # {"mcq": 40} serves a random 40 of the multiple-choice questions on the
    # exam to each candidate. A type left out serves all of them.
    pool_counts: dict[str, int] = Field(default_factory=dict)
    registration_open: bool = False
    freshness_exams: int = Field(default=0, ge=0, le=20)
    skip_retaker_seen: bool = True
    # Optional extra details collected at registration.
    form_id: int | None = None
    # Left blank on create, the server allocates a unique one.
    registration_code: str | None = None


class ExamOut(ORMModel):
    id: int
    title: str
    description: str
    require_camera: bool = False
    require_screen: bool = False
    require_mic: bool = False
    duration_minutes: int
    starts_at: datetime | None
    ends_at: datetime | None
    max_attempts: int
    passing_percent: float
    status: str
    shuffle_questions: bool
    shuffle_options: bool
    allow_navigation: bool
    show_results_to_candidate: bool
    reveal_correct_answers: bool
    negative_marking: bool
    restrict_to_window: bool
    require_fullscreen: bool
    violation_warn_at: int
    violation_flag_at: int
    violation_autosubmit_at: int
    pool_counts: dict
    registration_open: bool
    freshness_exams: int
    skip_retaker_seen: bool
    form_id: int | None
    registration_code: str | None
    created_at: datetime
    sections: list[SectionOut] = []


class ExamQuestionIn(BaseModel):
    question_id: int
    section_id: int | None = None
    position: int = 0
    marks_override: float | None = None


# -------------------------------------------------------------- attempt ---- #
class AnswerIn(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    state: Literal["visited", "answered", "marked", "answered_marked"] | None = None


class EventIn(BaseModel):
    type: str = Field(min_length=2, max_length=48)
    payload: dict[str, Any] = Field(default_factory=dict)


class ReviewIn(BaseModel):
    updated_score: float = Field(ge=-1000, le=1000)
    comment: str = ""


class SubjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    # Blank means "work one out from the name". Only used when the subject is
    # created; a rename never rewrites codes that already carry it.
    prefix: str = Field(default="", max_length=8)
    description: str = ""
    position: int = Field(default=0, ge=0, le=999)
    is_active: bool = True
    # What a new question in this subject is worth before anybody changes it.
    default_marks: float = Field(default=1.0, gt=0, le=100)
    default_negative_percent: float | None = Field(default=None, ge=0, le=100)


class SubjectOut(BaseModel):
    id: int
    name: str
    prefix: str
    description: str
    position: int
    is_active: bool
    default_marks: float
    default_negative_percent: float | None = None
    questions: int


class BulkQuestionIn(BaseModel):
    question_ids: list[int] = Field(min_length=1)
    action: Literal["assign_subject", "add_tags", "remove_tags", "archive", "restore"]
    # None with assign_subject means "file these under nothing", which is how a
    # question gets taken out of a subject without being given another.
    subject_id: int | None = None
    tags: list[str] = Field(default_factory=list)


class TagRenameIn(BaseModel):
    old: str = Field(min_length=1, max_length=64)
    new: str = Field(min_length=1, max_length=64)


class QuestionPreviewIn(QuestionIn):
    """The same question body, while it is still being typed.

    It inherits every field from QuestionIn rather than restating them, so a
    field added to authoring is previewable the same day. Only the rules that
    an unfinished draft trips are relaxed: a title three characters long and
    marks not yet filled in are what a half-written question looks like, and
    refusing to preview it would send an author back to guessing.
    """
    title: str = Field(default="", max_length=255)
    marks: float = Field(default=1.0, ge=0)


class MailSettingsIn(BaseModel):
    enabled: bool = False
    # gmail, microsoft, zoho, resend, brevo, sendgrid, mailgun, ses, custom.
    # A known provider fills in the host, port and encryption on the server, so
    # the browser cannot get them subtly wrong.
    provider: str = Field(default="custom", max_length=32)
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["none", "starttls", "ssl"] = "starttls"
    username: str = Field(default="", max_length=255)
    # Blank means "keep what is stored"; clearing it is a separate, deliberate
    # flag, because a form that shows a saved password as blank cannot tell the
    # difference on its own.
    password: str = Field(default="", max_length=255)
    clear_password: bool = False
    from_email: str = Field(default="", max_length=255)
    from_name: str = Field(default="", max_length=160)
    reply_to: str = Field(default="", max_length=255)
    site_url: str = Field(default="", max_length=255)


class MailSettingsOut(BaseModel):
    enabled: bool
    provider: str
    host: str
    port: int
    security: str
    username: str
    from_email: str
    from_name: str
    reply_to: str
    site_url: str
    password_set: bool
    last_test_at: datetime | None = None
    last_test_ok: bool | None = None
    last_error: str | None = None
    ready: bool


class EnvironmentIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    image: str = Field(min_length=2, max_length=200)
    setup_script: str | None = None
    network_enabled: bool = False
    cpu_limit: float = 0.5
    memory_mb: int = 256
    pids_limit: int = 128
    boot_timeout_seconds: int = 30


class EnvironmentOut(ORMModel):
    id: int
    name: str
    image: str
    setup_script: str | None
    network_enabled: bool
    cpu_limit: float
    memory_mb: int
    pids_limit: int


class EnrolIn(BaseModel):
    """An already signed-in candidate adding another exam by its code.

    Mirrors public registration's existing-candidate path: a password chosen for
    this exam alone, so a candidate sitting two exams keeps two independent
    registrations.
    """
    code: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=128)


class FeedbackIn(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str = Field(default="", max_length=4000)


class RunCodeIn(BaseModel):
    code: str = Field(max_length=200_000)
    # Validated against the question's allowed list, not just this enum.
    language: str = Field(min_length=1, max_length=32)
