"""
Unit tests for Renderers (Excel workbook and Mermaid ERDs) and D6 Freeze Enforcement.
"""

import json
import os
import unittest
from pathlib import Path

import openpyxl

from src.models import CanonicalMappingModel
from src.renderers import ExcelMappingExporter, MermaidERDGenerator

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"


class TestRenderers(unittest.TestCase):

    def setUp(self):
        demo_model_path = DATA_DIR / "generated_model.json"
        if not demo_model_path.exists():
            demo_model_path = DATA_DIR / "canonical_demo_model.json"
        with open(demo_model_path, "r", encoding="utf-8") as f:
            self.model = CanonicalMappingModel(**json.load(f))

    def test_excel_export_creates_all_sheets(self):
        out_path = TEST_DIR / "test_out_workbook.xlsx"
        exporter = ExcelMappingExporter(self.model)
        saved = exporter.export(str(out_path))

        self.assertTrue(os.path.exists(saved))
        wb = openpyxl.load_workbook(saved)

        expected_sheets = [
            "Summary",
            "Bronze Mapping",
            "Silver Mapping",
            "Gold Mapping",
            "All Mappings",
            "Open questions",
            "Change log",
        ]
        for s in expected_sheets:
            self.assertIn(s, wb.sheetnames, f"Missing sheet: {s}")

        # Check Summary sheet title
        self.assertIn("Medallion Data Mapping Specification", str(wb["Summary"]["A1"].value))

        # Check row count in All Mappings
        self.assertGreater(wb["All Mappings"].max_row, 100)

        # Cleanup
        if os.path.exists(saved):
            os.remove(saved)

    def test_mermaid_erd_generator(self):
        out_dir = TEST_DIR / "test_erd_out"
        generator = MermaidERDGenerator(self.model)
        results = generator.export_all(str(out_dir))

        self.assertIn("gold_mmd", results)
        self.assertIn("silver_mmd", results)
        self.assertIn("bronze_mmd", results)
        self.assertIn("html_viewer", results)

        # Validate Gold ERD content
        with open(results["gold_mmd"], "r", encoding="utf-8") as f:
            gold_content = f.read()
        self.assertIn("erDiagram", gold_content)
        self.assertIn("DimBillTo", gold_content)
        self.assertIn("DimShipTo", gold_content)
        self.assertIn("FactInvoiceLine", gold_content)
        self.assertIn("bill_to_key PK", gold_content)

        # Cleanup
        for p in results.values():
            if os.path.exists(p):
                os.remove(p)
        if os.path.exists(out_dir):
            os.rmdir(out_dir)

    def test_d6_freeze_blocks_unreviewed_rows(self):
        # A fresh model with 'proposed' or 'needs approval' rows MUST NOT freeze under D6
        can, msg, counts = self.model.can_freeze()
        unreviewed = counts.get("proposed", 0) + counts.get("needs approval", 0)
        if unreviewed > 0:
            self.assertFalse(can)
            self.assertIn("Freeze blocked", msg)
            with self.assertRaises(ValueError):
                self.model.freeze()

        # Explicitly approving/rejecting all rows allows freeze
        for r in self.model.rows:
            if r.status in ("proposed", "needs approval"):
                r.status = "approved"

        can_now, msg_now, _ = self.model.can_freeze()
        self.assertTrue(can_now)
        self.model.freeze(version=2)
        self.assertTrue(self.model.frozen)
        self.assertEqual(self.model.version, 2)


if __name__ == "__main__":
    unittest.main()
