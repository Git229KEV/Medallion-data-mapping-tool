"""
Mermaid ERD Generator adhering to Technical Documentation Section 9.
Generates Mermaid erDiagram text (.mmd) and HTML preview for:
- Bronze Layer ERD
- Silver Layer ERD
- Gold Dimensional ERD
- Complete Medallion Lineage ERD
"""

import json
from pathlib import Path
from typing import List, Dict, Any, Optional

from src.models.mapping_model import CanonicalMappingModel, MappingRow, TableDefinition
from src.providers.router import ProviderRouter


class MermaidERDGenerator:
    """Generates Mermaid erDiagram diagrams for Medallion architecture layers with Claude AI Agent."""

    def __init__(self, model: CanonicalMappingModel, router: Optional[ProviderRouter] = None):
        self.model = model
        self.router = router or ProviderRouter()

    def generate_erd_with_claude(self, layer: str) -> Optional[str]:
        """
        Invokes Claude AI Agent to synthesize and optimize the Mermaid ERD diagram
        for the specified Medallion layer (bronze, silver, gold, lineage).
        """
        layer_norm = layer.lower().strip()
        layer_tables = [t for t in self.model.tables if (t.layer.lower() == layer_norm if layer_norm != 'lineage' else True)]
        if not layer_tables:
            return None

        # Build concise schema representation for Claude
        schema_summary = []
        for t in layer_tables:
            t_rows = [r for r in self.model.rows if r.target_table == t.name]
            schema_summary.append({
                "table": t.name,
                "layer": t.layer,
                "grain": t.grain,
                "scd": t.scd,
                "columns": [
                    {
                        "name": r.target_column,
                        "type": self._sanitize_type(r.target_type),
                        "is_pk": r.is_pk or r.role == "key",
                        "is_fk": r.is_fk or r.role == "fk",
                        "references": r.references or ""
                    }
                    for r in t_rows
                ]
            })

        system_prompt = (
            "You are an expert Data Architect specializing in Kimball Dimensional Modeling, "
            "Lakehouse Medallion Architecture (Bronze, Silver, Gold), and Mermaid diagramming. "
            "Your output must be strictly valid Mermaid code (starting with ```mermaid and ending with ```). "
            "Do NOT include conversational preambles or explanations outside the code block."
        )

        if layer_norm == "lineage":
            prompt = (
                f"Generate a clean, professional end-to-end Medallion lineage diagram in Mermaid flowchart LR syntax "
                f"showing the data flow across Bronze, Silver, and Gold layers for system '{self.model.system_name}'.\n"
                f"Tables:\n```json\n{json.dumps(schema_summary, indent=2)}\n```\n"
                f"Group them into 3 subgraphs: BRONZE, SILVER, and GOLD. Connect tables with directed arrows (-->) "
                f"and include surrogate FK dependency dashed links (-.->) from Dimensions to Facts in Gold."
            )
        else:
            prompt = (
                f"Generate a strictly valid Mermaid erDiagram for the {layer.upper()} layer of system '{self.model.system_name}'.\n"
                f"Tables and columns:\n```json\n{json.dumps(schema_summary, indent=2)}\n```\n"
                f"Requirements:\n"
                f"1. Start with 'erDiagram' on line 1.\n"
                f"2. Define relationships using standard Mermaid Crow's foot cardinality syntax "
                f"(e.g., Parent ||--o{{ Child : \"references\").\n"
                f"3. Table definitions with attributes in format: 'type column_name PK' or 'type column_name FK'.\n"
                f"4. Column names must NOT start with underscores or numbers (e.g. rename '_source_system' to 'audit_source_system').\n"
                f"5. Attribute types must be single-word lowercase tokens (integer, varchar, date, timestamp, boolean).\n"
                f"6. For Gold layer, ensure Star Schema relationships are explicit with Fact tables as child (o{{) of Dimensions (||).\n"
            )

        try:
            prov = self.router.get_active_provider(task_type="erd")
            reply = prov.generate_text(prompt=prompt, system_prompt=system_prompt)
            if reply and ("erDiagram" in reply or "flowchart" in reply):
                # Clean markdown fencing if present
                clean = reply.strip()
                if clean.startswith("```"):
                    lines = clean.splitlines()
                    start_idx = 1 if lines[0].startswith("```") else 0
                    end_idx = len(lines) - 1 if lines[-1].startswith("```") else len(lines)
                    clean = "\n".join(lines[start_idx:end_idx]).strip()
                return clean + "\n"
        except Exception:
            pass
        return None

    def _sanitize_type(self, raw_type: str) -> str:
        """Sanitizes SQL data types for Mermaid ERD attribute format."""
        if not raw_type:
            return "string"
        clean = raw_type.lower().strip()
        if "char" in clean or "text" in clean:
            return "varchar"
        if "int" in clean:
            return "integer"
        if "dec" in clean or "numeric" in clean or "float" in clean or "double" in clean:
            return "decimal"
        if "timestamp" in clean or "datetime" in clean:
            return "timestamp"
        if "date" in clean:
            return "date"
        if "bool" in clean:
            return "boolean"
        return "string"

    def _sanitize_col_name(self, col_name: str) -> str:
        """Sanitizes column names for Mermaid erDiagram (must start with a letter)."""
        import re
        if not col_name:
            return "col"
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", col_name.strip())
        if clean.startswith("_"):
            clean = "audit" + clean
        if not clean or not clean[0].isalpha():
            clean = "c_" + clean
        return clean

    def _collect_layer_relationships(self, layer: str) -> List[str]:
        """Dynamically builds Mermaid erDiagram relationship lines for a given layer."""
        layer_tables = [t for t in self.model.tables if t.layer.lower() == layer.lower()]
        table_names = {t.name for t in layer_tables}
        if not table_names:
            return []

        # E2: Map PK columns to their owning table in this layer, registering only if it is PK and NOT an FK
        pk_to_table: Dict[str, str] = {}
        for t in layer_tables:
            for r in self.model.rows:
                if r.target_table == t.name and (r.is_pk or r.role == "key") and not (r.is_fk or r.references):
                    pk_to_table[r.target_column.lower()] = t.name

        rel_lines: List[str] = []
        seen_pairs = set()

        # 1. From MappingRow FK references (E1: allow self-reference)
        for t in layer_tables:
            for r in self.model.rows:
                if r.target_table != t.name:
                    continue
                if r.role == "fk" or r.is_fk:
                    parent_tbl = None
                    if r.references and "." in r.references:
                        cand = r.references.split(".", 1)[0].strip()
                        if cand in table_names:
                            parent_tbl = cand
                    if not parent_tbl:
                        cand = pk_to_table.get(r.target_column.lower())
                        if cand:
                            parent_tbl = cand
                    if parent_tbl:
                        pair = (parent_tbl, t.name, r.target_column)
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            rel_lines.append(f'    {parent_tbl} ||--o{{ {t.name} : "{r.target_column}"')

        # 2. From model.relationships (E1: allow self-reference)
        for rel in self.model.relationships:
            if rel.target_table in table_names and rel.source_table in table_names:
                pair = (rel.target_table, rel.source_table, rel.source_column)
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    rel_lines.append(f'    {rel.target_table} ||--o{{ {rel.source_table} : "{rel.source_column}"')

        # 3. For Bronze layer, infer relationships from Silver layer's Bronze sources
        if layer.lower() == "bronze" and not rel_lines:
            slv_to_brz = {
                t.name: t.source
                for t in self.model.tables
                if t.layer.lower() == "silver" and t.source in table_names
            }
            for r in self.model.rows:
                if r.layer.lower() == "silver" and (r.role == "fk" or r.is_fk) and r.references and "." in r.references:
                    ref_slv = r.references.split(".", 1)[0].strip()
                    parent_brz = slv_to_brz.get(ref_slv)
                    child_brz = slv_to_brz.get(r.target_table)
                    if parent_brz and child_brz and parent_brz != child_brz:
                        pair = (parent_brz, child_brz, r.source_column or r.target_column)
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            label = r.source_column or r.target_column
                            rel_lines.append(f'    {parent_brz} ||--o{{ {child_brz} : "{label}"')

        # 4. Fallback for standard AS400 demo tables if present and not yet linked
        if layer.lower() == "gold" and not rel_lines:
            if "DimBillTo" in table_names and "DimShipTo" in table_names:
                rel_lines.append('    DimBillTo ||--o{ DimShipTo : "has"')
            if "DimShipTo" in table_names and "FactInvoiceLine" in table_names:
                rel_lines.append('    DimShipTo ||--o{ FactInvoiceLine : "is billed on"')
        elif layer.lower() == "silver" and not rel_lines:
            if "SlvBillTo" in table_names and "SlvShipTo" in table_names:
                rel_lines.append('    SlvBillTo ||--o{ SlvShipTo : "parent of (inferred)"')
            if "SlvShipTo" in table_names and "SlvInvoiceLine" in table_names:
                rel_lines.append('    SlvShipTo ||--o{ SlvInvoiceLine : "receives orders (inferred)"')
        elif layer.lower() == "bronze" and not rel_lines:
            if "BrzBillTo" in table_names and "BrzShipTo" in table_names:
                rel_lines.append('    BrzBillTo ||--o{ BrzShipTo : "relates (inferred)"')
            if "BrzShipTo" in table_names and "BrzInvoiceLine" in table_names:
                rel_lines.append('    BrzShipTo ||--o{ BrzInvoiceLine : "ships (inferred)"')

        return rel_lines

    def generate_gold_erd(self, use_agent: bool = True) -> str:
        """Generates Mermaid erDiagram for the Gold dimensional layer (Star Schema)."""
        if use_agent:
            ai_res = self.generate_erd_with_claude("gold")
            if ai_res:
                return ai_res

        lines = ["erDiagram"]
        lines.extend(self._collect_layer_relationships("Gold"))

        # Tables
        gold_tables = [t for t in self.model.tables if t.layer == "Gold"]
        for t in gold_tables:
            lines.append(f"    {t.name} {{")
            t_rows = [r for r in self.model.rows if r.target_table == t.name]
            seen_cols = set()
            for r in t_rows:
                stype = self._sanitize_type(r.target_type)
                col_name = self._sanitize_col_name(r.target_column)
                if col_name in seen_cols:
                    continue
                seen_cols.add(col_name)
                flag_list = []
                if r.role == "key" or r.is_pk:
                    flag_list.append("PK")
                if r.role == "fk" or r.is_fk or r.references:
                    flag_list.append("FK")
                flag = f" {', '.join(flag_list)}" if flag_list else ""
                lines.append(f"        {stype} {col_name}{flag}")
            lines.append("    }")

        return "\n".join(lines) + "\n"

    def generate_silver_erd(self, use_agent: bool = True) -> str:
        """Generates Mermaid erDiagram for the Silver conforming layer."""
        if use_agent:
            ai_res = self.generate_erd_with_claude("silver")
            if ai_res:
                return ai_res

        lines = ["erDiagram"]
        lines.extend(self._collect_layer_relationships("Silver"))

        silver_tables = [t for t in self.model.tables if t.layer == "Silver"]
        for t in silver_tables:
            lines.append(f"    {t.name} {{")
            t_rows = [r for r in self.model.rows if r.target_table == t.name]
            seen_cols = set()
            for r in t_rows:
                stype = self._sanitize_type(r.target_type)
                col_name = self._sanitize_col_name(r.target_column)
                if col_name in seen_cols:
                    continue
                seen_cols.add(col_name)
                flag_list = []
                if r.role == "key" or r.is_pk:
                    flag_list.append("PK")
                if r.role == "fk" or r.is_fk or r.references:
                    flag_list.append("FK")
                flag = f" {', '.join(flag_list)}" if flag_list else ""
                lines.append(f"        {stype} {col_name}{flag}")
            lines.append("    }")

        return "\n".join(lines) + "\n"

    def generate_bronze_erd(self, use_agent: bool = True) -> str:
        """Generates Mermaid erDiagram for the Bronze raw ingest layer."""
        if use_agent:
            ai_res = self.generate_erd_with_claude("bronze")
            if ai_res:
                return ai_res

        lines = ["erDiagram"]
        lines.extend(self._collect_layer_relationships("Bronze"))

        bronze_tables = [t for t in self.model.tables if t.layer == "Bronze"]
        for t in bronze_tables:
            lines.append(f"    {t.name} {{")
            t_rows = [r for r in self.model.rows if r.target_table == t.name]
            seen_cols = set()
            for r in t_rows:
                stype = self._sanitize_type(r.target_type)
                col_name = self._sanitize_col_name(r.target_column)
                if col_name in seen_cols:
                    continue
                seen_cols.add(col_name)
                lines.append(f"        {stype} {col_name}")
            lines.append("    }")

        return "\n".join(lines) + "\n"

    def generate_lineage_erd(self, use_agent: bool = True) -> str:
        """Generates Mermaid flowchart showing end-to-end Medallion lineage (Bronze -> Silver -> Gold)."""
        if use_agent:
            ai_res = self.generate_erd_with_claude("lineage")
            if ai_res:
                return ai_res
        bronze_tables = [t for t in self.model.tables if t.layer == "Bronze"]
        silver_tables = [t for t in self.model.tables if t.layer == "Silver"]
        gold_tables = [t for t in self.model.tables if t.layer == "Gold"]

        lines = ["flowchart LR"]
        lines.append('    subgraph BRONZE ["Bronze Raw Layer"]')
        for t in bronze_tables:
            lines.append(f'        {t.name}["{t.name} (Raw + 4 Audit Cols)"]')
        lines.append("    end")
        lines.append("")
        lines.append('    subgraph SILVER ["Silver Conformed Layer"]')
        for t in silver_tables:
            scd_label = f"SCD Type {t.scd}" if t.scd else "Conformed"
            lines.append(f'        {t.name}["{t.name} ({scd_label})"]')
        lines.append("    end")
        lines.append("")
        lines.append('    subgraph GOLD ["Gold Dimensional Star Schema"]')
        for t in gold_tables:
            role_label = "Fact Table" if t.name.startswith("Fact") else "Dimension"
            lines.append(f'        {t.name}["{t.name} ({role_label})"]')
        lines.append("    end")
        lines.append("")

        all_names = {t.name for t in self.model.tables}
        for s_tbl in silver_tables:
            if s_tbl.source and s_tbl.source in all_names:
                lines.append(f"    {s_tbl.source} -->|Cleanse & Conform| {s_tbl.name}")

        for g_tbl in gold_tables:
            if g_tbl.source:
                for src_s in [x.strip() for x in g_tbl.source.split(",") if x.strip()]:
                    if src_s in all_names:
                        edge_lbl = "Join Dims & Measures" if g_tbl.name.startswith("Fact") else "Surrogate Keys"
                        lines.append(f"    {src_s} -->|{edge_lbl}| {g_tbl.name}")

        # Add Gold Star Schema links (Dim -.-> Fact)
        seen_gold_links = set()
        for g_tbl in gold_tables:
            for r in self.model.rows:
                if r.target_table == g_tbl.name and (r.role == "fk" or r.is_fk) and r.references and "." in r.references:
                    ref_dim = r.references.split(".", 1)[0].strip()
                    if ref_dim in all_names and ref_dim != g_tbl.name and (ref_dim, g_tbl.name) not in seen_gold_links:
                        seen_gold_links.add((ref_dim, g_tbl.name))
                        lines.append(f"    {ref_dim} -.->|Surrogate FK| {g_tbl.name}")

        return "\n".join(lines) + "\n"

    def export_all(self, output_dir: str) -> Dict[str, str]:
        """
        Exports .mmd files and an interactive HTML viewer for all layers.
        """
        out = Path(output_dir).resolve()
        out.mkdir(parents=True, exist_ok=True)

        results = {}

        # 1. Gold ERD
        gold_mmd = self.generate_gold_erd()
        gold_path = out / "gold_erd.mmd"
        with open(gold_path, "w", encoding="utf-8") as f:
            f.write(gold_mmd)
        results["gold_mmd"] = str(gold_path)

        # 2. Silver ERD
        silver_mmd = self.generate_silver_erd()
        silver_path = out / "silver_erd.mmd"
        with open(silver_path, "w", encoding="utf-8") as f:
            f.write(silver_mmd)
        results["silver_mmd"] = str(silver_path)

        # 3. Bronze ERD
        bronze_mmd = self.generate_bronze_erd()
        bronze_path = out / "bronze_erd.mmd"
        with open(bronze_path, "w", encoding="utf-8") as f:
            f.write(bronze_mmd)
        results["bronze_mmd"] = str(bronze_path)

        # 4. Full Lineage ERD
        lineage_mmd = self.generate_lineage_erd()
        lineage_path = out / "lineage_erd.mmd"
        with open(lineage_path, "w", encoding="utf-8") as f:
            f.write(lineage_mmd)
        results["lineage_mmd"] = str(lineage_path)

        # 5. Interactive HTML Viewer
        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Medallion ERD Viewer - {self.model.system_name}</title>
    <script type="module">
        import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';
        mermaid.initialize({{ startOnLoad: true, theme: 'neutral' }});
    </script>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 24px; background: #f8fafc; color: #1e293b; }}
        h1 {{ font-size: 24px; color: #0f172a; }}
        .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 20px; margin-bottom: 24px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }}
        h2 {{ font-size: 18px; margin-top: 0; color: #1e40af; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; }}
        pre {{ background: #f1f5f9; padding: 12px; border-radius: 6px; overflow-x: auto; font-size: 13px; }}
    </style>
</head>
<body>
    <h1>Medallion ERD Diagrams: {self.model.system_name}</h1>
    <p>Canonical Model Version: <b>{self.model.version}</b> | Total Tables: <b>{len(self.model.tables)}</b> | Total Mappings: <b>{len(self.model.rows)}</b></p>
    
    <div class="card">
        <h2>Medallion End-to-End Lineage Flow</h2>
        <div class="mermaid">
{lineage_mmd}
        </div>
        <details>
            <summary style="cursor: pointer; color: #2563eb; font-size: 13px; margin-top: 10px;">View Mermaid Source</summary>
            <pre>{lineage_mmd}</pre>
        </details>
    </div>

    <div class="card">
        <h2>Gold Layer - Dimensional Star Schema</h2>
        <div class="mermaid">
{gold_mmd}
        </div>
        <details>
            <summary style="cursor: pointer; color: #2563eb; font-size: 13px; margin-top: 10px;">View Mermaid Source</summary>
            <pre>{gold_mmd}</pre>
        </details>
    </div>

    <div class="card">
        <h2>Silver Layer - Conformed & Cleaned Schema</h2>
        <div class="mermaid">
{silver_mmd}
        </div>
        <details>
            <summary style="cursor: pointer; color: #2563eb; font-size: 13px; margin-top: 10px;">View Mermaid Source</summary>
            <pre>{silver_mmd}</pre>
        </details>
    </div>

    <div class="card">
        <h2>Bronze Layer - Raw Ingestion & Audit Schema</h2>
        <div class="mermaid">
{bronze_mmd}
        </div>
        <details>
            <summary style="cursor: pointer; color: #2563eb; font-size: 13px; margin-top: 10px;">View Mermaid Source</summary>
            <pre>{bronze_mmd}</pre>
        </details>
    </div>
</body>
</html>
"""
        html_path = out / "erd_viewer.html"
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)
        results["html_viewer"] = str(html_path)

        return results
