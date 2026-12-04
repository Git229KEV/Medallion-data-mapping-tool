"""
Excel Mapping Workbook Exporter using openpyxl.
Produces the official multi-tab Medallion data mapping document adhering to
Technical Documentation Section 8 and the interactive Walkthrough format:
- Summary (counts by layer, status, confidence bands, freeze policy)
- Bronze Mapping
- Silver Mapping
- Gold Mapping
- All Mappings (Canonical schema)
- Open Questions
- Change Log
"""

from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from src.models.mapping_model import CanonicalMappingModel, MappingRow, TableDefinition


class ExcelMappingExporter:
    """Exports a CanonicalMappingModel to a multi-tab Microsoft Excel workbook."""

    def __init__(self, model: CanonicalMappingModel):
        self.model = model
        self.wb = openpyxl.Workbook()
        # Remove default sheet
        self.wb.remove(self.wb.active)

        # Style Palettes
        self.font_title = Font(name="Segoe UI", size=16, bold=True, color="1A202C")
        self.font_subtitle = Font(name="Segoe UI", size=10, italic=True, color="5B6376")
        self.font_section = Font(name="Segoe UI", size=12, bold=True, color="2D4BC4")
        self.font_header = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        self.font_body = Font(name="Segoe UI", size=10, color="1A1F2E")
        self.font_mono = Font(name="Consolas", size=9.5, color="1A1F2E")
        self.font_bold = Font(name="Segoe UI", size=10, bold=True, color="1A1F2E")

        # Fills
        self.fill_header = PatternFill(start_color="2D4BC4", end_color="2D4BC4", fill_type="solid")
        self.fill_bronze_hdr = PatternFill(start_color="9A5B26", end_color="9A5B26", fill_type="solid")
        self.fill_silver_hdr = PatternFill(start_color="5A6679", end_color="5A6679", fill_type="solid")
        self.fill_gold_hdr = PatternFill(start_color="8E6A00", end_color="8E6A00", fill_type="solid")
        self.fill_card = PatternFill(start_color="F4F5F8", end_color="F4F5F8", fill_type="solid")
        self.fill_zebra = PatternFill(start_color="F9FAFB", end_color="F9FAFB", fill_type="solid")

        # Status Fills
        self.status_fills = {
            "approved": PatternFill(start_color="DDF3E4", end_color="DDF3E4", fill_type="solid"),
            "needs approval": PatternFill(start_color="FFF0CC", end_color="FFF0CC", fill_type="solid"),
            "proposed": PatternFill(start_color="EEF0F5", end_color="EEF0F5", fill_type="solid"),
            "changed": PatternFill(start_color="E6EBFB", end_color="E6EBFB", fill_type="solid"),
            "rejected": PatternFill(start_color="FDE7E4", end_color="FDE7E4", fill_type="solid"),
        }
        self.status_fonts = {
            "approved": Font(name="Segoe UI", size=9.5, bold=True, color="17713B"),
            "needs approval": Font(name="Segoe UI", size=9.5, bold=True, color="9A5B00"),
            "proposed": Font(name="Segoe UI", size=9.5, color="5B6376"),
            "changed": Font(name="Segoe UI", size=9.5, bold=True, color="2D4BC4"),
            "rejected": Font(name="Segoe UI", size=9.5, bold=True, color="B42318"),
        }

        # Borders
        thin_border = Side(style="thin", color="DDE0E8")
        self.cell_border = Border(left=thin_border, right=thin_border, top=thin_border, bottom=thin_border)

    def export(self, file_path: str) -> str:
        """Renders all sheets and saves the workbook to disk."""
        out_path = Path(file_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        self._build_summary_sheet()
        self._build_layer_sheet("Bronze", self.fill_bronze_hdr)
        self._build_layer_sheet("Silver", self.fill_silver_hdr)
        self._build_layer_sheet("Gold", self.fill_gold_hdr)
        self._build_canonical_all_mappings()
        self._build_open_questions_sheet()
        self._build_change_log_sheet()

        self.wb.save(str(out_path))
        return str(out_path)

    def _build_summary_sheet(self):
        ws = self.wb.create_sheet(title="Summary")
        ws.views.sheetView[0].showGridLines = True

        # Header Title Banner
        ws["A1"] = f"Medallion Data Mapping Specification: {self.model.system_name}"
        ws["A1"].font = self.font_title
        ws["A2"] = (
            f"Model Version: {self.model.version} | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | "
            f"Freeze Policy: Explicit Review (D6) - Status: {'FROZEN' if self.model.is_frozen else 'IN REVIEW'}"
        )
        ws["A2"].font = self.font_subtitle

        # Layer Counts Table
        ws["A4"] = "Architecture & Layer Overview"
        ws["A4"].font = self.font_section

        headers = ["Layer", "Table Name", "SCD Pattern", "Grain", "Total Columns", "Primary Source"]
        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=5, column=col_idx, value=h)
            cell.font = self.font_header
            cell.fill = self.fill_header
            cell.alignment = Alignment(horizontal="center", vertical="center")

        curr_row = 6
        for t in self.model.tables:
            col_count = sum(1 for r in self.model.rows if r.target_table == t.name)
            scd_str = f"Type {t.scd}" if t.scd else "Type 1 / Append"
            ws.cell(row=curr_row, column=1, value=t.layer).font = self.font_body
            ws.cell(row=curr_row, column=2, value=t.name).font = self.font_bold
            ws.cell(row=curr_row, column=3, value=scd_str).font = self.font_body
            ws.cell(row=curr_row, column=4, value=t.grain).font = self.font_body
            ws.cell(row=curr_row, column=5, value=col_count).font = self.font_mono
            ws.cell(row=curr_row, column=5).alignment = Alignment(horizontal="right")
            ws.cell(row=curr_row, column=6, value=t.source).font = self.font_body

            for c in range(1, 7):
                ws.cell(row=curr_row, column=c).border = self.cell_border
                if curr_row % 2 == 1:
                    ws.cell(row=curr_row, column=c).fill = self.fill_zebra
            curr_row += 1

        # Status Summary Metrics
        stat_row = curr_row + 2
        ws.cell(row=stat_row, column=1, value="Review & Approval Metrics (D6 Explicit Policy)").font = self.font_section

        status_counts = self.model.get_status_counts()
        total_rows = len(self.model.rows)

        ws.cell(row=stat_row + 1, column=1, value="Total Target Columns").font = self.font_body
        ws.cell(row=stat_row + 1, column=2, value=total_rows).font = self.font_bold
        ws.cell(row=stat_row + 2, column=1, value="Approved Columns").font = self.font_body
        ws.cell(row=stat_row + 2, column=2, value=status_counts.get("approved", 0)).font = self.font_bold
        ws.cell(row=stat_row + 3, column=1, value="Needs Approval (Weak / Review Required)").font = self.font_body
        ws.cell(row=stat_row + 3, column=2, value=status_counts.get("needs approval", 0)).font = self.font_bold
        ws.cell(row=stat_row + 4, column=1, value="Proposed (Pending Human Review)").font = self.font_body
        ws.cell(row=stat_row + 4, column=2, value=status_counts.get("proposed", 0)).font = self.font_bold
        ws.cell(row=stat_row + 5, column=1, value="Changed by Importer / Architect").font = self.font_body
        ws.cell(row=stat_row + 5, column=2, value=status_counts.get("changed", 0)).font = self.font_bold

        for r in range(stat_row + 1, stat_row + 6):
            ws.cell(row=r, column=1).border = self.cell_border
            ws.cell(row=r, column=2).border = self.cell_border
            ws.cell(row=r, column=2).alignment = Alignment(horizontal="right")

        # Confidence Distribution
        conf_high = sum(1 for r in self.model.rows if (r.confidence or 0.0) >= 0.90)
        conf_med = sum(1 for r in self.model.rows if 0.70 <= (r.confidence or 0.0) < 0.90)
        conf_low = sum(1 for r in self.model.rows if (r.confidence or 0.0) < 0.70)

        ws.cell(row=stat_row + 1, column=4, value="High Confidence (>= 0.90)").font = self.font_body
        ws.cell(row=stat_row + 1, column=5, value=conf_high).font = self.font_bold
        ws.cell(row=stat_row + 2, column=4, value="Medium Confidence (0.70 - 0.89)").font = self.font_body
        ws.cell(row=stat_row + 2, column=5, value=conf_med).font = self.font_bold
        ws.cell(row=stat_row + 3, column=4, value="Low Confidence (< 0.70)").font = self.font_body
        ws.cell(row=stat_row + 3, column=5, value=conf_low).font = self.font_bold

        for r in range(stat_row + 1, stat_row + 4):
            ws.cell(row=r, column=4).border = self.cell_border
            ws.cell(row=r, column=5).border = self.cell_border
            ws.cell(row=r, column=5).alignment = Alignment(horizontal="right")

        self._autofit_columns(ws)

    def _build_layer_sheet(self, layer_name: str, hdr_fill: PatternFill):
        ws = self.wb.create_sheet(title=f"{layer_name} Mapping")
        ws.views.sheetView[0].showGridLines = True

        headers = [
            "Row ID",
            "Target Table",
            "Target Column",
            "Target Type",
            "Source Table",
            "Source Column",
            "Transformation Rule",
            "Role",
            "Status",
            "Confidence",
            "Notes & Explanations",
        ]

        # Freeze header row
        ws.freeze_panes = "A2"

        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=h)
            cell.font = self.font_header
            cell.fill = hdr_fill
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        rows = [r for r in self.model.rows if r.layer.lower() == layer_name.lower()]
        curr_row = 2

        for r in rows:
            ws.cell(row=curr_row, column=1, value=r.row_id).font = self.font_mono
            ws.cell(row=curr_row, column=2, value=r.target_table).font = self.font_bold
            ws.cell(row=curr_row, column=3, value=r.target_column).font = self.font_mono
            ws.cell(row=curr_row, column=4, value=r.target_type).font = self.font_mono
            ws.cell(row=curr_row, column=5, value=r.source_table).font = self.font_body
            ws.cell(row=curr_row, column=6, value=r.source_column).font = self.font_mono
            ws.cell(row=curr_row, column=7, value=r.rule).font = self.font_mono
            ws.cell(row=curr_row, column=8, value=r.role).font = self.font_body

            # Status cell with color badge
            st_cell = ws.cell(row=curr_row, column=9, value=r.status)
            st_cell.fill = self.status_fills.get(r.status, self.fill_card)
            st_cell.font = self.status_fonts.get(r.status, self.font_body)
            st_cell.alignment = Alignment(horizontal="center")

            # Confidence
            conf_val = f"{r.confidence:.2f}" if r.confidence is not None else "-"
            ws.cell(row=curr_row, column=10, value=conf_val).font = self.font_mono
            ws.cell(row=curr_row, column=10).alignment = Alignment(horizontal="right")

            ws.cell(row=curr_row, column=11, value=r.note or "").font = self.font_body

            for c in range(1, len(headers) + 1):
                ws.cell(row=curr_row, column=c).border = self.cell_border
                if curr_row % 2 == 1 and c != 9:
                    ws.cell(row=curr_row, column=c).fill = self.fill_zebra

            curr_row += 1

        self._autofit_columns(ws)

    def _build_canonical_all_mappings(self):
        ws = self.wb.create_sheet(title="All Mappings")
        ws.views.sheetView[0].showGridLines = True
        ws.freeze_panes = "A2"

        headers = [
            "Row ID",
            "Layer",
            "Target Table",
            "Target Column",
            "Target Type",
            "Source Table",
            "Source Column",
            "Transformation Rule",
            "Role",
            "Status",
            "Confidence",
            "SCD",
            "Has Desc",
            "Individual Review",
            "Notes",
        ]

        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=h)
            cell.font = self.font_header
            cell.fill = self.fill_header
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        curr_row = 2
        for r in self.model.rows:
            ws.cell(row=curr_row, column=1, value=r.row_id).font = self.font_mono
            ws.cell(row=curr_row, column=2, value=r.layer).font = self.font_bold
            ws.cell(row=curr_row, column=3, value=r.target_table).font = self.font_bold
            ws.cell(row=curr_row, column=4, value=r.target_column).font = self.font_mono
            ws.cell(row=curr_row, column=5, value=r.target_type).font = self.font_mono
            ws.cell(row=curr_row, column=6, value=r.source_table).font = self.font_body
            ws.cell(row=curr_row, column=7, value=r.source_column).font = self.font_mono
            ws.cell(row=curr_row, column=8, value=r.rule).font = self.font_mono
            ws.cell(row=curr_row, column=9, value=r.role).font = self.font_body

            st_cell = ws.cell(row=curr_row, column=10, value=r.status)
            st_cell.fill = self.status_fills.get(r.status, self.fill_card)
            st_cell.font = self.status_fonts.get(r.status, self.font_body)
            st_cell.alignment = Alignment(horizontal="center")

            conf_val = f"{r.confidence:.2f}" if r.confidence is not None else "-"
            ws.cell(row=curr_row, column=11, value=conf_val).font = self.font_mono
            ws.cell(row=curr_row, column=11).alignment = Alignment(horizontal="right")

            t_def = self.model.get_table(r.target_table)
            scd_val = f"Type {t_def.scd}" if t_def and t_def.scd else "-"
            ws.cell(row=curr_row, column=12, value=scd_val).font = self.font_body
            ws.cell(row=curr_row, column=13, value="Yes" if r.has_desc else "No").font = self.font_body
            ws.cell(row=curr_row, column=14, value="Yes" if r.individual else "No").font = self.font_body
            ws.cell(row=curr_row, column=15, value=r.note or "").font = self.font_body

            for c in range(1, len(headers) + 1):
                ws.cell(row=curr_row, column=c).border = self.cell_border
                if curr_row % 2 == 1 and c != 10:
                    ws.cell(row=curr_row, column=c).fill = self.fill_zebra

            curr_row += 1

        self._autofit_columns(ws)

    def _build_open_questions_sheet(self):
        ws = self.wb.create_sheet(title="Open questions")
        ws.views.sheetView[0].showGridLines = True
        ws.freeze_panes = "A2"

        headers = ["QID", "Category", "Target Table", "Target Column", "Question / Decision Needed", "Owner", "Status"]
        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=h)
            cell.font = self.font_header
            cell.fill = self.fill_header
            cell.alignment = Alignment(horizontal="center", vertical="center")

        questions = [
            {
                "id": "Q01",
                "category": "D5 Source Input",
                "table": "Source",
                "column": "All",
                "question": "Is CSV data dictionary upload the standard intake, or is direct SQL DDL connection required?",
                "owner": "Data Architect",
                "status": "Resolved (D5 = CSV)",
            },
            {
                "id": "Q02",
                "category": "D6 Freeze Policy",
                "table": "All Layers",
                "column": "All",
                "question": "Can rows left in proposed status be frozen, or must all rows be explicitly approved?",
                "owner": "Governance Lead",
                "status": "Resolved (D6 = Explicit Review Required)",
            },
            {
                "id": "Q03",
                "category": "Item Master",
                "table": "FactInvoiceLine",
                "column": "item_number",
                "question": "No Item Master table exists in source metadata. Should item_number remain a degenerate dimension attribute in fact?",
                "owner": "Business Analyst",
                "status": "Proposed",
            },
            {
                "id": "Q04",
                "category": "Missing Descriptions",
                "table": "SlvBillTo",
                "column": "customer_name",
                "question": "BTNAM1 has no source description. Importer approval required for column name customer_name.",
                "owner": "Importer",
                "status": "Needs Approval",
            },
        ]

        # Add any rows with status == 'needs approval' as open items
        for r in self.model.rows:
            if r.status == "needs approval" and r.target_column != "customer_name":
                questions.append(
                    {
                        "id": f"Q{len(questions)+1:02d}",
                        "category": "Weak Ingest Finding",
                        "table": r.target_table,
                        "column": r.target_column,
                        "question": f"No source description for {r.source_column}. Name proposed from column name alone. Importer review needed.",
                        "owner": "Importer",
                        "status": "Needs Approval",
                    }
                )

        curr_row = 2
        for q in questions:
            ws.cell(row=curr_row, column=1, value=q["id"]).font = self.font_mono
            ws.cell(row=curr_row, column=2, value=q["category"]).font = self.font_body
            ws.cell(row=curr_row, column=3, value=q["table"]).font = self.font_bold
            ws.cell(row=curr_row, column=4, value=q["column"]).font = self.font_mono
            ws.cell(row=curr_row, column=5, value=q["question"]).font = self.font_body
            ws.cell(row=curr_row, column=6, value=q["owner"]).font = self.font_body

            st_cell = ws.cell(row=curr_row, column=7, value=q["status"])
            st_cell.font = self.font_bold
            st_cell.alignment = Alignment(horizontal="center")
            if "Resolved" in q["status"]:
                st_cell.fill = self.status_fills["approved"]
            else:
                st_cell.fill = self.status_fills["needs approval"]

            for c in range(1, 8):
                ws.cell(row=curr_row, column=c).border = self.cell_border
                if curr_row % 2 == 1 and c != 7:
                    ws.cell(row=curr_row, column=c).fill = self.fill_zebra
            curr_row += 1

        self._autofit_columns(ws)

    def _build_change_log_sheet(self):
        ws = self.wb.create_sheet(title="Change log")
        ws.views.sheetView[0].showGridLines = True
        ws.freeze_panes = "A2"

        headers = ["Date", "Sheet", "Row ID", "Field Changed", "Old Value", "New Value", "Changed By", "Reason"]
        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=h)
            cell.font = self.font_header
            cell.fill = self.fill_header
            cell.alignment = Alignment(horizontal="center", vertical="center")

        log_entries = [
            {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "sheet": "Initial Generation",
                "row_id": "All",
                "field": "Model",
                "old": "None",
                "new": f"Version {self.model.version}",
                "by": "AI Medallion Pipeline",
                "why": "Initial automated ingestion and Medallion generation",
            }
        ]

        curr_row = 2
        for entry in log_entries:
            ws.cell(row=curr_row, column=1, value=entry["date"]).font = self.font_mono
            ws.cell(row=curr_row, column=2, value=entry["sheet"]).font = self.font_body
            ws.cell(row=curr_row, column=3, value=entry["row_id"]).font = self.font_mono
            ws.cell(row=curr_row, column=4, value=entry["field"]).font = self.font_body
            ws.cell(row=curr_row, column=5, value=entry["old"]).font = self.font_mono
            ws.cell(row=curr_row, column=6, value=entry["new"]).font = self.font_mono
            ws.cell(row=curr_row, column=7, value=entry["by"]).font = self.font_body
            ws.cell(row=curr_row, column=8, value=entry["why"]).font = self.font_body

            for c in range(1, 9):
                ws.cell(row=curr_row, column=c).border = self.cell_border
            curr_row += 1

        self._autofit_columns(ws)

    def _autofit_columns(self, ws):
        """Auto-adjusts column widths with padding."""
        for col in ws.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                val = str(cell.value or "")
                if len(val) > max_len:
                    # Limit max measured length to avoid excessively wide columns for multi-line notes
                    max_len = min(len(val), 60)
            ws.column_dimensions[col_letter].width = max(max_len + 3, 12)
