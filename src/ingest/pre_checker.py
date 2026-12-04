"""
Ingestion Pre-checker - Validates raw metadata uploads for Blocking and Weak findings.
Matches the logic demonstrated in the walkthrough:
- Blocking findings (B01, B04): Must be resolved before the model run can start.
- Weak findings (W01, W02): Warn about missing descriptions; columns will require human approval.
"""

from typing import List, Dict, Any, Tuple
from src.models.validation import ValidationIssue


REQUIRED_COLUMNS = ["system_name", "table_name", "column_name", "data_type", "nullable", "is_pk"]
OPTIONAL_COLUMNS = ["table_alias", "table_description", "column_alias", "column_description", "fk_reference", "pk_position"]


def check_upload_rows(rows: List[Dict[str, Any]]) -> List[ValidationIssue]:
    """
    Validates raw tabular upload rows before parsing into strongly typed models.
    Returns a list of ValidationIssues (Blocking or Weak).
    """
    issues: List[ValidationIssue] = []
    seen_columns_per_table: Dict[str, Dict[str, int]] = {}
    table_descriptions: Dict[str, str] = {}

    for idx, r in enumerate(rows):
        table = str(r.get("table_name", "") or "").strip()
        col = str(r.get("column_name", "") or "").strip()

        # Check required fields (B01)
        for req in REQUIRED_COLUMNS:
            val = r.get(req)
            if val is None or str(val).strip() == "":
                issues.append(
                    ValidationIssue(
                        rule_id="B01",
                        table=table or f"Row_{idx + 1}",
                        column=col,
                        severity="Blocking",
                        message=f"Required field '{req}' is empty.",
                        suggested_fix=f"Provide a value for '{req}'.",
                        raw_item={"row_index": idx, "field": req, "row": r},
                        row_index=idx
                    )
                )

        if not table or not col:
            continue

        # Check duplicates (B04)
        if table not in seen_columns_per_table:
            seen_columns_per_table[table] = {}
        
        if col in seen_columns_per_table[table]:
            first_idx = seen_columns_per_table[table][col]
            issues.append(
                ValidationIssue(
                    rule_id="B04",
                    table=table,
                    column=col,
                    severity="Blocking",
                    message=f"Column '{col}' appears twice in table '{table}'. Remove or rename one row.",
                    suggested_fix="Delete or rename the duplicate column row.",
                    raw_item={"row_index": idx, "first_seen_index": first_idx, "row": r},
                    row_index=idx
                )
            )
        else:
            seen_columns_per_table[table][col] = idx

        # Track table description
        tbl_desc = r.get("table_description")
        if tbl_desc and str(tbl_desc).strip():
            table_descriptions[table] = str(tbl_desc).strip()

        # Check column description (W02)
        col_desc = r.get("column_description") or r.get("description")
        if not col_desc or not str(col_desc).strip():
            issues.append(
                ValidationIssue(
                    rule_id="W02",
                    table=table,
                    column=col,
                    severity="Weak",
                    message=f"No description for '{table}.{col}'. The generated mapping will require human approval.",
                    suggested_fix="Provide a description or approve manually during review.",
                    raw_item={"row_index": idx, "row": r},
                    row_index=idx
                )
            )

    # Check table descriptions (W01) only when table_description column is present in schema
    has_table_desc_column = any("table_description" in r for r in rows)
    if has_table_desc_column:
        for table in seen_columns_per_table.keys():
            if table not in table_descriptions:
                issues.append(
                    ValidationIssue(
                        rule_id="W01",
                        table=table,
                        column=None,
                        severity="Weak",
                        message=f"Table '{table}' has no description.",
                        suggested_fix="Provide a business summary of what this table stores.",
                        raw_item={"table": table},
                        row_index=None
                    )
                )

    return issues
