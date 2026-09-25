from __future__ import annotations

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
    phone: str | None = Field(default=None, max_length=32)
    exam_code: str = Field(min_length=1, max_length=64)
    # Chosen by the candidate, not issued. Nothing to lose before exam day.
    password: str = Field(min_length=8, max_length=128)
    # Answers to the exam's registration form, keyed by field key. A file field
    # holds the id of an upload made just before this call.
    form_values: dict[str, object] = Field(default_factory=dict)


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
    kind: Literal["text", "regex"] = "text"


class QuestionIn(BaseModel):
    code: str = Field(min_length=2, max_length=64)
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
    time_limit_seconds: int | None = None

    # Either "text" or {"value": ..., "kind": "text" | "regex"}.
    accepted_answers: list[AcceptedAnswerIn | str] = Field(default_factory=list)
    case_sensitive: bool = False
    ignore_trailing_slash: bool = False
    max_answer_length: int | None = Field(default=None, ge=1, le=2000)
    review_unmatched: bool = True
    msq_scoring: Literal["all_or_nothing", "partial", "partial_strict"] = "all_or_nothing"
    shuffle_options: bool = True
    pin_last_option: bool = False

    environment_id: int | None = None
    per_candidate_flag: bool = True
    static_answer: str | None = None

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
    is_active: bool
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
    code: str | None = None


class FeedbackIn(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str = Field(default="", max_length=4000)


class RunCodeIn(BaseModel):
    code: str = Field(max_length=200_000)
    # Validated against the question's allowed list, not just this enum.
    language: str = Field(min_length=1, max_length=32)
