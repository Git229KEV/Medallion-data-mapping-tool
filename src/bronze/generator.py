"""
Bronze Layer Generator - Deterministic Code (No Agent Needed).
Section 5 (Stage 4) and Section 6 of Technical Documentation.
Copies source tables as-is and injects the 4 mandatory audit columns.
"""

from typing import List, Tuple
from src.models.metadata import SourceDataset, TableMetadata, ColumnMetadata
from src.models.mapping_model import TableDefinition, MappingRow


# Mandatory audit columns required by Section 6, Rule 3
AUDIT_COLUMNS = [
    {
        "column": "_source_system",
        "type": "VARCHAR(30)",
        "rule_template": "'{system_name}'"
    },
    {
        "column": "_ingested_at",
        "type": "TIMESTAMP",
        "rule_template": "CURRENT_TIMESTAMP"
    },
    {
        "column": "_batch_id",
        "type": "VARCHAR(40)",
        "rule_template": "${batch_id}"
    },
    {
        "column": "_record_hash",
        "type": "VARCHAR(64)",
        "rule_template": "SHA256(<non-maintenance columns>)"
    }
]


def format_bronze_table_name(source_table: str, prefix: str = "Brz") -> str:
    """Formats bronze table name using standard prefix."""
    # If source is all-caps BILLTO, format as BrzBillTo (or Brz_BILLTO)
    clean_name = source_table.strip()
    if prefix.endswith("_"):
        return f"{prefix}{clean_name.lower()}"
    
    # PascalCase prefix style: Brz + Capitalized Name
    capitalized = clean_name.capitalize()
    return f"{prefix}{capitalized}"


class BronzeGenerator:
    """Generates Bronze layer tables and mapping rows deterministically."""

    def __init__(self, prefix: str = "Brz"):
        self.prefix = prefix

    def generate(
        self, dataset: SourceDataset, start_row_id: int = 1
    ) -> Tuple[List[TableDefinition], List[MappingRow]]:
        """
        Generates Bronze TableDefinitions and MappingRows from ingested source metadata.
        """
        tables: List[TableDefinition] = []
        rows: List[MappingRow] = []
        current_id = start_row_id

        for source_name, meta in dataset.tables.items():
            bronze_name = format_bronze_table_name(source_name, self.prefix)
            
            # Bronze Table Definition
            table_def = TableDefinition(
                name=bronze_name,
                layer="Bronze",
                scd=None,
                source=source_name,
                grain="as source",
                needs=[]
            )
            tables.append(table_def)

            # Copy source columns as-is
            for col in meta.columns:
                row_id = f"M{current_id:03d}"
                current_id += 1
                has_description = bool(col.description and str(col.description).strip())
                
                mapping_row = MappingRow(
                    row_id=row_id,
                    layer="Bronze",
                    source_layer="Source",
                    source_system=dataset.system_name,
                    source_table=source_name,
                    source_column=col.column_name,
                    source_type=col.data_type,
                    target_table=bronze_name,
                    target_column=col.column_name,
                    target_type=col.data_type,
                    rule="copy as is",
                    role="",
                    has_desc=has_description,
                    individual=False,
                    confidence=1.0 if has_description else 0.9,
                    status="proposed",
                    lineage_ok=True,
                    is_pk=col.is_pk,
                    nullable=col.nullable
                )
                rows.append(mapping_row)

            # Inject the 4 technical audit columns
            for audit in AUDIT_COLUMNS:
                row_id = f"M{current_id:03d}"
                current_id += 1
                rule_val = audit["rule_template"].replace("{system_name}", dataset.system_name)

                audit_row = MappingRow(
                    row_id=row_id,
                    layer="Bronze",
                    source_layer="Generated",
                    source_system=dataset.system_name,
                    source_table=source_name,
                    source_column="",
                    source_type=None,
                    target_table=bronze_name,
                    target_column=audit["column"],
                    target_type=audit["type"],
                    rule=rule_val,
                    role="audit",
                    has_desc=True,
                    individual=False,
                    confidence=1.0,
                    status="proposed",
                    lineage_ok=True,
                    is_pk=False,
                    nullable=False
                )
                rows.append(audit_row)

        return tables, rows
