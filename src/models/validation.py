"""
Validation Models - Section 10 of Technical Documentation.
Structures for validation issues, reports, and agent repair loop state.
"""

from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field


class ValidationIssue(BaseModel):
    rule_id: str = Field(..., description="Rule code, e.g. V01-V12 or B01-B04")
    table: str = Field(..., description="Target or source table associated with issue")
    column: Optional[str] = Field(default=None, description="Target or source column")
    severity: Literal["Fail", "Warning", "Blocking", "Weak"] = Field(
        ..., description="Fail blocks freezing/passes; Warning flags for review"
    )
    message: str = Field(..., description="Descriptive error explanation")
    suggested_fix: Optional[str] = Field(default=None, description="Guidance for agent self-repair")
    raw_item: Optional[Dict[str, Any]] = Field(default=None, description="Original problematic item")
    row_index: Optional[int] = Field(default=None, description="Row index in source upload")


class ValidationReport(BaseModel):
    is_valid: bool = Field(..., description="True if no Fail/Blocking issues exist")
    issues: List[ValidationIssue] = Field(default_factory=list)

    @property
    def fail_count(self) -> int:
        return sum(1 for i in self.issues if i.severity in ("Fail", "Blocking"))

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity in ("Warning", "Weak"))

    def issues_for_repair(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.severity in ("Fail", "Blocking")]


class RepairAttempt(BaseModel):
    attempt_number: int
    issues_sent: List[ValidationIssue]
    agent_corrected_items: List[Dict[str, Any]] = Field(default_factory=list)
    success: bool = False
