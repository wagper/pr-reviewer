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


class Finding(BaseModel):
    file: str
    line_start: int
    line_end: int
    category: Category
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: str
    suggested_fix: str | None = None


class ReviewResult(BaseModel):
    """What the model returns."""

    findings: list[Finding]


class Review(BaseModel):
    """The model's findings plus what was and was not covered."""

    findings: list[Finding]
    reviewed_files: list[str]
    skipped_files: list[str]
