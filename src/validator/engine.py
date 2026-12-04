"""
Validation Engine and Repair Loop Controller.
Orchestrates rule validation and formats repair feedback payloads for the agent.
"""

from typing import Optional, List, Dict, Any
from src.models.metadata import SourceDataset
from src.models.mapping_model import CanonicalMappingModel, OpenQuestion
from src.models.validation import ValidationReport, ValidationIssue, RepairAttempt
from src.validator.rules import ModelValidator


class ValidationEngine:
    """Coordinates model validation and repair loop execution."""

    def __init__(self, dataset: Optional[SourceDataset] = None):
        self.validator = ModelValidator(dataset=dataset)

    def validate(self, model: CanonicalMappingModel) -> ValidationReport:
        return self.validator.validate(model)

    def format_repair_payload(self, report: ValidationReport) -> Dict[str, Any]:
        """
        Creates structured repair payload containing only failed rules to send to the agent.
        """
        failed_items = []
        for issue in report.issues_for_repair():
            failed_items.append({
                "rule_id": issue.rule_id,
                "table": issue.table,
                "column": issue.column,
                "error": issue.message,
                "suggested_fix": issue.suggested_fix
            })
        return {
            "instruction": "Fix the following validation rule failures. Return only the corrected table/row definitions.",
            "failure_count": len(failed_items),
            "issues": failed_items
        }

    def escalate_unresolved_to_open_questions(
        self, model: CanonicalMappingModel, report: ValidationReport, attempt_num: int
    ) -> None:
        """
        Step 5 of repair loop: If items still fail after max retries,
        mark corresponding rows as 'needs review' and add to model.open_questions.
        """
        existing_q_ids = {q.id for q in model.open_questions}
        q_count = len(model.open_questions) + 1

        for issue in report.issues_for_repair():
            # Update row status if matching
            if issue.column:
                for r in model.rows:
                    if r.target_table == issue.table and r.target_column == issue.column:
                        r.status = "needs approval"
                        r.note = f"Automated repair failed after {attempt_num} retries: {issue.message}"

            qid = f"Q{q_count:03d}"
            if qid not in existing_q_ids:
                q = OpenQuestion(
                    id=qid,
                    question=f"Validation rule {issue.rule_id} failed: {issue.message}",
                    table=issue.table,
                    column=issue.column,
                    asked_of="importer",
                    status="open"
                )
                model.open_questions.append(q)
                existing_q_ids.add(qid)
                q_count += 1
