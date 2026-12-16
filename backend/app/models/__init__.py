"""Relational model for the assessment platform.

Shape follows the brief: a reusable question bank, exams that compose questions
into sections, an attempt per candidate, and an append-only trail of answers,
events, reviews and audit records.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(tz=None)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


# --------------------------------------------------------------------------- #
# enums
# --------------------------------------------------------------------------- #
class Role(str, enum.Enum):
    ADMIN = "admin"
    CANDIDATE = "candidate"


class QuestionType(str, enum.Enum):
    MCQ = "mcq"
    MSQ = "msq"
    SHORT = "short"
    PRACTICAL = "practical"
    PROGRAMMING = "programming"


class Difficulty(str, enum.Enum):
    BASIC = "basic"
    MEDIUM = "medium"
    ADVANCED = "advanced"


class FieldType(str, enum.Enum):
    TEXT = "text"
    TEXTAREA = "textarea"
    EMAIL = "email"
    PHONE = "phone"
    NUMBER = "number"
    DATE = "date"
    SELECT = "select"
    CHECKBOX = "checkbox"
    FILE = "file"


class MSQScoring(str, enum.Enum):
    ALL_OR_NOTHING = "all_or_nothing"
    # Credit per correct tick, cancelled by wrong ones.
    PARTIAL = "partial"
    # Credit per correct tick, but one wrong tick scores the question zero.
    # Stops a candidate ticking everything and collecting most of the marks.
    PARTIAL_STRICT = "partial_strict"


class ExamStatus(str, enum.Enum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    LIVE = "live"
    CLOSED = "closed"


class AttemptStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    EXPIRED = "expired"
    TERMINATED = "terminated"


class QuestionState(str, enum.Enum):
    NOT_VISITED = "not_visited"
    VISITED = "visited"
    ANSWERED = "answered"
    MARKED = "marked"
    ANSWERED_MARKED = "answered_marked"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class JobKind(str, enum.Enum):
    RUN = "run"            # candidate pressed Run: sample tests only
    GRADE = "grade"        # scoring: every test case
    VERIFY = "verify"      # author checking their own reference solution
    SANDBOX_START = "sandbox_start"
    SANDBOX_RESET = "sandbox_reset"


# --------------------------------------------------------------------------- #
# identity
# --------------------------------------------------------------------------- #
class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False), default=Role.CANDIDATE, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    external_ref: Mapped[str | None] = mapped_column(String(64))
    # Handed out at registration. Candidates sit an exam in a room where reading
    # an email address off a projector is awkward; a short code is not.
    candidate_id: Mapped[str | None] = mapped_column(String(32), unique=True, index=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    attempts: Mapped[list[ExamAttempt]] = relationship(back_populates="user")


# --------------------------------------------------------------------------- #
# question bank
# --------------------------------------------------------------------------- #
class QuestionEnvironment(Base, TimestampMixin):
    """A reusable sandbox definition: image, setup, limits."""

    __tablename__ = "question_environments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    image: Mapped[str] = mapped_column(String(200), nullable=False)
    setup_script: Mapped[str | None] = mapped_column(Text)
    network_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cpu_limit: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    memory_mb: Mapped[int] = mapped_column(Integer, default=256, nullable=False)
    pids_limit: Mapped[int] = mapped_column(Integer, default=128, nullable=False)
    boot_timeout_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)


class Subject(Base, TimestampMixin):
    """What an exam is about, one level above the tags.

    Tags say what a question covers — permissions, branching, ports. A subject
    says which body of knowledge it belongs to: DevOps, Java, SQL, Aptitude.
    They were the same thing until a bank of 38 questions had 26 tags sitting at
    three different levels of abstraction, with the question's code taken from
    whichever one the author happened to type first.

    Rows, not an enum in code. The reason the bank dropped fixed modules in the
    first place was that any list an admin picks on day one is outgrown, and
    hard-coding subjects here would be the same mistake wearing a different
    name. A subject is created, renamed and retired by whoever runs the bank.
    """

    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    # Two to five letters that lead a question code: DEVOPS -> DVO, Java -> JAV.
    # Stored rather than derived, because a code that has been read aloud in a
    # review meeting must not change when somebody renames the subject.
    prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Retired rather than deleted: the questions keep pointing at it.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # What a new question in this subject is worth before anybody changes it.
    # Marks are the same for almost every question in a subject and were typed
    # again for each one.
    default_marks: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    default_negative_percent: Mapped[float | None] = mapped_column(Float)


class QuestionImage(Base, TimestampMixin):
    """A picture a question refers to.

    Half a DevOps question is a screenshot: command output, a diagram, a broken
    config. They had to be described in words or pasted as text, which is not
    the same question.

    Standalone rather than owned by one question. The markdown refers to it by
    id, the same image can appear in two questions, and a question being
    rewritten should not take its illustration with it.
    """

    __tablename__ = "question_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The generated name on disk. Never the name the browser sent.
    stored_name: Mapped[str] = mapped_column(String(128), nullable=False)
    media_type: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    # What a screen reader says, and what a candidate sees if the file is gone.
    alt: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Question(Base, TimestampMixin):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    type: Mapped[QuestionType] = mapped_column(Enum(QuestionType, native_enum=False), nullable=False, index=True)
    difficulty: Mapped[Difficulty] = mapped_column(
        Enum(Difficulty, native_enum=False), default=Difficulty.BASIC, nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Shown only if the candidate asks for it, and the request is recorded.
    hint: Mapped[str | None] = mapped_column(Text)
    marks: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    negative_marks: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Authored as a share of the marks, so editing the marks does not silently
    # leave a penalty behind that no longer fits. negative_marks stays the
    # number everything scores against; this is what it was derived from.
    negative_percent: Mapped[float | None] = mapped_column(Float)
    # Roughly how long this takes, for the "does the paper fit the clock" sum.
    expected_time_minutes: Mapped[int | None] = mapped_column(Integer)
    # Why the answer is the answer. Reviewers always see it; candidates only
    # when the exam reveals correct answers.
    explanation: Mapped[str | None] = mapped_column(Text)
    # A config file, some command output, the code the question is about.
    snippet: Mapped[str | None] = mapped_column(Text)
    # Free-form tags instead of a fixed module list: a bank outgrows any
    # enumeration an admin picks on day one, and a question is usually about
    # more than one thing.
    tags: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    # Which body of knowledge this belongs to. Nullable because a bank built
    # before subjects existed has none, and an unsorted question is better than
    # one filed under a guess.
    subject_id: Mapped[int | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    subject: Mapped["Subject | None"] = relationship(lazy="joined")
    time_limit_seconds: Mapped[int | None] = mapped_column(Integer)

    # A question being written is not a question anyone can be asked. Drafts
    # stay out of every exam picker until the author says it is finished, so
    # half a question can be saved without it turning up in a paper.
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # short answer. Each entry is either a plain string or
    # {"value": ..., "kind": "text" | "regex"}; the bare string form is what
    # every question written before patterns existed still holds.
    accepted_answers: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    case_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ignore_trailing_slash: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Two spaces between words is a typo, not a wrong answer — but on a question
    # about a config line's exact spacing it is the answer, so the author says.
    collapse_whitespace: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_answer_length: Mapped[int | None] = mapped_column(Integer)
    # What happens when nothing matches: a person decides, or it is simply
    # wrong. Review is right for free text and wasteful for a closed list.
    review_unmatched: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # msq
    msq_scoring: Mapped[MSQScoring] = mapped_column(
        Enum(MSQScoring, native_enum=False), default=MSQScoring.ALL_OR_NOTHING, nullable=False
    )

    # Option order. The exam can switch shuffling off for everything; a
    # question can also opt out, for the ones where order carries meaning.
    shuffle_options: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # "None of the above" only makes sense last, wherever the rest land.
    pin_last_option: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # practical
    environment_id: Mapped[int | None] = mapped_column(ForeignKey("question_environments.id", ondelete="SET NULL"))
    per_candidate_flag: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    static_answer: Mapped[str | None] = mapped_column(String(255))

    # programming
    # The problem statement in the parts a candidate reads separately: what to
    # do, what arrives on stdin, what to print, and the size of the input.
    input_format: Mapped[str | None] = mapped_column(Text)
    output_format: Mapped[str | None] = mapped_column(Text)
    constraints: Mapped[str | None] = mapped_column(Text)
    # Milliseconds, so half a second can be asked for. time_limit_seconds is the
    # older whole-second field and still read when this is unset.
    time_limit_ms: Mapped[int | None] = mapped_column(Integer)
    memory_mb: Mapped[int | None] = mapped_column(Integer)
    # {"java": 2.0}: the same problem in a slower runtime deserves more wall
    # clock, or the question is about the language rather than the solution.
    language_multipliers: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # How a candidate's stdout is compared with the expected output.
    compare_mode: Mapped[str] = mapped_column(String(16), default="trim", nullable=False)
    # Python, run in the sandbox when compare_mode is "checker".
    checker_code: Mapped[str | None] = mapped_column(Text)
    # Marks by weight of the tests passed, or nothing until everything passes.
    partial_scoring: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reference_language: Mapped[str | None] = mapped_column(String(32))
    # The question is the problem, not the language. Test cases are stdin and
    # stdout, so any runtime can satisfy them and the candidate picks.
    allowed_languages: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    starters: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # Legacy single-language fields, kept so existing rows still read.
    language: Mapped[str | None] = mapped_column(String(32))
    starter_code: Mapped[str | None] = mapped_column(Text)
    reference_solution: Mapped[str | None] = mapped_column(Text)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    environment: Mapped[QuestionEnvironment | None] = relationship()
    options: Mapped[list[QuestionOption]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="QuestionOption.position"
    )
    test_cases: Mapped[list[TestCase]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="TestCase.position"
    )

    __table_args__ = (
        CheckConstraint("marks > 0", name="ck_questions_marks_positive"),
        CheckConstraint("negative_marks >= 0", name="ck_questions_negative_non_negative"),
        # The bank filters by tag containment, which on jsonb is an index scan
        # and on anything else is a read of every question in the bank. Declared
        # here rather than only in a migration, so a new installation gets it
        # too — it used to exist only where the old patch list had run.
        Index("ix_questions_tags", "tags", postgresql_using="gin"),
    )


class QuestionOption(Base):
    __tablename__ = "question_options"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    question: Mapped[Question] = relationship(back_populates="options")


class TestCase(Base):
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    stdin: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_stdout: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Hidden cases are never returned to the candidate, only the pass/fail count.
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    question: Mapped[Question] = relationship(back_populates="test_cases")


# --------------------------------------------------------------------------- #
# exams
# --------------------------------------------------------------------------- #
class Exam(Base, TimestampMixin):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    passing_percent: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    status: Mapped[ExamStatus] = mapped_column(
        Enum(ExamStatus, native_enum=False), default=ExamStatus.DRAFT, nullable=False, index=True
    )

    shuffle_questions: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    shuffle_options: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_navigation: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Off by default: a hiring assessment tells the candidate it was received,
    # not how they scored. Turning this on is a deliberate act.
    show_results_to_candidate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reveal_correct_answers: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Candidates enrol themselves into a specific exam, rather than an admin
    # assigning every one of two hundred people by hand.
    registration_open: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Generated when the exam is created and unique across every exam, so a code
    # can only ever identify one paper. Candidates type it at registration and
    # again at sign-in, which is what scopes their session to this exam.
    registration_code: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)

    # Superseded by exam_rows. Kept so an exam built before rows existed still
    # serves the paper it was built to serve; rows win when both are present.
    pool_counts: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    # What happens to someone who starts near the end of the window.
    #
    # On: the window is a hard ceiling, so an attempt begun ten minutes before
    # close gets ten minutes. Off: everyone gets the full duration even if that
    # runs past the closing time — fair to the latecomer, and the reason to
    # think twice is that it moves when the last paper actually lands.
    restrict_to_window: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Keeping a paper fresh. A question that was on last month's exam is a
    # question the internet may already have, and one a retaker has already
    # seen is worth nothing at all.
    freshness_exams: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0 = off
    skip_retaker_seen: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Proctoring. Off by default and per exam, because watching somebody
    # through their own camera is a decision somebody makes deliberately for a
    # particular sitting, not a property of the software.
    #
    # Nothing is recorded. These switch on a live view an invigilator can open
    # while the attempt is running and nothing else: no file is written, no
    # frame leaves the two browsers, and when the attempt ends the streams end.
    require_camera: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    require_screen: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    require_mic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Whether the negative marks questions carry apply on this exam at all.
    # The same bank is used for a screening round and a final; one of them
    # penalising a guess and the other not is a property of the exam, not of
    # the question.
    negative_marking: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # The details this exam collects at registration, beyond name and email.
    # Optional: an internal round needs nothing extra, a campus drive needs a
    # roll number, a passing year and a CV. When it is set, registration is not
    # complete until the form is.
    form_id: Mapped[int | None] = mapped_column(
        ForeignKey("registration_forms.id", ondelete="SET NULL"))

    require_fullscreen: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    violation_warn_at: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    violation_flag_at: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    violation_autosubmit_at: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0 = never

    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    sections: Mapped[list[ExamSection]] = relationship(
        back_populates="exam", cascade="all, delete-orphan", order_by="ExamSection.position"
    )
    exam_questions: Mapped[list[ExamQuestion]] = relationship(
        back_populates="exam", cascade="all, delete-orphan", order_by="ExamQuestion.position"
    )
    candidates: Mapped[list[ExamCandidate]] = relationship(back_populates="exam", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="ck_exams_duration_positive"),
        CheckConstraint("max_attempts > 0", name="ck_exams_attempts_positive"),
    )


class ExamSection(Base):
    __tablename__ = "exam_sections"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    exam: Mapped[Exam] = relationship(back_populates="sections")


class ExamRow(Base):
    """One line of the paper's blueprint.

    "Two basic Linux multiple-choice questions, worth two marks each, drawn at
    random from a shortlist of eight." The row says what to look for and how
    many to serve; the questions shortlisted against it are ExamQuestion rows
    pointing back here.

    This replaces pool_counts, which could only say "forty multiple choice" for
    a whole exam — no tags, no level, and no way to guarantee that everyone got
    one networking question.
    """

    __tablename__ = "exam_rows"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    # Tags a question must carry ALL of to be eligible. Empty means any.
    tags: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    question_type: Mapped[QuestionType] = mapped_column(
        Enum(QuestionType, native_enum=False), nullable=False)
    # Null means any level. A mixed-level random row is allowed but warned
    # about: two candidates can draw work of different difficulty.
    difficulty: Mapped[Difficulty | None] = mapped_column(Enum(Difficulty, native_enum=False))
    # How many are shortlisted into the row, and how many of those each
    # candidate is served. serve == pick means everyone gets all of them.
    pick_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    serve_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Every question served from this row is worth this, whatever the bank
    # says, so a random draw cannot change what the paper is out of.
    marks: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    exam: Mapped[Exam] = relationship()

    __table_args__ = (
        CheckConstraint("pick_count > 0", name="ck_exam_rows_pick_positive"),
        CheckConstraint("serve_count > 0", name="ck_exam_rows_serve_positive"),
        CheckConstraint("serve_count <= pick_count", name="ck_exam_rows_serve_le_pick"),
    )


class ExamQuestion(Base):
    __tablename__ = "exam_questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("exam_sections.id", ondelete="SET NULL"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    # Which blueprint row shortlisted it. Null on exams built before rows.
    row_id: Mapped[int | None] = mapped_column(ForeignKey("exam_rows.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    marks_override: Mapped[float | None] = mapped_column(Float)

    exam: Mapped[Exam] = relationship(back_populates="exam_questions")
    question: Mapped[Question] = relationship()
    section: Mapped[ExamSection | None] = relationship()

    __table_args__ = (UniqueConstraint("exam_id", "question_id", name="uq_exam_question"),)

    @property
    def effective_marks(self) -> float:
        return self.marks_override if self.marks_override is not None else self.question.marks


class ExamCandidate(Base, TimestampMixin):
    __tablename__ = "exam_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # The candidate confirmed they read the rules. Recorded before an attempt
    # exists, so it lives here rather than on the attempt.
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Chosen by the candidate when they register, and only for this exam. A
    # candidate sitting two exams has two registrations and two passwords, so
    # one leaking does not open the other. Null for admin-assigned candidates,
    # who fall back to the account password.
    password_hash: Mapped[str | None] = mapped_column(String(255))

    exam: Mapped[Exam] = relationship(back_populates="candidates")
    user: Mapped[User] = relationship()

    __table_args__ = (UniqueConstraint("exam_id", "user_id", name="uq_exam_candidate"),)


# --------------------------------------------------------------------------- #
# attempts
# --------------------------------------------------------------------------- #
class ExamAttempt(Base, TimestampMixin):
    __tablename__ = "exam_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[AttemptStatus] = mapped_column(
        Enum(AttemptStatus, native_enum=False), default=AttemptStatus.IN_PROGRESS, nullable=False, index=True
    )

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Server authority for the clock. A browser refresh cannot move this.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    auto_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    final_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    violation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(400))

    # Invigilation, per sitting rather than per exam.
    #
    # Not everybody has a working camera, and an exam that asks for one will
    # otherwise stop a candidate at the door with nobody to appeal to. So they
    # can say what they cannot share; `proctor_request` holds that until an
    # invigilator answers, and `proctor_waived` holds what was allowed. Both are
    # on the attempt because the decision is about one person on one day, not
    # about the paper — and because an appeal later should be able to see that
    # this candidate sat it without a camera, and that somebody said they could.
    proctor_request: Mapped[list | None] = mapped_column(JSON)
    proctor_waived: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # Candidates never see a score, so this is the only thing they can tell us.
    feedback_rating: Mapped[int | None] = mapped_column(Integer)
    feedback_comment: Mapped[str | None] = mapped_column(Text)
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    exam: Mapped[Exam] = relationship()
    user: Mapped[User] = relationship(back_populates="attempts")
    items: Mapped[list[AttemptQuestion]] = relationship(
        back_populates="attempt", cascade="all, delete-orphan", order_by="AttemptQuestion.position"
    )
    answers: Mapped[list[CandidateAnswer]] = relationship(back_populates="attempt", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("exam_id", "user_id", "attempt_no", name="uq_attempt_no"),
        Index("ix_attempt_status_exam", "exam_id", "status"),
    )

    @property
    def percentage(self) -> float:
        return round((self.final_score / self.max_score) * 100, 2) if self.max_score else 0.0


class AttemptQuestion(Base):
    """The frozen, per-candidate paper: order and per-question UI state."""

    __tablename__ = "attempt_questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    exam_question_id: Mapped[int] = mapped_column(ForeignKey("exam_questions.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[QuestionState] = mapped_column(
        Enum(QuestionState, native_enum=False), default=QuestionState.NOT_VISITED, nullable=False
    )
    # Per-candidate option order, stored so a refresh does not reshuffle.
    option_order: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    visited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    attempt: Mapped[ExamAttempt] = relationship(back_populates="items")
    exam_question: Mapped[ExamQuestion] = relationship()

    __table_args__ = (UniqueConstraint("attempt_id", "exam_question_id", name="uq_attempt_question"),)


class CandidateAnswer(Base, TimestampMixin):
    __tablename__ = "candidate_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    auto_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    final_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    attempt: Mapped[ExamAttempt] = relationship(back_populates="answers")
    question: Mapped[Question] = relationship()
    reviews: Mapped[list[ManualReview]] = relationship(back_populates="answer", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("attempt_id", "question_id", name="uq_attempt_answer"),)


# --------------------------------------------------------------------------- #
# execution
# --------------------------------------------------------------------------- #
class MailSettings(Base, TimestampMixin):
    """How this installation sends email, set by an admin in the UI.

    One row. Nothing about a mail server belongs in the image or in the
    environment: the people running a drive change providers, rotate an app
    password, or move from a test mailbox to the company's own, and none of
    that should need a deploy.
    """
    __tablename__ = "mail_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Which preset was chosen — gmail, microsoft, ses, custom … It decides the
    # host, port and encryption, and is kept so the page reopens on the provider
    # the admin picked rather than making them recognise their own settings.
    provider: Mapped[str] = mapped_column(String(32), default="custom", nullable=False)
    host: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=587, nullable=False)
    # none | starttls | ssl
    security: Mapped[str] = mapped_column(String(16), default="starttls", nullable=False)
    username: Mapped[str | None] = mapped_column(String(255))
    # Encrypted with a key derived from SECRET_KEY, so a database dump does not
    # hand over the mailbox. It is never sent back to the browser either.
    password_encrypted: Mapped[str | None] = mapped_column(Text)
    from_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    from_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    reply_to: Mapped[str | None] = mapped_column(String(255))
    # The address to put in an email. Taken from the request when blank, which
    # is right on a laptop and wrong the moment there is a proxy or a domain.
    site_url: Mapped[str | None] = mapped_column(String(255))
    # What happened the last time anyone tried, so the settings page can say.
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_error: Mapped[str | None] = mapped_column(Text)


class EmailLog(Base):
    """Every send attempt, kept so "did they get it?" has an answer."""
    __tablename__ = "email_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    to_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    # registration | test | results | reminder
    kind: Mapped[str] = mapped_column(String(32), default="", nullable=False, index=True)
    # sent | failed | skipped
    status: Mapped[str] = mapped_column(String(16), default="sent", nullable=False, index=True)
    error: Mapped[str | None] = mapped_column(Text)
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class ExecutionJob(Base, TimestampMixin):
    __tablename__ = "execution_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int | None] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int | None] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    kind: Mapped[JobKind] = mapped_column(Enum(JobKind, native_enum=False), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False), default=JobStatus.QUEUED, nullable=False, index=True
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)

    result: Mapped[ExecutionResult | None] = relationship(
        back_populates="job", cascade="all, delete-orphan", uselist=False
    )


class ExecutionResult(Base):
    __tablename__ = "execution_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("execution_jobs.id", ondelete="CASCADE"), unique=True)
    stdout: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stderr: Mapped[str] = mapped_column(Text, default="", nullable=False)
    exit_code: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    timed_out: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    passed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    job: Mapped[ExecutionJob] = relationship(back_populates="result")


class SandboxSession(Base, TimestampMixin):
    __tablename__ = "sandbox_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    container_id: Mapped[str | None] = mapped_column(String(80))
    container_name: Mapped[str] = mapped_column(String(120), nullable=False)
    internal_host: Mapped[str | None] = mapped_column(String(120))
    # Which worker node holds this lab's container. The terminal is reachable
    # only from that node, so the proxy routes by it. "local" is the single-node
    # world; see docs/adr-0001.
    node_id: Mapped[str] = mapped_column(String(64), default="local", nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    destroyed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("attempt_id", "question_id", name="uq_sandbox_attempt_question"),)


# --------------------------------------------------------------------------- #
# oversight
# --------------------------------------------------------------------------- #
class ExamEvent(Base):
    __tablename__ = "exam_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProctorMessage(Base):
    """What an invigilator and a candidate said to each other during a sitting.

    Stored, unlike the camera and the screen. Three reasons, and none of them
    contradicts that promise: a message sent while nobody is connected has to
    wait somewhere; a candidate who reloads should not lose what they were
    told; and "the invigilator told me to carry on" is exactly the kind of
    claim an appeal turns on. It is text somebody chose to type, not a picture
    of them taken while they worked.
    """

    __tablename__ = "proctor_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    # "admin" or "candidate". The role rather than only the person, because the
    # candidate's side renders it as "the invigilator" whoever was on duty.
    from_role: Mapped[str] = mapped_column(String(16), nullable=False)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # When the other side saw it. Drives the unread count on the monitor, so an
    # invigilator watching thirty people notices the one who asked for help.
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ManualReview(Base):
    """Audit trail for score overrides. Append-only: never updated in place."""

    __tablename__ = "manual_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("candidate_answers.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    original_score: Mapped[float] = mapped_column(Float, nullable=False)
    updated_score: Mapped[float] = mapped_column(Float, nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    answer: Mapped[CandidateAnswer] = relationship(back_populates="reviews")
    reviewer: Mapped[User | None] = relationship()


# --------------------------------------------------------------------------- #
# registration forms
# --------------------------------------------------------------------------- #
class RegistrationForm(Base, TimestampMixin):
    """A set of questions asked at registration, reusable across exams."""

    __tablename__ = "registration_forms"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    fields: Mapped[list[FormField]] = relationship(
        back_populates="form", cascade="all, delete-orphan", order_by="FormField.position"
    )


class FormField(Base):
    __tablename__ = "form_fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    form_id: Mapped[int] = mapped_column(
        ForeignKey("registration_forms.id", ondelete="CASCADE"), index=True)
    # Stable across label edits: the answers are stored against this, so
    # rewording a question does not orphan what people already answered.
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    help_text: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    type: Mapped[FieldType] = mapped_column(
        Enum(FieldType, native_enum=False), default=FieldType.TEXT, nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    options: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    form: Mapped[RegistrationForm] = relationship(back_populates="fields")

    __table_args__ = (UniqueConstraint("form_id", "key", name="uq_form_field_key"),)


class FormSubmission(Base, TimestampMixin):
    """What one candidate answered, for one exam."""

    __tablename__ = "form_submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    form_id: Mapped[int | None] = mapped_column(
        ForeignKey("registration_forms.id", ondelete="SET NULL"))
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # {field key: value}. A snapshot of the labels is kept alongside so a form
    # edited after the fact cannot change what a submission appears to say.
    values: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    schema_snapshot: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    user: Mapped[User] = relationship()

    __table_args__ = (UniqueConstraint("exam_id", "user_id", name="uq_form_submission"),)


class UploadedFile(Base, TimestampMixin):
    """A document a candidate attached: a CV, a marksheet, an ID.

    Never served from the filesystem the application is on, never given back
    its original name on disk, and only ever handed to an admin.
    """

    __tablename__ = "uploaded_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    field_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    # What the candidate called it, shown to a reviewer but never used on disk.
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Opaque, generated here. A candidate does not get to choose a path.
    stored_name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    # Set once the registration it belongs to succeeds; anything left unclaimed
    # is a half-finished form and gets swept.
    claimed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Who the actor_id points at, so the log can name the person rather than
    # make a reader look up an integer. Nullable: the FK is SET NULL, so an
    # action by a since-deleted admin keeps the record but loses the name.
    actor: Mapped["User | None"] = relationship("User", lazy="joined")
