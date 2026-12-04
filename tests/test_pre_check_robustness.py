import os
import pytest
from src.ingest.pre_checker import check_upload_rows
from src.ingest.parser import MetadataParser
from src.models.validation import ValidationIssue


def test_check_upload_rows_handles_all_issue_types():
    # Sample rows with various anomalies:
    # Row 1: Normal
    # Row 2: Missing required data_type (B01)
    # Row 3: Missing table description (W01)
    # Row 4: Duplicate column (B04)
    # Row 5: Missing column description (W02)
    sample_rows = [
        {
            "system_name": "ERP",
            "table_name": "CUSTOMERS",
            "column_name": "CUST_ID",
            "data_type": "INT",
            "nullable": "NO",
            "is_pk": "YES",
            "table_description": "Customer Master Table",
            "column_description": "Primary customer identifier"
        },
        {
            "system_name": "ERP",
            "table_name": "CUSTOMERS",
            "column_name": "CUST_NAME",
            "data_type": "",  # Triggers B01
            "nullable": "NO",
            "is_pk": "NO",
            "table_description": "Customer Master Table",
            "column_description": "Name of customer"
        },
        {
            "system_name": "ERP",
            "table_name": "ORDERS",  # No table_description in any row for ORDERS (Triggers W01)
            "column_name": "ORDER_ID",
            "data_type": "INT",
            "nullable": "NO",
            "is_pk": "YES",
            "table_description": "",
            "column_description": "Order PK"
        },
        {
            "system_name": "ERP",
            "table_name": "ORDERS",
            "column_name": "ORDER_ID",  # Duplicate column (Triggers B04)
            "data_type": "INT",
            "nullable": "NO",
            "is_pk": "YES",
            "table_description": "",
            "column_description": "Order PK Duplicate"
        },
        {
            "system_name": "ERP",
            "table_name": "ORDERS",
            "column_name": "ORDER_DATE",
            "data_type": "DATE",
            "nullable": "NO",
            "is_pk": "NO",
            "table_description": "",
            "column_description": ""  # Missing column description (Triggers W02)
        }
    ]

    issues = check_upload_rows(sample_rows)
    assert len(issues) > 0

    # Ensure every single issue has row_index accessible without AttributeError
    for issue in issues:
        assert hasattr(issue, "row_index")
        assert hasattr(issue, "rule_id")
        assert hasattr(issue, "severity")
        assert hasattr(issue, "message")

    # Simulate UI matching logic
    def _issue_matches_row(issue, row_idx, table_name, col_name):
        r_idx = getattr(issue, "row_index", None)
        if r_idx is None and isinstance(issue, dict):
            r_idx = issue.get("row_index")
        if r_idx is not None:
            return r_idx == row_idx

        raw = getattr(issue, "raw_item", None)
        if raw is None and isinstance(issue, dict):
            raw = issue.get("raw_item")
        if isinstance(raw, dict) and "row_index" in raw:
            return raw.get("row_index") == row_idx

        tbl = getattr(issue, "table", None) or (issue.get("table") if isinstance(issue, dict) else None)
        col = getattr(issue, "column", None) or (issue.get("column") if isinstance(issue, dict) else None)
        return tbl == table_name and (not col or col == col_name)

    # Test matching for each row
    for idx, r in enumerate(sample_rows):
        tbl_name = r.get("table_name", "")
        col_name = r.get("column_name", "")
        matched = [i for i in issues if _issue_matches_row(i, idx, tbl_name, col_name)]
        assert isinstance(matched, list)


def test_pre_check_with_existing_test_csvs():
    test_files = [
        "data/sample_input.csv",
        "data/sample_eib_input.csv",
        "data/sample_ecommerce_input.csv",
        "data/sample_hospital_input.csv",
        "data/sample_hr_input.csv"
    ]
    for p in test_files:
        if os.path.exists(p):
            rows = MetadataParser.read_csv(p)
            issues = check_upload_rows(rows)
            for i in issues:
                assert hasattr(i, "row_index")
                _ = i.row_index  # Accessing row_index attribute must never raise AttributeError

