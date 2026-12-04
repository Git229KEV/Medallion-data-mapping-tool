"""
Gold Layer Dimensional Modeling Agent - Stages 6 & 7.
Designs Kimball Star Schema (Dimensions & Facts) from Silver tables to satisfy stated consumption needs.
"""

import json
from typing import List, Tuple, Dict, Any, Optional
from src.models.metadata import SourceDataset
from src.models.mapping_model import TableDefinition, MappingRow
from src.agent.schemas import GoldDesignOutput, GoldTableDesign, GoldColumnMapping
from src.agent.prompts import GOLD_DESIGN_SYSTEM_PROMPT
from src.providers.router import ProviderRouter
from src.utils.agent_fixes import to_pascal, classify_table


class GoldAgent:
    """Designs the Gold dimensional layer (Dimensions, Facts, Grain, Needs)."""

    def __init__(self, router: Optional[ProviderRouter] = None):
        self.router = router or ProviderRouter()

    def design_gold_heuristic(
        self, silver_tables: List[TableDefinition], silver_rows: List[MappingRow], needs: List[Dict[str, Any]], system_name: str = ""
    ) -> List[GoldTableDesign]:
        """
        Deterministic, Kimball-compliant dimensional modeling generator.
        """
        gold_designs: List[GoldTableDesign] = []
        is_as400 = (system_name or "").upper() == "AS400_DEMO"

        # G2: Only trigger legacy hardcoded AS400 demo blocks if system_name == "AS400_DEMO"
        if is_as400:
            silver_billto = next((t for t in silver_tables if "BILLTO" in t.name.upper().replace("_", "")), None)
            silver_shipto = next((t for t in silver_tables if "SHIPTO" in t.name.upper().replace("_", "")), None)
            silver_invlin = next((t for t in silver_tables if "INV" in t.name.upper().replace("_", "")), None)

            # 1. DimBillTo (from SlvBillTo) -> satisfies N03 (Credit limit and terms by bill-to)
            if silver_billto:
                s_name = silver_billto.name
                dim_cols = [
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="bill_to_id",
                        target_column="bill_to_key",
                        target_type="INTEGER",
                        rule="bill_to_id",
                        role="key",
                        confidence=0.96,
                        note="Primary surrogate key for DimBillTo."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="bill_to_id",
                        target_column="bill_to_id",
                        target_type="INTEGER",
                        rule="bill_to_id",
                        role="plain",
                        confidence=0.96,
                        note="Natural business key."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="customer_name",
                        target_column="customer_name",
                        target_type="VARCHAR(30)",
                        rule="customer_name",
                        role="plain",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="payment_terms",
                        target_column="payment_terms",
                        target_type="VARCHAR(20)",
                        rule="payment_terms",
                        role="plain",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="account_status",
                        target_column="status",
                        target_type="VARCHAR(10)",
                        rule="account_status",
                        role="plain",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="credit_limit_usd",
                        target_column="credit_limit_usd",
                        target_type="DECIMAL(11,2)",
                        rule="credit_limit_usd",
                        role="measure",
                        confidence=0.96
                    )
                ]
                gold_designs.append(
                    GoldTableDesign(
                        target_table="DimBillTo",
                        table_type="dimension",
                        source_silver_tables=[s_name],
                        grain="one bill-to customer",
                        needs=["N03"],
                        scd_type=1,
                        columns=dim_cols
                    )
                )

            # 2. DimShipTo (from SlvShipTo) -> satisfies N01, N02 (Type 2 historical versions)
            if silver_shipto:
                s_name = silver_shipto.name
                dim_ship_cols = [
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="ship_to_id",
                        target_column="ship_to_key",
                        target_type="INTEGER",
                        rule="ship_to_id",
                        role="key",
                        confidence=0.96,
                        note="Surrogate key identifying this specific ship-to version."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="ship_to_id",
                        target_column="ship_to_id",
                        target_type="INTEGER",
                        rule="ship_to_id",
                        role="plain",
                        confidence=0.96,
                        note="Natural ship-to identifier."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="bill_to_id",
                        target_column="bill_to_key",
                        target_type="INTEGER",
                        rule="bill_to_id",
                        role="fk",
                        confidence=0.74,
                        note="Inferred foreign key referencing DimBillTo.bill_to_key."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="hierarchy_customer_id",
                        target_column="hierarchy_customer_id",
                        target_type="INTEGER",
                        rule="hierarchy_customer_id",
                        role="plain",
                        confidence=0.84,
                        note="Parent customer at this version."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="ship_to_name",
                        target_column="ship_to_name",
                        target_type="VARCHAR(30)",
                        rule="ship_to_name",
                        role="plain",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="valid_from",
                        target_column="valid_from",
                        target_type="TIMESTAMP",
                        rule="valid_from",
                        role="plain",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="valid_to",
                        target_column="valid_to",
                        target_type="TIMESTAMP",
                        rule="valid_to",
                        role="plain",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="is_current",
                        target_column="is_current",
                        target_type="BOOLEAN",
                        rule="is_current",
                        role="plain",
                        confidence=0.96
                    )
                ]
                gold_designs.append(
                    GoldTableDesign(
                        target_table="DimShipTo",
                        table_type="dimension",
                        source_silver_tables=[s_name],
                        grain="one ship-to version",
                        needs=["N01", "N02"],
                        scd_type=2,
                        columns=dim_ship_cols
                    )
                )

            # 3. FactInvoiceLine (from SlvInvoiceLine) -> satisfies N01, N02 (Sales facts)
            if silver_invlin:
                s_name = silver_invlin.name
                fact_cols = [
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="invoice_number",
                        target_column="invoice_number",
                        target_type="BIGINT",
                        rule="invoice_number",
                        role="key",
                        confidence=0.96,
                        note="Degenerate dimension / transaction key."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="line_number",
                        target_column="line_number",
                        target_type="INTEGER",
                        rule="line_number",
                        role="key",
                        confidence=0.96,
                        note="Invoice line sequence number."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="ship_to_id",
                        target_column="ship_to_key",
                        target_type="INTEGER",
                        rule="point-in-time lookup: DimShipTo version where invoice_date is between valid_from and valid_to",
                        role="fk",
                        confidence=0.93,
                        note="Point-in-time foreign key lookup joining invoice date against DimShipTo valid_from/valid_to window.",
                        references="DimShipTo.ship_to_key"
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="item_number",
                        target_column="item_number",
                        target_type="VARCHAR(15)",
                        rule="item_number",
                        role="plain",
                        confidence=0.96,
                        note="Degenerate item code (no item master table present in source)."
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="quantity",
                        target_column="quantity",
                        target_type="DECIMAL(11,3)",
                        rule="quantity",
                        role="measure",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="unit_price_usd",
                        target_column="unit_price_usd",
                        target_type="DECIMAL(11,4)",
                        rule="unit_price_usd",
                        role="measure",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="line_amount_usd",
                        target_column="line_amount_usd",
                        target_type="DECIMAL(13,2)",
                        rule="line_amount_usd",
                        role="measure",
                        confidence=0.96
                    ),
                    GoldColumnMapping(
                        source_table=s_name,
                        source_column="line_tax_usd",
                        target_column="line_tax_usd",
                        target_type="DECIMAL(11,2)",
                        rule="line_tax_usd",
                        role="measure",
                        confidence=0.96
                    )
                ]
                gold_designs.append(
                    GoldTableDesign(
                        target_table="FactInvoiceLine",
                        table_type="fact",
                        source_silver_tables=[s_name],
                        grain="one customer invoice line",
                        needs=["N01", "N02"],
                        scd_type=None,
                        columns=fact_cols
                    )
                )

        # 4. Generic Kimball Star Schema builder for any custom uploaded Silver tables not covered above
        covered_silver = {s for d in gold_designs for s in d.source_silver_tables}
        custom_silver = [t for t in silver_tables if t.name not in covered_silver]

        # Pass 1: Determine Fact vs Dimension and surrogate key names for all Dimensions (G1)
        table_classification: Dict[str, str] = {}  # "bridge", "fact", or "dimension"
        dim_info_by_silver: Dict[str, Tuple[str, str]] = {}  # silver_table_name -> (gold_dim_name, sk_col_name)
        gold_name_by_silver: Dict[str, str] = {}  # G3: Map for ALL tables (dims, facts, bridges)

        for s_tbl in custom_silver:
            s_rows = [r for r in silver_rows if r.target_table == s_tbl.name]
            if not s_rows:
                continue
            base_name = to_pascal(s_tbl.name[3:] if s_tbl.name.startswith("Slv") else s_tbl.name)

            # Build mock column items for classify_table
            class MockCol:
                def __init__(self, cname, dtype, fk):
                    self.column_name = cname
                    self.data_type = dtype
                    self.fk_reference = fk

            mock_cols = [MockCol(r.target_column, r.target_type, r.references if (r.is_fk or r.role == "fk") else None) for r in s_rows]
            kind = classify_table(base_name, mock_cols)
            table_classification[s_tbl.name] = kind

            if kind == "fact":
                g_name = f"Fact{base_name}"
            elif kind == "bridge":
                g_name = f"Bridge{base_name}"
            else:
                g_name = f"Dim{base_name}"
                key_rows = [r for r in s_rows if r.is_pk or r.role == "key"]
                first_key = key_rows[0] if key_rows else s_rows[0]
                if first_key.target_column.endswith("_id"):
                    sk_name = first_key.target_column[:-3] + "_key"
                elif base_name.lower().endswith("s") and len(base_name) > 3:
                    sk_name = f"{base_name[:-1].lower()}_key"
                else:
                    sk_name = f"{base_name.lower()}_key"
                dim_info_by_silver[s_tbl.name] = (g_name, sk_name)

            gold_name_by_silver[s_tbl.name] = g_name

        # Pass 2: Build GoldTableDesign for each custom Silver table
        for s_tbl in custom_silver:
            s_rows = [r for r in silver_rows if r.target_table == s_tbl.name]
            if not s_rows:
                continue

            base_name = to_pascal(s_tbl.name[3:] if s_tbl.name.startswith("Slv") else s_tbl.name)
            kind = table_classification.get(s_tbl.name, "dimension")
            is_fact = (kind == "fact")
            is_bridge = (kind == "bridge")
            singular_base = base_name[:-1].lower() if (base_name.lower().endswith("s") and len(base_name) > 3) else base_name.lower()
            g_name = gold_name_by_silver[s_tbl.name]

            if is_fact:
                t_type = "fact"
                grain = s_tbl.grain if (s_tbl.grain and s_tbl.grain != "one row per source key") else f"one row per {singular_base} transaction"
                scd_val = None
            elif is_bridge:
                t_type = "dimension"
                grain = f"one row per {singular_base} bridge association"
                scd_val = 1
            else:
                t_type = "dimension"
                grain = s_tbl.grain if (s_tbl.grain and s_tbl.grain != "one row per source key") else f"one row per {singular_base}"
                scd_val = s_tbl.scd or 1

            g_cols: List[GoldColumnMapping] = []
            key_rows = [r for r in s_rows if r.is_pk or r.role == "key"]
            first_key = key_rows[0] if key_rows else s_rows[0]

            if not is_fact and not is_bridge:
                _, sk_name = dim_info_by_silver[s_tbl.name]
                g_cols.append(
                    GoldColumnMapping(
                        source_table=s_tbl.name,
                        source_column=first_key.target_column,
                        target_column=sk_name,
                        target_type="INTEGER",
                        rule=first_key.target_column,
                        role="key",
                        confidence=0.96,
                        note=f"Primary surrogate key for {g_name}."
                    )
                )

            seen_tgt = {c.target_column for c in g_cols}
            for sr in s_rows:
                if sr.role == "maintenance":
                    continue

                # Map foreign keys to target Gold Dimension surrogate keys
                if sr.is_fk or sr.role == "fk":
                    ref_slv_tbl = sr.references.split(".", 1)[0].strip() if sr.references and "." in sr.references else None
                    if ref_slv_tbl and ref_slv_tbl in dim_info_by_silver:
                        ref_dim_name, ref_dim_sk = dim_info_by_silver[ref_slv_tbl]
                        tgt_fk_col = ref_dim_sk if ref_dim_sk not in seen_tgt else sr.target_column
                        seen_tgt.add(tgt_fk_col)
                        g_cols.append(
                            GoldColumnMapping(
                                source_table=s_tbl.name,
                                source_column=sr.target_column,
                                target_column=tgt_fk_col,
                                target_type="INTEGER",
                                rule=sr.target_column,
                                role="key" if (sr.is_pk or sr.role == "key") else "fk",
                                confidence=sr.confidence or 0.96,
                                note=f"Foreign key referencing {ref_dim_name}.{ref_dim_sk}.",
                                references=f"{ref_dim_name}.{ref_dim_sk}",
                                nullable=sr.nullable
                            )
                        )
                        continue

                    # G3: Foreign key from a fact to another fact or bridge keeps Gold table name
                    if ref_slv_tbl and ref_slv_tbl in gold_name_by_silver:
                        ref_gold = gold_name_by_silver[ref_slv_tbl]
                        ref_col = sr.references.split(".", 1)[1] if "." in sr.references else sr.target_column
                        g_cols.append(
                            GoldColumnMapping(
                                source_table=s_tbl.name,
                                source_column=sr.target_column,
                                target_column=sr.target_column,
                                target_type=sr.target_type,
                                rule=sr.target_column,
                                role="key" if (sr.is_pk or sr.role == "key") else "fk",
                                references=f"{ref_gold}.{ref_col}",
                                confidence=sr.confidence or 0.96,
                                note=f"Natural-key foreign key to {ref_gold}.",
                                nullable=sr.nullable
                            )
                        )
                        seen_tgt.add(sr.target_column)
                        continue

                if sr.target_column in seen_tgt:
                    continue
                seen_tgt.add(sr.target_column)

                if is_fact and (sr.is_pk or sr.role == "key"):
                    c_role = "key"
                    c_note = f"Degenerate dimension / transaction key for {g_name}."
                elif sr.role == "fk" or sr.is_fk:
                    c_role = "fk"
                    c_note = sr.note or f"Foreign key from {s_tbl.name}.{sr.target_column}."
                elif sr.role == "measure":
                    c_role = "measure" if is_fact else "plain"
                    c_note = sr.note or f"Mapped from {s_tbl.name}.{sr.target_column}."
                else:
                    c_role = "plain"
                    c_note = sr.note or f"Mapped from {s_tbl.name}.{sr.target_column}."

                g_cols.append(
                    GoldColumnMapping(
                        source_table=s_tbl.name,
                        source_column=sr.target_column,
                        target_column=sr.target_column,
                        target_type=sr.target_type,
                        rule=sr.target_column,
                        role=c_role,
                        confidence=sr.confidence or 0.95,
                        note=c_note,
                        references=sr.references if c_role == "fk" else None,
                        nullable=sr.nullable
                    )
                )

            # If this is a Fact table and the source had no explicit numeric measure columns (Factless Fact Table),
            # inject a standard Kimball event count measure so fact aggregations work out-of-the-box.
            if is_fact and not any(c.role == "measure" for c in g_cols):
                cnt_col = f"{singular_base}_count"
                if cnt_col not in seen_tgt:
                    g_cols.append(
                        GoldColumnMapping(
                            source_table=s_tbl.name,
                            source_column=first_key.target_column,
                            target_column=cnt_col,
                            target_type="INTEGER",
                            rule="1",
                            role="measure",
                            confidence=0.92,
                            note=f"Derived factless event counter (1 per {singular_base}) because source table has no numeric measure columns."
                        )
                    )

            gold_designs.append(
                GoldTableDesign(
                    target_table=g_name,
                    table_type=t_type,
                    source_silver_tables=[s_tbl.name],
                    grain=grain,
                    needs=[n.get("need_id", "N01") for n in needs[:2]] if needs else ["N01"],
                    scd_type=scd_val,
                    columns=g_cols
                )
            )

        return gold_designs

    def _generate_via_llm(
        self, silver_tables: List[TableDefinition], silver_rows: List[MappingRow], needs: List[Dict[str, Any]]
    ) -> Optional[List[GoldTableDesign]]:
        """Invokes LLM (Azure OpenAI / Ollama) to design Kimball star schema Gold layer."""
        tables_summary = []
        for t in silver_tables:
            t_rows = [r for r in silver_rows if r.target_table == t.name]
            tables_summary.append({
                "table_name": t.name,
                "grain": t.grain,
                "scd": t.scd,
                "columns": [
                    {
                        "name": r.target_column,
                        "type": r.target_type,
                        "role": r.role,
                        "is_pk": r.is_pk,
                        "is_fk": r.is_fk,
                        "references": r.references or "",
                        "source": f"{r.source_table}.{r.source_column}"
                    }
                    for r in t_rows
                ]
            })

        prompt = (
            f"Given these Silver tables:\n```json\n{json.dumps(tables_summary, indent=2)}\n```\n\n"
            f"And these business consumption needs:\n```json\n{json.dumps(needs, indent=2)}\n```\n\n"
            "Design the Kimball Star Schema Gold layer (Dimensions, Facts, Grain, Needs, Surrogate Keys). "
            "Every Silver table must be mapped to a Gold Dimension ('Dim*') or Fact ('Fact*') table. "
            "Transactional tables (e.g. orders, invoices, sales) MUST be modeled as Fact tables ('Fact*'). "
            "Return valid JSON strictly matching the GoldDesignOutput schema."
        )

        try:
            res: GoldDesignOutput = self.router.generate_structured(
                prompt=prompt,
                response_model=GoldDesignOutput,
                system_prompt=GOLD_DESIGN_SYSTEM_PROMPT,
                task_type="design"
            )
            if res and res.tables:
                return res.tables
        except Exception:
            pass
        return None

    def generate(
        self,
        silver_tables: List[TableDefinition],
        silver_rows: List[MappingRow],
        needs: List[Dict[str, Any]],
        system_name: str,
        start_row_id: int = 200
    ) -> Tuple[List[TableDefinition], List[MappingRow]]:
        """
        Executes Stages 6 & 7 Gold Layer Generation.
        """
        tables: List[TableDefinition] = []
        rows: List[MappingRow] = []
        current_id = start_row_id

        heuristic_designs = self.design_gold_heuristic(silver_tables, silver_rows, needs, system_name=system_name)
        designs = None
        if self.router.remote_provider.is_configured() or self.router.local_provider.is_available():
            designs = self._generate_via_llm(silver_tables, silver_rows, needs)

        if not designs:
            designs = heuristic_designs
        else:
            # Ensure every Silver table is covered and at least one Fact table exists if heuristic found one
            covered_slv = {s for d in designs for s in d.source_silver_tables}
            for h_des in heuristic_designs:
                if not any(s in covered_slv for s in h_des.source_silver_tables):
                    designs.append(h_des)
                elif h_des.table_type == "fact" and not any(
                    d.table_type == "fact" or d.target_table.startswith("Fact") for d in designs
                ):
                    # Replace wrongly classified dimension with heuristic Fact table
                    designs = [
                        h_des if set(d.source_silver_tables) == set(h_des.source_silver_tables) else d
                        for d in designs
                    ]
            # Enrich missing FK references from heuristic designs
            h_by_target = {h.target_table.upper(): h for h in heuristic_designs}
            for d in designs:
                h_match = h_by_target.get(d.target_table.upper())
                if h_match:
                    h_ref_by_col = {
                        (c.source_column or c.target_column).upper(): c.references
                        for c in h_match.columns
                        if c.references
                    }
                    for col_map in d.columns:
                        key_u = (col_map.source_column or col_map.target_column).upper()
                        if not col_map.references and key_u in h_ref_by_col:
                            col_map.references = h_ref_by_col[key_u]
                            col_map.role = "fk"

        for design in designs:
            # Table Definition
            t_def = TableDefinition(
                name=design.target_table,
                layer="Gold",
                scd=design.scd_type,
                source=", ".join(design.source_silver_tables),
                grain=design.grain,
                needs=design.needs
            )
            tables.append(t_def)

            # Mapping Rows
            for col_map in design.columns:
                row_id = f"M{current_id:03d}"
                current_id += 1

                # G4: A column can be PK and FK at once
                is_pk = col_map.role == "key"
                is_fk = col_map.role == "fk" or bool(col_map.references)

                r = MappingRow(
                    row_id=row_id,
                    layer="Gold",
                    source_layer="Silver",
                    source_system=system_name,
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
                    is_pk=is_pk,
                    is_fk=is_fk,
                    references=col_map.references,
                    nullable=getattr(col_map, "nullable", True),
                    confidence=col_map.confidence,
                    status="proposed",
                    note=col_map.note,
                    scd_type=design.scd_type,
                    lineage_ok=True
                )
                rows.append(r)

        return tables, rows
