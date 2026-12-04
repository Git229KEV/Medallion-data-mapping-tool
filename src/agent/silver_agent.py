"""
Silver Layer Conforming Agent - Stage 5.
Designs conformed Silver tables and column transformation rules.
Supports LLM-based design generation via ProviderRouter with intelligent deterministic heuristics.
"""

import json
import re
from typing import List, Tuple, Dict, Any, Optional, Set
from src.models.metadata import SourceDataset, TableMetadata, ColumnMetadata
from src.models.mapping_model import TableDefinition, MappingRow
from src.agent.schemas import SilverDesignOutput, SilverTableDesign, SilverColumnMapping
from src.agent.prompts import SILVER_DESIGN_SYSTEM_PROMPT
from src.providers.router import ProviderRouter
from src.utils.agent_fixes import to_pascal, target_type, is_measure, tokens


def to_snake_case(s: str) -> str:
    """Converts legacy source column name or camelCase to snake_case."""
    s = s.strip()
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    s = re.sub(r"[-\s]+", "_", s)
    return s.lower()


class SilverAgent:
    """Designs the Silver conformed layer."""

    def __init__(self, router: Optional[ProviderRouter] = None, prefix: str = "Slv", scd2_tables: Optional[Set[str]] = None):
        self.router = router or ProviderRouter()
        self.prefix = prefix
        self.scd2_tables = {t.lower() for t in (scd2_tables or [])}

    def _generate_via_llm(self, table_meta: TableMetadata, dataset: SourceDataset) -> Optional[SilverTableDesign]:
        """Requests Silver design from the LLM provider."""
        table_summary = {
            "source_table": table_meta.table_name,
            "description": table_meta.table_description or "",
            "columns": [
                {
                    "name": c.column_name,
                    "type": c.data_type,
                    "nullable": c.nullable,
                    "is_pk": c.is_pk,
                    "fk_reference": c.fk_reference or "",
                    "description": c.description or ""
                }
                for c in table_meta.columns
            ]
        }
        prompt = (
            f"Design the Silver table and conformed column mappings for source table:\n"
            f"```json\n{json.dumps(table_summary, indent=2)}\n```\n\n"
            "Return valid JSON matching the SilverTableDesign schema."
        )

        try:
            return self.router.generate_structured(
                prompt=prompt,
                response_model=SilverTableDesign,
                system_prompt=SILVER_DESIGN_SYSTEM_PROMPT,
                task_type="design"
            )
        except Exception:
            return None

    def design_table_heuristic(
        self, table_meta: TableMetadata, dataset: SourceDataset, bronze_table_name: str
    ) -> SilverTableDesign:
        """
        Deterministic, rule-based design fallback implementing Medallion conforming guidelines.
        """
        source_name = table_meta.table_name.upper()
        clean_name = to_pascal(table_meta.table_name)
        target_table = f"{self.prefix}{clean_name}"

        # S1: SCD Type 2 requires tracking signal + being in declared scd2_tables
        has_change_signal = any(
            re.search(r"(upd|modif|chang).*(dt|ts|date|time|at)$", c.column_name, re.I)
            for c in table_meta.columns
        )
        is_scd2 = table_meta.table_name.lower() in self.scd2_tables and has_change_signal
        scd_type = 2 if is_scd2 else 1
        t_desc = (table_meta.table_description or "").strip()
        if is_scd2:
            grain = "one row per version"
        elif t_desc and ("one row" in t_desc.lower() or "each " in t_desc.lower()):
            grain = t_desc.rstrip(".")
        else:
            grain = "one row per source key"

        business_keys = []
        columns: List[SilverColumnMapping] = []

        for col in table_meta.columns:
            cname = col.column_name.upper()
            has_desc = bool(col.description and str(col.description).strip())
            dtype = col.data_type.upper()
            c_target_type = target_type(col)

            # S5: Rule mappings - Primary or natural key (could also be an FK in composite keys)
            if col.is_pk or ("CUST" in cname and ("BT" in cname or "ST" in cname and "SHIP" in cname) and not col.fk_reference):
                tgt_col = to_snake_case(col.column_alias or col.column_name)
                if not tgt_col.endswith("_id") and not tgt_col.endswith("_key") and not tgt_col.endswith("_number"):
                    tgt_col += "_id"
                if col.is_pk:
                    business_keys.append(tgt_col)

                rule = f"CAST({col.column_name} AS INTEGER)" if ("DEC" in dtype or "INT" in dtype) and c_target_type == "INTEGER" else col.column_name
                is_fk = bool(col.fk_reference)
                ref_str = None
                if is_fk:
                    ref_parts = col.fk_reference.split(".", 1)
                    ref_tbl_p = to_pascal(ref_parts[0].strip())
                    ref_col_p = to_snake_case(ref_parts[1].strip() if len(ref_parts) > 1 else col.column_name)
                    ref_str = f"{self.prefix}{ref_tbl_p}.{ref_col_p}"

                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column=tgt_col,
                        target_type=c_target_type,
                        rule=rule,
                        role="key",
                        scd_tracked=False,
                        confidence=0.96,
                        note="Primary business key (composite foreign key)." if is_fk else "Natural business key.",
                        is_pk=col.is_pk,
                        is_fk=is_fk,
                        references=ref_str,
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            elif col.fk_reference:
                # Declared FK from source metadata
                tgt_col = to_snake_case(col.column_alias or col.column_name)
                ref_parts = col.fk_reference.split(".", 1)
                ref_src_tbl = ref_parts[0].strip()
                ref_src_col = ref_parts[1].strip() if len(ref_parts) > 1 else col.column_name
                ref_slv_tbl = f"{self.prefix}{to_pascal(ref_src_tbl)}"
                ref_slv_col = to_snake_case(ref_src_col)
                rule = f"CAST({col.column_name} AS INTEGER)" if ("DEC" in dtype or "INT" in dtype) and c_target_type == "INTEGER" else col.column_name
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column=tgt_col,
                        target_type=c_target_type,
                        rule=rule,
                        role="fk",
                        confidence=0.96,
                        note=f"Declared foreign key referencing {ref_slv_tbl}.{ref_slv_col}.",
                        is_fk=True,
                        references=f"{ref_slv_tbl}.{ref_slv_col}",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            elif "INSDT" in cname or "INSTS" in cname:
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column="src_inserted_at",
                        target_type="TIMESTAMP",
                        rule=f"{col.column_name}" if "TIMESTAMP" in dtype else f"TO_TIMESTAMP(CAST({col.column_name} AS VARCHAR(8)), 'YYYYMMDD')",
                        role="maintenance",
                        confidence=0.96,
                        note="Change signal. Used as watermark. Not part of the record hash.",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            elif "UPDDT" in cname or "UPDTS" in cname:
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column="src_updated_at",
                        target_type="TIMESTAMP",
                        rule=f"{col.column_name}" if "TIMESTAMP" in dtype else f"TO_TIMESTAMP(CAST({col.column_name} AS VARCHAR(8)), 'YYYYMMDD')",
                        role="maintenance",
                        confidence=0.96,
                        note="Change signal. Used as watermark. Not part of the record hash.",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            elif "UPDUS" in cname:
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column="src_updated_by",
                        target_type="VARCHAR(10)",
                        rule=f"TRIM({col.column_name})",
                        role="maintenance",
                        confidence=0.96,
                        note="Change signal. Used as watermark. Not part of the record hash.",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            elif "HCUST" in cname or "LCUST" in cname:
                tgt_col = "hierarchy_customer_id" if "HCUST" in cname else "previous_hierarchy_customer_id"
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column=tgt_col,
                        target_type="INTEGER",
                        rule=f"CAST({col.column_name} AS INTEGER)",
                        role="tracked",
                        scd_tracked=True,
                        confidence=0.84,
                        note="Tracked column. A change creates a new version (Type 2).",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            elif "BTCUST" in cname and source_name != "BILLTO":
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column="bill_to_id",
                        target_type="INTEGER",
                        rule=f"CAST({col.column_name} AS INTEGER)",
                        role="fk",
                        confidence=0.74,
                        note="Foreign key inferred. The source does not declare it.",
                        is_fk=True,
                        references=f"{self.prefix}BillTo.bill_to_id",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            # S3: Target type preservation & exact measure detection
            elif is_measure(col):
                tgt_col = to_snake_case(col.column_alias or col.column_name)
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column=tgt_col,
                        target_type=c_target_type,
                        rule=f"COALESCE({col.column_name}, 0)",
                        role="measure",
                        confidence=0.96,
                        note=col.description or "Numeric business measure.",
                        nullable=col.nullable,
                        individual_review_required=True
                    )
                )

            # S2: Status decode only when allowed_values code list is provided by metadata
            elif getattr(col, "allowed_values", None) and "|" in str(col.allowed_values):
                val_list = [v.strip() for v in str(col.allowed_values).split("|") if v.strip()]
                # If short code values like A|I|H, build CASE mapping
                when_clauses = " ".join([f"WHEN '{v}' THEN '{v}'" for v in val_list])
                rule_str = f"CASE {col.column_name} {when_clauses} ELSE 'Unknown' END"
                tgt_col = to_snake_case(col.column_alias or col.column_name)
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column=tgt_col,
                        target_type=c_target_type,
                        rule=rule_str,
                        role="plain",
                        confidence=0.92,
                        note=f"Standardized against allowed domain: {col.allowed_values}.",
                        nullable=col.nullable
                    )
                )

            else:
                # Plain column
                tgt_col = to_snake_case(col.column_alias or col.column_name)
                rule = f"INITCAP(TRIM({col.column_name}))" if "city" in tokens(col.column_name) else f"TRIM({col.column_name})" if "CHAR" in dtype or "VARCHAR" in dtype else col.column_name
                conf = 0.96 if has_desc else 0.52
                note = "" if has_desc else "No source description. Name proposed from the column name only."
                columns.append(
                    SilverColumnMapping(
                        source_column=col.column_name,
                        target_column=tgt_col,
                        target_type=c_target_type,
                        rule=rule,
                        role="plain",
                        confidence=conf,
                        note=note,
                        nullable=col.nullable,
                        individual_review_required=not has_desc
                    )
                )

        # For SCD Type 2 tables, inject versioning columns
        if is_scd2:
            columns.append(
                SilverColumnMapping(
                    source_column="",
                    target_column="valid_from",
                    target_type="TIMESTAMP",
                    rule="src_updated_at of the first version; the change timestamp of later versions",
                    role="generated",
                    confidence=0.88
                )
            )
            columns.append(
                SilverColumnMapping(
                    source_column="",
                    target_column="valid_to",
                    target_type="TIMESTAMP",
                    rule="start of the next version, or 9999-12-31 for the current version",
                    role="generated",
                    confidence=0.88
                )
            )
            columns.append(
                SilverColumnMapping(
                    source_column="",
                    target_column="is_current",
                    target_type="BOOLEAN",
                    rule="valid_to = TIMESTAMP '9999-12-31 00:00:00'",
                    role="generated",
                    confidence=0.88
                )
            )

        return SilverTableDesign(
            source_table=bronze_table_name,
            target_table=target_table,
            scd_type=scd_type,
            grain=grain,
            business_keys=business_keys or [columns[0].target_column],
            columns=columns
        )

    def generate(
        self, dataset: SourceDataset, bronze_tables: List[TableDefinition], start_row_id: int = 100
    ) -> Tuple[List[TableDefinition], List[MappingRow]]:
        """
        Executes Stage 5 Silver design generation for all ingested tables.
        """
        tables: List[TableDefinition] = []
        rows: List[MappingRow] = []
        current_id = start_row_id

        for b_table in bronze_tables:
            src_name = b_table.source
            if src_name not in dataset.tables:
                continue
            table_meta = dataset.tables[src_name]

            # Try LLM first if available, fallback to heuristics
            design = None
            if self.router.local_provider.is_available() or self.router.remote_provider.is_configured():
                design = self._generate_via_llm(table_meta, dataset)

            if not design:
                design = self.design_table_heuristic(table_meta, dataset, b_table.name)
            else:
                if not design.target_table.startswith(self.prefix):
                    design.target_table = f"{self.prefix}{to_pascal(table_meta.table_name)}"
                fk_by_src = {c.column_name.upper(): c.fk_reference for c in table_meta.columns if c.fk_reference}
                for col_map in design.columns:
                    src_u = (col_map.source_column or "").upper()
                    if src_u in fk_by_src and not col_map.is_pk:
                        ref_parts = fk_by_src[src_u].split(".", 1)
                        ref_src_tbl = ref_parts[0].strip()
                        ref_src_col = ref_parts[1].strip() if len(ref_parts) > 1 else col_map.source_column
                        ref_slv_tbl = f"{self.prefix}{to_pascal(ref_src_tbl)}"
                        ref_slv_col = to_snake_case(ref_src_col)
                        col_map.role = "fk"
                        col_map.is_fk = True
                        col_map.references = col_map.references or f"{ref_slv_tbl}.{ref_slv_col}"
                        if not col_map.note:
                            col_map.note = f"Declared foreign key referencing {col_map.references}."

            # Table Definition
            t_def = TableDefinition(
                name=design.target_table,
                layer="Silver",
                scd=design.scd_type,
                source=b_table.name,
                grain=design.grain,
                needs=[]
            )
            tables.append(t_def)

            # Mapping Rows
            for col_map in design.columns:
                row_id = f"M{current_id:03d}"
                current_id += 1

                # Check if requires approval (e.g. low confidence or no description)
                needs_approval = col_map.individual_review_required or col_map.confidence < 0.8
                status = "needs approval" if needs_approval else "proposed"

                r = MappingRow(
                    row_id=row_id,
                    layer="Silver",
                    source_layer="Bronze",
                    source_system=dataset.system_name,
                    source_table=b_table.name,
                    source_column=col_map.source_column,
                    source_type=None,
                    target_table=design.target_table,
                    target_column=col_map.target_column,
                    target_type=col_map.target_type,
                    rule=col_map.rule,
                    role=col_map.role,
                    has_desc=not ("No source description" in col_map.note),
                    individual=col_map.individual_review_required,
                    is_pk=col_map.is_pk,
                    is_fk=col_map.is_fk,
                    references=col_map.references,
                    nullable=col_map.nullable,
                    confidence=col_map.confidence,
                    status=status,
                    note=col_map.note,
                    scd_type=design.scd_type,
                    lineage_ok=True
                )
                rows.append(r)

        return tables, rows
