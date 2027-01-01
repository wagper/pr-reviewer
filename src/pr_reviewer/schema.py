"""Structured review output. See ADR-0002 §5.5: unstructured prose is
rejected at the schema boundary."""

from enum import Enum

from pydantic import BaseModel, Field


class Category(str, Enum):
    CORRECTNESS = "correctness"
    SECURITY = "security"
    PERFORMANCE = "performance"
    STYLE = "style"
    TEST_COVERAGE = "test_coverage"
    OTHER = "other"


class Severity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Side(str, Enum):
    """Which version of the file the lines are numbered in."""

    NEW = "new"
    OLD = "old"


class Finding(BaseModel):
    file: str
    line_start: int
    line_end: int
    side: Side = Side.NEW
    category: Category
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: str
    suggested_fix: str | None = None


class ReviewResult(BaseModel):
    """What the model returns."""

    findings: list[Finding]


class DismissReason(str, Enum):
    """Why a person dismissed a finding. ADR-0002 §7."""

    WRONG = "wrong"
    DUPLICATE = "duplicate"
    NIT = "nit"
    WONT_FIX = "wont-fix"
    FIXED_ELSEWHERE = "fixed-elsewhere"


class FileClass(str, Enum):
    """What a changed file is, which decides how much review it needs.
    Listed from the strictest treatment to the least strict."""

    HIGH_RISK = "high_risk"
    # Text that steers agents, CI, or tools: instruction files, workflows,
    # CODEOWNERS, build and tool config.
    INSTRUCTIONS_AND_AUTOMATION = "instructions_and_automation"
    DECISION_DOCUMENT = "decision_document"
    CODE = "code"
    DOCUMENT = "document"
    # Generated files and lockfiles.
    GENERATED = "generated"


class Tier(str, Enum):
    SKIP = "skip"
    LIGHT = "light"
    FULL = "full"


class Triage(BaseModel):
    """How much review a diff gets, and why. ADR-0002 §5.2."""

    tier: Tier
    reasons: list[str]
    classes: dict[str, FileClass]


class Review(BaseModel):
    """The model's findings plus what was and was not covered."""

    findings: list[Finding]
    reviewed_files: list[str]
    # Left out because the diff was too large for the model.
    skipped_files: list[str]
    # Generated files and lockfiles, left out on purpose.
    generated_files: list[str] = Field(default_factory=list)
    # Findings about lines the model wasn't shown, kept to measure how often.
    rejected_findings: list[Finding] = Field(default_factory=list)
    # How many calls to the model the review took, each with part of the
    # diff. Runs saved before passes made one.
    passes: int = 1
    # None in runs saved before triage existed.
    triage: Triage | None = None
