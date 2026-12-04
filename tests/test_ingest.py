"""Tests for Metadata Ingestion and Pre-checker."""

import unittest
from src.ingest import MetadataParser, check_upload_rows


class TestIngest(unittest.TestCase):

    def test_clean_csv_ingestion(self):
        dataset, report = MetadataParser.parse_csv("data/sample_upload_clean.csv")
        self.assertTrue(report.is_valid)
        self.assertEqual(len(dataset.tables), 3)
        self.assertIn("BILLTO", dataset.tables)
        self.assertIn("SHIPTO", dataset.tables)
        self.assertIn("INVLIN", dataset.tables)

    def test_planted_errors_csv(self):
        rows = MetadataParser.read_csv("data/sample_upload_with_errors.csv")
        issues = check_upload_rows(rows)
        blocking = [i for i in issues if i.severity == "Blocking"]
        weak = [i for i in issues if i.severity == "Weak"]

        # Verify B04 duplicate column
        b04 = [i for i in blocking if i.rule_id == "B04"]
        self.assertEqual(len(b04), 1)
        self.assertEqual(b04[0].table, "SHIPTO")
        self.assertEqual(b04[0].column, "STZIP")

        # Verify B01 missing nullable
        b01 = [i for i in blocking if i.rule_id == "B01"]
        self.assertEqual(len(b01), 1)
        self.assertEqual(b01[0].table, "INVLIN")
        self.assertEqual(b01[0].column, "ILTAX")

        # Verify weak issues (undescribed columns)
        self.assertGreaterEqual(len(weak), 5)

    def test_blocking_error_blocks_parsing(self):
        with self.assertRaises(ValueError) as ctx:
            MetadataParser.parse_csv("data/sample_upload_with_errors.csv", enforce_pre_check=True)
        self.assertIn("Cannot parse metadata due to blocking issues", str(ctx.exception))

    def test_template_csv_ingestion(self):
        dataset, report = MetadataParser.parse_csv("data/metadata_template.csv")
        self.assertTrue(report.is_valid)
        blocking = [i for i in report.issues if i.severity == "Blocking"]
        weak = [i for i in report.issues if i.severity == "Weak"]
        self.assertEqual(len(blocking), 0)
        self.assertEqual(len(weak), 0)
        self.assertEqual(len(dataset.tables), 3)

    def test_csv_content_and_legacy_header_repair(self):
        legacy_csv = (
            "\ufeffsystem_name,schema_name,table_name,column_name,data_type,length, precision, scale,nullable,is_pk,fk_reference,description,profile\n"
            'ERP_SYS,SALES,CUSTOMERS,CUST_ID,DECIMAL,"9,0",FALSE,TRUE,,Customer primary key,\n'
            'ERP_SYS,SALES,CUSTOMERS,CUST_NAME,VARCHAR,"100",FALSE,FALSE,,Customer full name,\n'
        )
        rows = MetadataParser.read_csv_content(legacy_csv)
        self.assertEqual(len(rows), 2)
        issues = check_upload_rows(rows)
        blocking = [i for i in issues if i.severity == "Blocking"]
        self.assertEqual(len(blocking), 0)
        dataset, report = MetadataParser.parse_rows(rows)
        self.assertTrue(report.is_valid)
        self.assertIn("CUSTOMERS", dataset.tables)
        self.assertEqual(dataset.tables["CUSTOMERS"].columns[0].data_type, "DECIMAL(9,0)")


if __name__ == "__main__":
    unittest.main()
