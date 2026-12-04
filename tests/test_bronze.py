"""Tests for Bronze Layer Generator."""

import unittest
from src.ingest import MetadataParser
from src.bronze import BronzeGenerator, AUDIT_COLUMNS


class TestBronze(unittest.TestCase):

    def test_bronze_generation(self):
        dataset, _ = MetadataParser.parse_csv("data/sample_upload_clean.csv")
        gen = BronzeGenerator(prefix="Brz")
        tables, rows = gen.generate(dataset)

        self.assertEqual(len(tables), 3)
        table_names = {t.name for t in tables}
        self.assertIn("BrzBillto", table_names)
        self.assertIn("BrzShipto", table_names)
        self.assertIn("BrzInvlin", table_names)

        # Check each Bronze table has 4 audit columns
        for t in tables:
            t_rows = [r for r in rows if r.target_table == t.name]
            audit_rows = [r for r in t_rows if r.role == "audit"]
            self.assertEqual(len(audit_rows), 4)
            audit_cols = {r.target_column for r in audit_rows}
            self.assertEqual(audit_cols, {"_source_system", "_ingested_at", "_batch_id", "_record_hash"})

        # Check source column copy
        billto_cust = next(r for r in rows if r.target_table == "BrzBillto" and r.target_column == "BTCUST")
        self.assertEqual(billto_cust.rule, "copy as is")
        self.assertEqual(billto_cust.target_type, "DEC(9,0)")


if __name__ == "__main__":
    unittest.main()
