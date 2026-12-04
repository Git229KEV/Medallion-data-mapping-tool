"""
Unit tests for Phase 3 Output Renderers & Governance Engine.
"""

import json
import os
import shutil
import unittest
from pathlib import Path

import openpyxl

from src.models import CanonicalMappingModel
from src.phase3 import Phase3Engine

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"


class TestPhase3Engine(unittest.TestCase):

    def setUp(self):
        self.temp_out = TEST_DIR / "phase3_out"
        self.temp_erd = self.temp_out / "erd"
        self.temp_out.mkdir(parents=True, exist_ok=True)
        self.temp_erd.mkdir(parents=True, exist_ok=True)

        model_path = DATA_DIR / "generated_model.json"
        if not model_path.exists():
            model_path = DATA_DIR / "canonical_demo_model.json"

        with open(model_path, "r", encoding="utf-8") as f:
            self.model = CanonicalMappingModel(**json.load(f))

    def tearDown(self):
        if self.temp_out.exists():
            shutil.rmtree(self.temp_out, ignore_errors=True)

    def test_phase3_full_execution(self):
        engine = Phase3Engine()
        result = engine.run(
            model=self.model,
            output_dir=str(self.temp_out),
            erd_dir=str(self.temp_erd),
            approve_all=True,
            reviewer="Test Architect",
            version=1
        )

        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["model_version"], "v1.0")
        self.assertTrue(result["frozen"])
        self.assertIn("SATISFIED", result["freeze_policy"])

        # Check Frozen JSON
        frozen_json = Path(result["deliverables"]["frozen_model_json"])
        self.assertTrue(frozen_json.exists())
        with open(frozen_json, "r", encoding="utf-8") as f:
            frozen_data = json.load(f)
        self.assertTrue(frozen_data["frozen"])
        self.assertEqual(frozen_data["version"], 1)

        # Check Excel Workbook
        excel_path = Path(result["deliverables"]["excel_workbook"])
        self.assertTrue(excel_path.exists())
        wb = openpyxl.load_workbook(str(excel_path))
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
            self.assertIn(s, wb.sheetnames)

        # Check Mermaid ERD Files
        for key in ["erd_gold", "erd_silver", "erd_bronze", "erd_lineage", "erd_html_viewer"]:
            p = Path(result["deliverables"][key])
            self.assertTrue(p.exists(), f"Missing ERD deliverable: {key} at {p}")
            self.assertGreater(p.stat().st_size, 0)

        # Verify lineage ERD content
        with open(result["deliverables"]["erd_lineage"], "r", encoding="utf-8") as f:
            lineage_text = f.read()
        self.assertIn("flowchart LR", lineage_text)
        self.assertIn("BrzBillTo", lineage_text)
        self.assertIn("SlvBillTo", lineage_text)
        self.assertIn("DimBillTo", lineage_text)


if __name__ == "__main__":
    unittest.main()
