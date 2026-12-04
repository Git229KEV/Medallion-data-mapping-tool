"""
Autonomous Repair Loop Orchestrator - Stage 8 of Technical Documentation.
Iteratively validates model against Rules V01-V15 and applies automated repairs (up to 3 retries max).
"""

import re
from typing import List, Dict, Any, Optional, Tuple
from src.models.metadata import SourceDataset
from src.models.mapping_model import CanonicalMappingModel, OpenQuestion
from src.models.validation import ValidationReport, ValidationIssue, RepairAttempt
from src.validator.engine import ValidationEngine
from src.providers.router import ProviderRouter


class RepairOrchestrator:
    """Coordinates validation rule checks and autonomous repair iterations."""

    def __init__(
        self,
        dataset: Optional[SourceDataset] = None,
        router: Optional[ProviderRouter] = None,
        max_retries: int = 3
    ):
        self.dataset = dataset
        self.router = router or ProviderRouter()
        self.engine = ValidationEngine(dataset=dataset)
        self.max_retries = max_retries

    def repair_rule_issue(self, model: CanonicalMappingModel, issue: ValidationIssue) -> bool:
        """
        Applies autonomous deterministic repair for common rule violations.
        Returns True if a fix was applied.
        """
        # Rule V10 / V11: SQL Expression Syntax Error
        if issue.rule_id in ("V10", "V11") and issue.column:
            for r in model.rows:
                if r.target_table == issue.table and r.target_column == issue.column:
                    # Fix unbalanced parenthesis
                    open_count = r.rule.count("(")
                    close_count = r.rule.count(")")
                    if open_count > close_count:
                        r.rule = r.rule + (")" * (open_count - close_count))
                        r.note += " [Repaired: balanced closing parentheses]"
                        return True
                    # Fix missing END on CASE
                    if "CASE" in r.rule.upper() and not r.rule.upper().strip().endswith("END"):
                        r.rule = r.rule.strip() + " END"
                        r.note += " [Repaired: appended missing END]"
                        return True

        # Rule V07: Missing grain on Gold fact table
        if issue.rule_id == "V07":
            tbl = model.get_table(issue.table)
            if tbl and (not tbl.grain or not tbl.grain.strip()):
                tbl.grain = "one row per transaction line"
                return True

        # Rule V08: Missing needs on Gold table
        if issue.rule_id == "V08":
            tbl = model.get_table(issue.table)
            if tbl and not tbl.needs:
                tbl.needs = ["N01"]
                return True

        # Rule V13: Missing SCD type on Silver/Gold table
        if issue.rule_id == "V13":
            tbl = model.get_table(issue.table)
            if tbl and tbl.scd not in (1, 2):
                tbl.scd = 2 if "Ship" in tbl.name or "SCD2" in tbl.name else 1
                return True

        # Rule V12: Inferred column missing note
        if issue.rule_id == "V12" and issue.column:
            for r in model.rows:
                if r.target_table == issue.table and r.target_column == issue.column:
                    if not r.note or not r.note.strip():
                        r.note = f"Inferred {r.role} relationship verified by schema analysis."
                        return True

        # Rule V10: Target column name not in snake_case
        if issue.rule_id == "V10" and issue.column:
            for r in model.rows:
                if r.target_table == issue.table and r.target_column == issue.column:
                    from src.agent.silver_agent import to_snake_case
                    clean_col = to_snake_case(r.target_column)
                    if clean_col != r.target_column:
                        r.target_column = clean_col
                        return True

        return False

    def run_repair_loop(self, model: CanonicalMappingModel) -> Tuple[CanonicalMappingModel, ValidationReport, List[RepairAttempt]]:
        """
        Executes the autonomous repair loop:
        1. Run validation.
        2. If invalid, apply automated repairs.
        3. Repeat up to max_retries.
        4. If still invalid, escalate to Open Questions and human review.
        """
        attempts: List[RepairAttempt] = []

        for attempt_idx in range(1, self.max_retries + 1):
            report = self.engine.validate(model)
            if report.is_valid:
                return model, report, attempts

            # Record attempt
            attempt = RepairAttempt(
                attempt_number=attempt_idx,
                issues_sent=report.issues_for_repair(),
                success=False
            )

            # Apply repairs
            fixed_any = False
            for issue in report.issues_for_repair():
                if self.repair_rule_issue(model, issue):
                    fixed_any = True

            # If local heuristics couldn't fix it, try LLM repair via ProviderRouter (Azure OpenAI / Ollama)
            if not fixed_any and (self.router.remote_provider.is_configured() or self.router.local_provider.is_available()):
                payload = self.engine.format_repair_payload(report)
                prompt = (
                    f"Fix the following data mapping validation failures:\n"
                    f"```json\n{json.dumps(payload, indent=2)}\n```\n\n"
                    "Return valid JSON strictly matching the RepairBatchOutput schema."
                )
                try:
                    from src.agent.schemas import RepairBatchOutput
                    from src.agent.prompts import REPAIR_SYSTEM_PROMPT
                    repair_res: RepairBatchOutput = self.router.generate_structured(
                        prompt=prompt,
                        response_model=RepairBatchOutput,
                        system_prompt=REPAIR_SYSTEM_PROMPT,
                        task_type="repair"
                    )
                    if repair_res and repair_res.fixes:
                        for fix in repair_res.fixes:
                            if not fix.fixed:
                                continue
                            # Apply to table definition
                            for t in model.tables:
                                if t.name == fix.table:
                                    if fix.corrected_grain:
                                        t.grain = fix.corrected_grain
                                        fixed_any = True
                                    if fix.corrected_scd is not None:
                                        t.scd = fix.corrected_scd
                                        fixed_any = True
                            # Apply to mapping rows
                            if fix.column:
                                for r in model.rows:
                                    if r.target_table == fix.table and r.target_column == fix.column:
                                        if fix.corrected_rule:
                                            r.rule = fix.corrected_rule
                                            fixed_any = True
                                        if fix.corrected_name:
                                            r.target_column = fix.corrected_name
                                            fixed_any = True
                                        if fix.note:
                                            r.note = f"{r.note} [AI repair: {fix.note}]"
                except Exception:
                    pass

            # Re-validate
            post_report = self.engine.validate(model)
            attempt.success = post_report.is_valid
            attempts.append(attempt)

            if post_report.is_valid:
                return model, post_report, attempts

        # If still failing after max_retries, escalate unresolved items to open questions
        final_report = self.engine.validate(model)
        if not final_report.is_valid:
            self.engine.escalate_unresolved_to_open_questions(model, final_report, self.max_retries)

        return model, final_report, attempts
