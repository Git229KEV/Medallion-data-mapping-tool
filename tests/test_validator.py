"""Tests for Deterministic Validation Engine (Rules V01-V15)."""

import json
import unittest
from src.ingest import MetadataParser
from src.models import CanonicalMappingModel
from src.validator import ValidationEngine


class TestValidator(unittest.TestCase):

    def test_validator_detects_syntax_error(self):
        dataset, _ = MetadataParser.parse_csv("data/sample_upload_clean.csv")
        with open("data/canonical_demo_model.json", "r", encoding="utf-8") as f:
            raw = json.load(f)

        # Break SQL syntax
        for r in raw["rows"]:
            if r["target_table"] == "DimBillTo" and r["target_column"] == "city":
                r["rule"] = "INITCAP(TRIM(BTCITY)"

        model = CanonicalMappingModel(**raw)
        engine = ValidationEngine(dataset=dataset)
        report = engine.validate(model)

        syntax_issues = [i for i in report.issues if i.table == "DimBillTo" and i.column == "city"]
        self.assertGreaterEqual(len(syntax_issues), 1)
        self.assertIn("SQL does not parse", syntax_issues[0].message)

    def test_validator_detects_missing_scd_type(self):
        dataset, _ = MetadataParser.parse_csv("data/sample_upload_clean.csv")
        with open("data/canonical_demo_model.json", "r", encoding="utf-8") as f:
            raw = json.load(f)

        # Remove SCD from a dimension table
        for t in raw["tables"]:
            if t["name"] == "DimShipTo":
                t["scd"] = None

        model = CanonicalMappingModel(**raw)
        engine = ValidationEngine(dataset=dataset)
        report = engine.validate(model)

        scd_issues = [i for i in report.issues if i.rule_id == "V13" and i.table == "DimShipTo"]
        self.assertEqual(len(scd_issues), 1)
        self.assertIn("no SCD type declared", scd_issues[0].message)

    def test_validator_detects_nonexistent_source_column(self):
        dataset, _ = MetadataParser.parse_csv("data/sample_upload_clean.csv")
        with open("data/canonical_demo_model.json", "r", encoding="utf-8") as f:
            raw = json.load(f)

        raw["rows"].append({
            "row_id": "M888",
            "layer": "Gold",
            "source_layer": "Source",
            "source_system": "AS400_DEMO",
            "source_table": "INVLIN",
            "source_column": "GHOST_COLUMN",
            "target_table": "FactInvoiceLine",
            "target_column": "ghost_column",
            "target_type": "VARCHAR(20)",
            "rule": "GHOST_COLUMN",
            "status": "proposed"
        })

        model = CanonicalMappingModel(**raw)
        engine = ValidationEngine(dataset=dataset)
        report = engine.validate(model)

        ghost_issues = [i for i in report.issues if i.rule_id == "V02" and i.column == "ghost_column"]
        self.assertEqual(len(ghost_issues), 1)
        self.assertIn("does not exist in source metadata", ghost_issues[0].message)


if __name__ == "__main__":
    unittest.main()
