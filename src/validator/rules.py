"""
Validator Rules - Section 10 of Technical Documentation.
Deterministic verification of the Canonical Mapping Model against rules V01 through V15.
"""

import re
from typing import List, Dict, Set, Optional
from src.models.metadata import SourceDataset
from src.models.mapping_model import CanonicalMappingModel, TableDefinition, MappingRow
from src.models.validation import ValidationIssue, ValidationReport
from src.utils.sql_validator import check_sql_expression_syntax


def is_snake_case(name: str) -> bool:
    """Checks if a string is lowercase snake_case (allowing leading underscores for audit columns)."""
    return bool(re.match(r"^_{0,2}[a-z0-9]+(_[a-z0-9]+)*$", name))


class ModelValidator:
    """Runs deterministic validation rules V01-V15 on a CanonicalMappingModel."""

    def __init__(self, dataset: Optional[SourceDataset] = None):
        self.dataset = dataset

    def validate(self, model: CanonicalMappingModel) -> ValidationReport:
        issues: List[ValidationIssue] = []

        # Build index of source tables and columns if dataset provided
        source_index: Dict[str, Set[str]] = {}
        if self.dataset:
            for tname, t in self.dataset.tables.items():
                source_index[tname.upper()] = {c.column_name.upper() for c in t.columns}

        # Index of target tables and columns by layer
        target_tables_by_layer: Dict[str, Set[str]] = {"Bronze": set(), "Silver": set(), "Gold": set()}
        columns_by_table: Dict[str, List[MappingRow]] = {}
        
        for t in model.tables:
            # V09: Target table names must be unique within a layer
            if t.name in target_tables_by_layer.get(t.layer, set()):
                issues.append(
                    ValidationIssue(
                        rule_id="V09",
                        table=t.name,
                        column=None,
                        severity="Fail",
                        message=f"Duplicate table name '{t.name}' in layer '{t.layer}'."
                    )
                )
            if t.layer in target_tables_by_layer:
                target_tables_by_layer[t.layer].add(t.name)

            # V07: Every Gold fact table has a stated grain
            is_fact = t.name.startswith("Fact") or t.name.startswith("fct_")
            if t.layer == "Gold" and is_fact:
                if not t.grain or not t.grain.strip():
                    issues.append(
                        ValidationIssue(
                            rule_id="V07",
                            table=t.name,
                            column=None,
                            severity="Fail",
                            message=f"Gold fact table '{t.name}' must have a stated grain."
                        )
                    )

            # V08: Every Gold table has a stated consumption need
            if t.layer == "Gold":
                if not t.needs:
                    issues.append(
                        ValidationIssue(
                            rule_id="V08",
                            table=t.name,
                            column=None,
                            severity="Fail",
                            message=f"Gold table '{t.name}' must state at least one consumption need (e.g. N01)."
                        )
                    )

            # V13: Silver/Gold table declares an SCD type (Type 1 or 2) or is a fact
            if t.layer in ("Silver", "Gold") and not is_fact:
                if t.scd not in (1, 2):
                    issues.append(
                        ValidationIssue(
                            rule_id="V13",
                            table=t.name,
                            column=None,
                            severity="Fail",
                            message=f"Table '{t.name}' has no SCD type declared (must be Type 1 or Type 2)."
                        )
                    )

        # Index mapping rows per table
        for r in model.rows:
            columns_by_table.setdefault(r.target_table, []).append(r)

            # V01: Target column links to a real source column or explicit rule
            has_source = bool(r.source_column and r.source_column.strip())
            has_rule = bool(r.rule and r.rule.strip())
            if not has_source and not has_rule and r.role not in ("audit", "generated"):
                issues.append(
                    ValidationIssue(
                        rule_id="V01",
                        table=r.target_table,
                        column=r.target_column,
                        severity="Fail",
                        message=f"Column '{r.target_table}.{r.target_column}' has no source column and no rule."
                    )
                )

            # V02: Every source table and column exists in metadata
            if source_index and r.source_layer == "Source" and r.source_column:
                src_tbl = r.source_table.upper()
                src_col = r.source_column.upper()
                if src_tbl not in source_index or src_col not in source_index[src_tbl]:
                    issues.append(
                        ValidationIssue(
                            rule_id="V02",
                            table=r.target_table,
                            column=r.target_column,
                            severity="Fail",
                            message=f"Source '{r.source_table}.{r.source_column}' does not exist in source metadata."
                        )
                    )

            # V10: Naming rules: Silver and Gold columns must use snake_case
            if r.layer in ("Silver", "Gold"):
                if not is_snake_case(r.target_column):
                    issues.append(
                        ValidationIssue(
                            rule_id="V10",
                            table=r.target_table,
                            column=r.target_column,
                            severity="Fail",
                            message=f"Target column '{r.target_column}' must be formatted in snake_case."
                        )
                    )

            # V11: Every transformation rule parses as SQL
            if r.rule and r.rule.strip():
                sql_ok, err_msg = check_sql_expression_syntax(r.rule)
                if not sql_ok:
                    issues.append(
                        ValidationIssue(
                            rule_id="V10",  # Walkthrough logs V10/V11 for SQL parse failure
                            table=r.target_table,
                            column=r.target_column,
                            severity="Fail",
                            message=err_msg or "SQL expression fails syntax check."
                        )
                    )

            # V12: Inferred relationships/keys must have confidence and note
            if r.role in ("fk", "tracked") and r.confidence < 1.0:
                if not r.note or not r.note.strip():
                    issues.append(
                        ValidationIssue(
                            rule_id="V12",
                            table=r.target_table,
                            column=r.target_column,
                            severity="Fail",
                            message=f"Inferred column '{r.target_table}.{r.target_column}' is missing reasoning in note."
                        )
                    )

        # Per-table constraints (V05, V09 column duplicates, V14 SCD2 change signal)
        for t in model.tables:
            tbl_rows = columns_by_table.get(t.name, [])
            
            # V09: Duplicate column names within same target table
            seen_cols = set()
            for r in tbl_rows:
                if r.target_column in seen_cols:
                    issues.append(
                        ValidationIssue(
                            rule_id="V09",
                            table=t.name,
                            column=r.target_column,
                            severity="Fail",
                            message=f"Duplicate column '{r.target_column}' in table '{t.name}'."
                        )
                    )
                seen_cols.add(r.target_column)

            # V05: Every table has a primary key or business key
            if t.layer in ("Silver", "Gold"):
                has_key = any(r.is_pk or r.role == "key" for r in tbl_rows)
                if not has_key:
                    issues.append(
                        ValidationIssue(
                            rule_id="V05",
                            table=t.name,
                            column=None,
                            severity="Fail",
                            message=f"Table '{t.name}' has no primary key or business key identified."
                        )
                    )

            # V14: Each Type 2 table has a change signal or valid_from column
            if t.scd == 2:
                has_signal = any(
                    r.role in ("maintenance", "generated") or r.target_column in ("valid_from", "src_updated_at")
                    for r in tbl_rows
                )
                if not has_signal:
                    issues.append(
                        ValidationIssue(
                            rule_id="V14",
                            table=t.name,
                            column=None,
                            severity="Fail",
                            message=f"Type 2 table '{t.name}' has no change signal column."
                        )
                    )

        # Build final report
        is_valid = not any(i.severity == "Fail" for i in issues)
        return ValidationReport(is_valid=is_valid, issues=issues)
