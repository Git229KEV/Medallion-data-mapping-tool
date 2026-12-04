"""Tests for Pydantic Canonical Mapping and Metadata Models."""

import json
import unittest
from src.models import (
    ColumnMetadata,
    SourceDataset,
    TableDefinition,
    MappingRow,
    CanonicalMappingModel
)


class TestModels(unittest.TestCase):

    def test_column_metadata_serialization(self):
        col = ColumnMetadata(
            system_name="AS400_DEMO",
            table_name="BILLTO",
            column_name="BTCUST",
            data_type="DEC(9,0)",
            nullable=False,
            is_pk=True,
            description="Bill-to customer ID"
        )
        data = col.model_dump()
        self.assertEqual(data["column_name"], "BTCUST")
        self.assertFalse(data["nullable"])
        self.assertTrue(data["is_pk"])

    def test_source_dataset_add_column(self):
        ds = SourceDataset(system_name="TEST_SYS")
        col1 = ColumnMetadata(
            system_name="TEST_SYS",
            table_name="CUSTOMERS",
            column_name="CUST_ID",
            data_type="INT",
            nullable=False,
            is_pk=True
        )
        ds.add_column(col1)
        self.assertIn("CUSTOMERS", ds.tables)
        self.assertEqual(len(ds.tables["CUSTOMERS"].columns), 1)

    def test_canonical_mapping_model_load_demo(self):
        with open("data/canonical_demo_model.json", "r", encoding="utf-8") as f:
            raw = json.load(f)
        model = CanonicalMappingModel(**raw)
        self.assertEqual(model.system, "AS400_DEMO")
        self.assertEqual(len(model.tables), 9)
        self.assertEqual(len(model.rows), 125)
        self.assertIsNotNone(model.get_table("SlvShipTo"))
        self.assertEqual(model.get_table("SlvShipTo").scd, 2)


if __name__ == "__main__":
    unittest.main()
