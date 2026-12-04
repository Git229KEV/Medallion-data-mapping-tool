"""
End-to-End Medallion Data Mapping Pipeline.
Coordinates all 8 processing stages: Ingest -> Bronze -> Silver -> Gold -> Validate & Repair.
"""

import csv
import json
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

from src.models.metadata import SourceDataset
from src.models.mapping_model import (
    CanonicalMappingModel,
    TableDefinition,
    MappingRow,
    Relationship,
    OpenQuestion
)
from src.models.validation import ValidationReport, RepairAttempt
from src.ingest import MetadataParser
from src.bronze import BronzeGenerator
from src.agent.classify_agent import ClassifyAgent
from src.agent.silver_agent import SilverAgent
from src.agent.gold_agent import GoldAgent
from src.agent.repair_orchestrator import RepairOrchestrator
from src.providers.router import ProviderRouter
from src.memory.cognee_memory import CogneeMetadataMemory


class MappingPipeline:
    """End-to-end execution pipeline for the Medallion Data Mapping Tool."""

    def __init__(self, config_path: str = "config.yaml"):
        self.router = ProviderRouter(config_path=config_path)
        self.classify_agent = ClassifyAgent(router=self.router)
        self.bronze_gen = BronzeGenerator(prefix="Brz")
        self.silver_agent = SilverAgent(router=self.router, prefix="Slv")
        self.gold_agent = GoldAgent(router=self.router)
        self.memory = CogneeMetadataMemory()
        self.last_classifications = None

    def load_consumption_needs(self, needs_csv_path: Optional[str] = None) -> List[Dict[str, Any]]:
        """Loads business consumption needs from CSV."""
        if not needs_csv_path or not Path(needs_csv_path).exists():
            default_path = Path("data/consumption_needs.csv")
            if default_path.exists():
                needs_csv_path = str(default_path)
            else:
                return [{"need_id": "N01", "title": "Default Reporting", "grain": "one row per transaction"}]

        needs = []
        with open(needs_csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for r in reader:
                needs.append(dict(r))
        return needs

    def run(
        self,
        csv_path: str,
        needs_csv_path: Optional[str] = None,
        max_repair_retries: int = 3,
        heuristic_only: bool = False
    ) -> Tuple[CanonicalMappingModel, ValidationReport, List[RepairAttempt]]:
        """
        Executes the full pipeline:
        1. Ingest metadata CSV and run pre-checks.
        2. Generate Bronze layer with 4 audit columns.
        3. Conforming Silver layer (keys, types, SCD1/2).
        4. Dimensional Gold layer (Dims, Facts, grain, needs).
        5. Hard rule validation & autonomous repair loop.
        """
        # Stage 1: Ingest
        dataset, pre_check_report = MetadataParser.parse_csv(csv_path, enforce_pre_check=True)

        # Cognee Semantic Memory Ingestion
        if not heuristic_only:
            import asyncio
            try:
                asyncio.run(self.memory.index_dataset(dataset))
            except Exception:
                pass

        # Stage 3: Classify (Semantic roles and subject areas)
        if heuristic_only:
            self.last_classifications = self.classify_agent.classify_heuristic(dataset)
        else:
            self.last_classifications = self.classify_agent.classify(dataset)

        # Stage 4: Bronze
        bronze_tables, bronze_rows = self.bronze_gen.generate(dataset, start_row_id=1)

        # Stage 5: Silver
        if heuristic_only:
            silver_tables = []
            silver_rows = []
            curr_id = len(bronze_rows) + 1
            for b_table in bronze_tables:
                src_name = b_table.source
                if src_name not in dataset.tables:
                    continue
                design = self.silver_agent.design_table_heuristic(dataset.tables[src_name], dataset, b_table.name)
                silver_tables.append(
                    TableDefinition(
                        name=design.target_table,
                        layer="Silver",
                        scd=design.scd_type,
                        source=b_table.name,
                        grain=design.grain,
                        needs=[]
                    )
                )
                for col_map in design.columns:
                    row_id = f"M{curr_id:03d}"
                    curr_id += 1
                    needs_appr = col_map.individual_review_required or col_map.confidence < 0.8
                    silver_rows.append(
                        MappingRow(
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
                            confidence=col_map.confidence,
                            status="needs approval" if needs_appr else "proposed",
                            note=col_map.note,
                            scd_type=design.scd_type,
                            lineage_ok=True
                        )
                    )
        else:
            silver_tables, silver_rows = self.silver_agent.generate(
                dataset=dataset,
                bronze_tables=bronze_tables,
                start_row_id=len(bronze_rows) + 1
            )

        # Stage 6 & 7: Gold
        needs = self.load_consumption_needs(needs_csv_path)
        if heuristic_only:
            gold_tables = []
            gold_rows = []
            curr_id = len(bronze_rows) + len(silver_rows) + 1
            designs = self.gold_agent.design_gold_heuristic(silver_tables, silver_rows, needs)
            for design in designs:
                gold_tables.append(
                    TableDefinition(
                        name=design.target_table,
                        layer="Gold",
                        scd=design.scd_type,
                        source=", ".join(design.source_silver_tables),
                        grain=design.grain,
                        needs=design.needs
                    )
                )
                for col_map in design.columns:
                    row_id = f"M{curr_id:03d}"
                    curr_id += 1
                    gold_rows.append(
                        MappingRow(
                            row_id=row_id,
                            layer="Gold",
                            source_layer="Silver",
                            source_system=dataset.system_name,
                            source_table=col_map.source_table,
                            source_column=col_map.source_column,
                            source_type=None,
                            target_table=design.target_table,
                            target_column=col_map.target_column,
                            target_type=col_map.target_type,
                            rule=col_map.rule,
                            role=col_map.role,
                            has_desc=True,
                            individual=col_map.role in ("key", "fk", "measure"),
                            is_pk=col_map.role == "key",
                            is_fk=col_map.role == "fk",
                            references=col_map.references,
                            confidence=col_map.confidence,
                            status="proposed",
                            note=col_map.note,
                            scd_type=design.scd_type,
                            lineage_ok=True
                        )
                    )
        else:
            gold_tables, gold_rows = self.gold_agent.generate(
                silver_tables=silver_tables,
                silver_rows=silver_rows,
                needs=needs,
                system_name=dataset.system_name,
                start_row_id=len(bronze_rows) + len(silver_rows) + 1
            )

        # Construct initial Canonical Mapping Model
        all_tables = bronze_tables + silver_tables + gold_tables
        all_rows = bronze_rows + silver_rows + gold_rows
        table_names = {t.name for t in all_tables}

        relationships: List[Relationship] = []
        seen_rels = set()
        for r in all_rows:
            if (r.is_fk or r.role == "fk") and r.references and "." in r.references:
                ref_tbl, ref_col = r.references.split(".", 1)
                ref_tbl = ref_tbl.strip()
                ref_col = ref_col.strip()
                rel_key = (r.target_table, r.target_column, ref_tbl, ref_col)
                if ref_tbl in table_names and rel_key not in seen_rels:
                    seen_rels.add(rel_key)
                    relationships.append(
                        Relationship(
                            source_table=r.target_table,
                            source_column=r.target_column,
                            target_table=ref_tbl,
                            target_column=ref_col,
                            relation_type="many-to-one",
                            inferred=r.confidence < 0.9,
                            confidence=r.confidence or 0.95,
                            reason=r.note or f"Foreign key link from {r.target_table}.{r.target_column} to {ref_tbl}.{ref_col}"
                        )
                    )

        # Ensure standard AS400 demo relationships if those tables exist and aren't yet added
        if "SlvShipTo" in table_names and "SlvBillTo" in table_names and ("SlvShipTo", "bill_to_id", "SlvBillTo", "bill_to_id") not in seen_rels:
            relationships.append(
                Relationship(
                    source_table="SlvShipTo",
                    source_column="bill_to_id",
                    target_table="SlvBillTo",
                    target_column="bill_to_id",
                    relation_type="many-to-one",
                    inferred=True,
                    confidence=0.74,
                    reason="Inferred customer account link"
                )
            )
        if "FactInvoiceLine" in table_names and "DimShipTo" in table_names and ("FactInvoiceLine", "ship_to_key", "DimShipTo", "ship_to_key") not in seen_rels:
            relationships.append(
                Relationship(
                    source_table="FactInvoiceLine",
                    source_column="ship_to_key",
                    target_table="DimShipTo",
                    target_column="ship_to_key",
                    relation_type="many-to-one",
                    inferred=True,
                    confidence=0.93,
                    reason="Point-in-time shipment link"
                )
            )

        model = CanonicalMappingModel(
            version=1,
            frozen=False,
            system=dataset.system_name,
            tables=all_tables,
            rows=all_rows,
            relationships=relationships,
            open_questions=[],
            change_log=[]
        )

        # Stage 8: Validate & Repair Loop
        repair_orchestrator = RepairOrchestrator(
            dataset=dataset,
            router=self.router,
            max_retries=max_repair_retries
        )
        model, report, attempts = repair_orchestrator.run_repair_loop(model)

        return model, report, attempts
