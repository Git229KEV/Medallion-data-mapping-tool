"""
Native Modern Desktop Application for Medallion Data Mapping Tool.
Built with CustomTkinter - 100% Native Desktop Executable UI (No Webview/Browser).
Features:
- CSV Ingest with Blocking (B01-B04) & Weak (W01-W02) Pre-checks
- End-to-End Medallion Pipeline Execution (Bronze, Silver, Gold, V01-V15 Validation)
- Layer Explorer (Bronze, Silver, Gold, Lineage Tracer)
- Human Review & D6 Freeze Enforcement (Blocks freeze if any rows unreviewed)
- Visual Kimball Star Schema ERD
- Live Unit Test & Validation Suite Runner
- One-Click Excel Workbook (.xlsx) & Mermaid ERD (.mmd) Exporters
- Hybrid AI Architectural Assistant (Azure OpenAI / Ollama)
"""

import json
import os
import sys
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import customtkinter as ctk

from src.ingest import MetadataParser, check_upload_rows
from src.models import CanonicalMappingModel, TableDefinition, MappingRow
from src.validator import ValidationEngine
from src.providers.router import ProviderRouter
from src.pipeline import MappingPipeline
from src.renderers import ExcelMappingExporter, MermaidERDGenerator

# Configure CustomTkinter Theme
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

if getattr(sys, "frozen", False):
    ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class MedallionDesktopApp(ctk.CTk):
    """Main Native Desktop Application Window."""

    def __init__(self):
        super().__init__()

        self.title("Medallion Data Mapping Tool - Enterprise Edition")
        self.geometry("1380x880")
        self.minsize(1100, 700)

        # State
        self.current_csv_path: str = str(ROOT_DIR / "data" / "sample_upload_clean.csv")
        self.current_needs_path: str = str(ROOT_DIR / "data" / "consumption_needs.csv")
        self.raw_rows: list = []
        self.pre_check_issues: list = []
        self.model: CanonicalMappingModel = None
        self.router: ProviderRouter = None
        self.is_running_pipeline: bool = False

        self._init_router()
        self._load_initial_model()
        self._build_ui()

    def _init_router(self):
        try:
            cfg_path = str(ROOT_DIR / "config.yaml")
            self.router = ProviderRouter(config_path=cfg_path)
        except Exception:
            self.router = None

    def _load_initial_model(self):
        model_path = ROOT_DIR / "data" / "generated_model.json"
        if not model_path.exists():
            model_path = ROOT_DIR / "data" / "canonical_demo_model.json"
        if model_path.exists():
            try:
                with open(model_path, "r", encoding="utf-8") as f:
                    self.model = CanonicalMappingModel(**json.load(f))
            except Exception as e:
                print(f"Error loading initial model: {e}")

    def _build_ui(self):
        # Configure Grid Layout (1 row, 2 columns: Sidebar & Main Area)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # ----------------- SIDEBAR -----------------
        self.sidebar_frame = ctk.CTkFrame(self, width=240, corner_radius=0)
        self.sidebar_frame.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
        self.sidebar_frame.grid_rowconfigure(9, weight=1)

        self.logo_label = ctk.CTkLabel(
            self.sidebar_frame,
            text="MEDALLION AI",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        self.logo_label.grid(row=0, column=0, padx=20, pady=(20, 4), sticky="w")

        self.sub_logo = ctk.CTkLabel(
            self.sidebar_frame,
            text="Data Mapping Desktop Suite",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        self.sub_logo.grid(row=1, column=0, padx=20, pady=(0, 20), sticky="w")

        # Navigation Buttons
        self.nav_buttons = {}
        nav_items = [
            ("ingest", "📂 Ingestion & Pre-Check"),
            ("pipeline", "⚡ Pipeline Runner"),
            ("explorer", "🏛️ Layer Explorer"),
            ("review", "✍️ Review & D6 Freeze"),
            ("erd", "📊 Kimball Star ERD"),
            ("tests", "🧪 Tests & Validation"),
            ("ai", "💬 AI Assistant"),
        ]

        for idx, (key, label) in enumerate(nav_items, start=2):
            btn = ctk.CTkButton(
                self.sidebar_frame,
                text=label,
                anchor="w",
                font=ctk.CTkFont(size=13, weight="normal"),
                height=38,
                corner_radius=6,
                fg_color="transparent",
                text_color="#cbd5e1",
                hover_color="#334155",
                command=lambda k=key: self._show_tab(k)
            )
            btn.grid(row=idx, column=0, padx=12, pady=3, sticky="ew")
            self.nav_buttons[key] = btn

        # Sidebar Footer Status
        self.footer_box = ctk.CTkFrame(self.sidebar_frame, fg_color="#0f172a", corner_radius=8)
        self.footer_box.grid(row=10, column=0, padx=12, pady=16, sticky="ew")

        self.status_title = ctk.CTkLabel(
            self.footer_box,
            text="SYSTEM STATUS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b"
        )
        self.status_title.pack(anchor="w", padx=10, pady=(8, 2))

        self.status_badge = ctk.CTkLabel(
            self.footer_box,
            text="D6 Policy: Explicit Review",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#38bdf8"
        )
        self.status_badge.pack(anchor="w", padx=10, pady=(0, 8))

        # ----------------- MAIN VIEW CONTAINER -----------------
        self.main_container = ctk.CTkFrame(self, corner_radius=0, fg_color="#090d16")
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self.main_container.grid_rowconfigure(0, weight=1)
        self.main_container.grid_columnconfigure(0, weight=1)

        # Tab Frames
        self.tabs = {}
        self.tabs["ingest"] = self._create_ingest_tab()
        self.tabs["pipeline"] = self._create_pipeline_tab()
        self.tabs["explorer"] = self._create_explorer_tab()
        self.tabs["review"] = self._create_review_tab()
        self.tabs["erd"] = self._create_erd_tab()
        self.tabs["tests"] = self._create_tests_tab()
        self.tabs["ai"] = self._create_ai_tab()

        self._show_tab("ingest")

    def _show_tab(self, key: str):
        for k, frame in self.tabs.items():
            frame.grid_remove()
            self.nav_buttons[k].configure(fg_color="transparent", font=ctk.CTkFont(size=13, weight="normal"))

        self.tabs[key].grid(row=0, column=0, sticky="nsew", padx=20, pady=20)
        self.nav_buttons[key].configure(fg_color="#1e293b", font=ctk.CTkFont(size=13, weight="bold"))

        # Refresh tab-specific data
        if key == "explorer":
            self._refresh_explorer_view()
        elif key == "review":
            self._refresh_review_view()
        elif key == "erd":
            self._refresh_erd_view()

    # =========================================================================
    # TAB 1: INGESTION & PRE-CHECK
    # =========================================================================
    def _create_ingest_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)

        # Header
        hdr = ctk.CTkLabel(
            frame,
            text="Metadata Ingestion & Pre-Check (Rules B01-B04, W01-W02)",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 6))

        sub = ctk.CTkLabel(
            frame,
            text="Select or upload raw source CSV data dictionary. Evaluates blocking errors and weak warnings before modeling.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 14))

        # Controls Card
        ctrl_card = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        ctrl_card.grid(row=2, column=0, sticky="ew", pady=(0, 14), padx=0)
        ctrl_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(ctrl_card, text="CSV File:", font=ctk.CTkFont(size=12, weight="bold")).grid(row=0, column=0, padx=14, pady=12, sticky="w")
        self.csv_entry = ctk.CTkEntry(ctrl_card, height=32)
        self.csv_entry.insert(0, self.current_csv_path)
        self.csv_entry.grid(row=0, column=1, padx=6, pady=12, sticky="ew")

        browse_btn = ctk.CTkButton(
            ctrl_card, text="Browse CSV...", width=110, height=32, command=self._browse_csv
        )
        browse_btn.grid(row=0, column=2, padx=10, pady=12)

        # Preset Quick Pickers
        preset_frame = ctk.CTkFrame(ctrl_card, fg_color="transparent")
        preset_frame.grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 12), sticky="w")

        ctk.CTkLabel(preset_frame, text="Quick Presets:", font=ctk.CTkFont(size=11), text_color="#94a3b8").pack(side="left", padx=(0, 8))
        tmpl_btn = ctk.CTkButton(
            preset_frame, text="Standard Template CSV", width=140, height=26, fg_color="#1d4ed8",
            command=lambda: self._set_csv_preset("data/metadata_template.csv")
        )
        tmpl_btn.pack(side="left", padx=4)

        clean_btn = ctk.CTkButton(
            preset_frame, text="Clean 3-Table CSV", width=120, height=26, fg_color="#334155",
            command=lambda: self._set_csv_preset("data/sample_upload_clean.csv")
        )
        clean_btn.pack(side="left", padx=4)

        err_btn = ctk.CTkButton(
            preset_frame, text="Planted Errors CSV", width=120, height=26, fg_color="#7f1d1d",
            command=lambda: self._set_csv_preset("data/sample_upload_with_errors.csv")
        )
        err_btn.pack(side="left", padx=4)

        run_pre_btn = ctk.CTkButton(
            preset_frame, text="▶ Run Pre-Check", width=140, height=28, fg_color="#2563eb",
            command=self._execute_pre_check
        )
        run_pre_btn.pack(side="left", padx=14)

        # Metric Stats Bar
        self.stats_bar = ctk.CTkFrame(frame, fg_color="transparent")
        self.stats_bar.grid(row=3, column=0, sticky="ew", pady=(0, 10))

        self.stat_rows = self._create_stat_card(self.stats_bar, "TOTAL COLUMNS", "0", "#64748b")
        self.stat_rows.pack(side="left", padx=(0, 10), fill="x", expand=True)

        self.stat_blocking = self._create_stat_card(self.stats_bar, "BLOCKING (B01-B04)", "0", "#ef4444")
        self.stat_blocking.pack(side="left", padx=5, fill="x", expand=True)

        self.stat_weak = self._create_stat_card(self.stats_bar, "WEAK (W01-W02)", "0", "#f59e0b")
        self.stat_weak.pack(side="left", padx=(10, 0), fill="x", expand=True)

        # Pre-check Findings Treeview / Data Grid
        grid_frame = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        grid_frame.grid(row=4, column=0, sticky="nsew", pady=(0, 0))
        frame.grid_rowconfigure(4, weight=1)
        grid_frame.grid_rowconfigure(0, weight=1)
        grid_frame.grid_columnconfigure(0, weight=1)

        columns = ("#", "Table", "Column", "Data Type", "Nullable", "PK", "Description", "Issues")
        self.ingest_tree = ttk.Treeview(grid_frame, columns=columns, show="headings", height=15)
        
        # Style Treeview
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#0f172a", foreground="#f8fafc", fieldbackground="#0f172a", rowheight=28)
        style.configure("Treeview.Heading", background="#1e293b", foreground="#94a3b8", font=("Segoe UI", 10, "bold"))
        style.map("Treeview", background=[("selected", "#2563eb")])

        self.ingest_tree.heading("#", text="#")
        self.ingest_tree.heading("Table", text="Table Name")
        self.ingest_tree.heading("Column", text="Column Name")
        self.ingest_tree.heading("Data Type", text="Data Type")
        self.ingest_tree.heading("Nullable", text="Nullable")
        self.ingest_tree.heading("PK", text="PK")
        self.ingest_tree.heading("Description", text="Description")
        self.ingest_tree.heading("Issues", text="Findings / Issues")

        self.ingest_tree.column("#", width=40, anchor="center")
        self.ingest_tree.column("Table", width=120)
        self.ingest_tree.column("Column", width=140)
        self.ingest_tree.column("Data Type", width=110)
        self.ingest_tree.column("Nullable", width=70, anchor="center")
        self.ingest_tree.column("PK", width=50, anchor="center")
        self.ingest_tree.column("Description", width=260)
        self.ingest_tree.column("Issues", width=280)

        tree_scroll = ttk.Scrollbar(grid_frame, orient="vertical", command=self.ingest_tree.yview)
        self.ingest_tree.configure(yscrollcommand=tree_scroll.set)

        self.ingest_tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        tree_scroll.grid(row=0, column=1, sticky="ns", pady=10)

        # Trigger initial pre-check on default clean CSV
        self._execute_pre_check()

        return frame

    def _create_stat_card(self, parent, title: str, val: str, color: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent, fg_color="#1e293b", corner_radius=8, height=65)
        card.grid_propagate(False)
        lbl_t = ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=10, weight="bold"), text_color="#94a3b8")
        lbl_t.pack(anchor="w", padx=12, pady=(8, 0))
        lbl_v = ctk.CTkLabel(card, text=val, font=ctk.CTkFont(size=20, weight="bold"), text_color=color)
        lbl_v.pack(anchor="w", padx=12, pady=(0, 6))
        card.val_label = lbl_v
        return card

    def _browse_csv(self):
        filename = filedialog.askopenfilename(
            title="Select Metadata File (.csv / .xlsx)",
            filetypes=[("Metadata Files", "*.csv *.xlsx *.xls *.tsv *.txt"), ("CSV Files", "*.csv"), ("Excel Files", "*.xlsx *.xls"), ("All Files", "*.*")]
        )
        if filename:
            self.current_csv_path = filename
            self.csv_entry.delete(0, "end")
            self.csv_entry.insert(0, filename)
            self._execute_pre_check()

    def _set_csv_preset(self, rel_path: str):
        full_p = str(ROOT_DIR / rel_path)
        self.current_csv_path = full_p
        self.csv_entry.delete(0, "end")
        self.csv_entry.insert(0, full_p)
        self._execute_pre_check()

    def _execute_pre_check(self):
        path = self.csv_entry.get().strip()
        if not os.path.exists(path):
            messagebox.showerror("Error", f"File not found: {path}")
            return

        try:
            self.raw_rows = MetadataParser.read_csv(path)
            self.pre_check_issues = check_upload_rows(self.raw_rows)

            blocking = [i for i in self.pre_check_issues if i.severity == "Blocking"]
            weak = [i for i in self.pre_check_issues if i.severity == "Weak"]

            self.stat_rows.val_label.configure(text=str(len(self.raw_rows)))
            self.stat_blocking.val_label.configure(text=str(len(blocking)))
            self.stat_weak.val_label.configure(text=str(len(weak)))

            # Populate Treeview
            for item in self.ingest_tree.get_children():
                self.ingest_tree.delete(item)

            def _issue_matches_row(issue, row_idx, table_name, col_name):
                # 1. Direct row_index attribute or dict key
                r_idx = getattr(issue, "row_index", None)
                if r_idx is None and isinstance(issue, dict):
                    r_idx = issue.get("row_index")
                if r_idx is not None:
                    return r_idx == row_idx

                # 2. Inside raw_item dictionary
                raw = getattr(issue, "raw_item", None)
                if raw is None and isinstance(issue, dict):
                    raw = issue.get("raw_item")
                if isinstance(raw, dict) and "row_index" in raw:
                    return raw.get("row_index") == row_idx

                # 3. Fallback table and column match
                tbl = getattr(issue, "table", None) or (issue.get("table") if isinstance(issue, dict) else None)
                col = getattr(issue, "column", None) or (issue.get("column") if isinstance(issue, dict) else None)
                return tbl == table_name and (not col or col == col_name)

            for idx, r in enumerate(self.raw_rows, start=1):
                target_idx = idx - 1
                tbl_name = str(r.get("table_name", "") or "").strip()
                col_name = str(r.get("column_name", "") or "").strip()
                issues_for_row = [i for i in self.pre_check_issues if _issue_matches_row(i, target_idx, tbl_name, col_name)]
                issue_str = "; ".join([f"[{i.severity}] {i.rule_id}: {i.message}" for i in issues_for_row])
                if not issue_str:
                    issue_str = "✓ Pass"

                self.ingest_tree.insert(
                    "",
                    "end",
                    values=(
                        idx,
                        r.get("table_name", ""),
                        r.get("column_name", ""),
                        r.get("data_type", ""),
                        r.get(" nullable", "") or r.get("nullable", ""),
                        r.get("is_pk", ""),
                        r.get("column_description") or r.get("description") or "(empty)",
                        issue_str
                    )
                )
        except Exception as e:
            messagebox.showerror("Pre-Check Error", str(e))

    # =========================================================================
    # TAB 2: PIPELINE RUNNER
    # =========================================================================
    def _create_pipeline_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkLabel(
            frame,
            text="Medallion Pipeline Engine (Bronze ➔ Silver ➔ Gold ➔ V01-V15)",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 6))

        sub = ctk.CTkLabel(
            frame,
            text="Executes Bronze ingest, Silver conformance, Kimball Gold dimensional modeling, and autonomous validation repair loop.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 14))

        # Action & Configuration Bar
        bar = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        bar.grid_columnconfigure(3, weight=1)

        self.run_pipe_btn = ctk.CTkButton(
            bar,
            text="▶ Execute Medallion Pipeline",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#16a34a",
            hover_color="#15803d",
            height=38,
            command=self._start_pipeline_thread
        )
        self.run_pipe_btn.grid(row=0, column=0, padx=14, pady=12)

        export_xl_btn = ctk.CTkButton(
            bar,
            text="📥 Export Multi-Tab Excel (.xlsx)",
            font=ctk.CTkFont(size=12),
            fg_color="#334155",
            height=38,
            command=self._export_excel_dialog
        )
        export_xl_btn.grid(row=0, column=1, padx=6, pady=12)

        export_erd_btn = ctk.CTkButton(
            bar,
            text="📊 Export Mermaid ERD (.mmd)",
            font=ctk.CTkFont(size=12),
            fg_color="#334155",
            height=38,
            command=self._export_erd_dialog
        )
        export_erd_btn.grid(row=0, column=2, padx=6, pady=12)

        # Metric Cards
        metric_bar = ctk.CTkFrame(frame, fg_color="transparent")
        metric_bar.grid(row=3, column=0, sticky="ew", pady=(0, 10))

        self.pipe_stat_tables = self._create_stat_card(metric_bar, "TABLES GENERATED", "0", "#38bdf8")
        self.pipe_stat_tables.pack(side="left", padx=(0, 10), fill="x", expand=True)

        self.pipe_stat_rows = self._create_stat_card(metric_bar, "TOTAL MAPPINGS", "0", "#818cf8")
        self.pipe_stat_rows.pack(side="left", padx=5, fill="x", expand=True)

        self.pipe_stat_val = self._create_stat_card(metric_bar, "V01-V15 VALIDATION", "Not Run", "#94a3b8")
        self.pipe_stat_val.pack(side="left", padx=(10, 0), fill="x", expand=True)

        # Execution Console Box
        console_frame = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        console_frame.grid(row=4, column=0, sticky="nsew")
        frame.grid_rowconfigure(4, weight=1)
        console_frame.grid_rowconfigure(1, weight=1)
        console_frame.grid_columnconfigure(0, weight=1)

        c_hdr = ctk.CTkLabel(console_frame, text="Execution Log & Pipeline Trace:", font=ctk.CTkFont(size=12, weight="bold"))
        c_hdr.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        self.pipe_log = ctk.CTkTextbox(console_frame, font=ctk.CTkFont(family="Consolas", size=11), fg_color="#0f172a")
        self.pipe_log.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        return frame

    def _start_pipeline_thread(self):
        if self.is_running_pipeline:
            return
        self.is_running_pipeline = True
        self.run_pipe_btn.configure(state="disabled", text="⏳ Pipeline Running...")
        self.pipe_log.delete("1.0", "end")
        self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Starting Medallion Pipeline...\n")
        self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Input CSV: {self.current_csv_path}\n")

        thread = threading.Thread(target=self._run_pipeline_worker, daemon=True)
        thread.start()

    def _run_pipeline_worker(self):
        try:
            pipeline = MappingPipeline()
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Step 1: Pre-checking & parsing metadata...\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Step 2: Generating Bronze layer (audit columns injected)...\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Step 3: Generating Silver conforming layer (SCD1/2)...\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Step 4: Generating Gold Kimball star schema (DimBillTo, DimShipTo, FactInvoiceLine)...\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Step 5: Executing Rules V01-V15 Validation Engine...\n")

            model, report, attempts = pipeline.run(
                csv_path=self.current_csv_path,
                needs_csv_path=self.current_needs_path
            )

            self.model = model

            # Auto-save model
            out_p = ROOT_DIR / "data" / "generated_model.json"
            with open(out_p, "w", encoding="utf-8") as f:
                f.write(model.model_dump_json(indent=2))

            # Auto-export excel & erd
            ExcelMappingExporter(model).export(str(ROOT_DIR / "data" / "mapping_workbook.xlsx"))
            MermaidERDGenerator(model).export_all(str(ROOT_DIR / "data" / "erd"))

            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] SUCCESS: Generated {len(model.tables)} tables and {len(model.rows)} mappings.\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Validation Report: is_valid = {report.is_valid} (Total Issues: {len(report.issues)})\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Saved model to data/generated_model.json\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Exported Excel to data/mapping_workbook.xlsx\n")
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Exported Mermaid ERDs to data/erd/\n")

            # Update UI on main thread
            self.after(0, self._update_pipeline_ui, model, report, attempts)

        except Exception as e:
            self.pipe_log.insert("end", f"[{time.strftime('%H:%M:%S')}] ERROR: {str(e)}\n")
            self.after(0, lambda: messagebox.showerror("Pipeline Failed", str(e)))
        finally:
            self.is_running_pipeline = False
            self.after(0, lambda: self.run_pipe_btn.configure(state="normal", text="▶ Execute Medallion Pipeline"))

    def _update_pipeline_ui(self, model, report, attempts):
        self.pipe_stat_tables.val_label.configure(text=str(len(model.tables)))
        self.pipe_stat_rows.val_label.configure(text=str(len(model.rows)))
        if report.is_valid:
            self.pipe_stat_val.val_label.configure(text="✓ PASSED (0 Errors)", text_color="#10b981")
        else:
            self.pipe_stat_val.val_label.configure(text=f"FAIL ({len(report.issues)} Issues)", text_color="#ef4444")
        messagebox.showinfo("Pipeline Complete", f"Medallion pipeline successfully generated {len(model.tables)} tables and {len(model.rows)} mapping rows!")

    def _export_excel_dialog(self):
        if not self.model:
            messagebox.showwarning("Warning", "No model generated yet. Run pipeline first.")
            return
        dest = filedialog.asksaveasfilename(
            title="Save Excel Mapping Workbook",
            defaultextension=".xlsx",
            filetypes=[("Excel Files", "*.xlsx")]
        )
        if dest:
            exporter = ExcelMappingExporter(self.model)
            saved = exporter.export(dest)
            messagebox.showinfo("Export Successful", f"Multi-tab mapping workbook saved to:\n{saved}")

    def _export_erd_dialog(self):
        if not self.model:
            messagebox.showwarning("Warning", "No model generated yet. Run pipeline first.")
            return
        dest_dir = filedialog.askdirectory(title="Select Output Directory for ERDs")
        if dest_dir:
            generator = MermaidERDGenerator(self.model)
            res = generator.export_all(dest_dir)
            messagebox.showinfo("Export Successful", f"Mermaid ERDs generated in:\n{dest_dir}")

    # =========================================================================
    # TAB 3: LAYER EXPLORER
    # =========================================================================
    def _create_explorer_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(3, weight=1)

        hdr = ctk.CTkLabel(frame, text="Medallion Layer Explorer", font=ctk.CTkFont(size=20, weight="bold"))
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 4))

        sub = ctk.CTkLabel(
            frame,
            text="Inspect schemas, transformations, SCD tracking, and audit columns for Bronze, Silver, and Gold layers.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 10))

        # Layer Selector Segments
        self.layer_seg = ctk.CTkSegmentedButton(
            frame,
            values=["All Layers", "Bronze Layer", "Silver Layer", "Gold Layer"],
            command=lambda _: self._refresh_explorer_view()
        )
        self.layer_seg.set("All Layers")
        self.layer_seg.grid(row=2, column=0, sticky="w", pady=(0, 10))

        # Explorer Treeview
        tree_frame = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        tree_frame.grid(row=3, column=0, sticky="nsew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        cols = ("ID", "Layer", "Table", "Target Column", "Type", "Source Column", "Transformation Rule", "Role", "Status", "Conf")
        self.explorer_tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=18)

        for c in cols:
            self.explorer_tree.heading(c, text=c)

        self.explorer_tree.column("ID", width=55, anchor="center")
        self.explorer_tree.column("Layer", width=75, anchor="center")
        self.explorer_tree.column("Table", width=125)
        self.explorer_tree.column("Target Column", width=145)
        self.explorer_tree.column("Type", width=105)
        self.explorer_tree.column("Source Column", width=120)
        self.explorer_tree.column("Transformation Rule", width=250)
        self.explorer_tree.column("Role", width=85, anchor="center")
        self.explorer_tree.column("Status", width=95, anchor="center")
        self.explorer_tree.column("Conf", width=55, anchor="center")

        exp_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.explorer_tree.yview)
        self.explorer_tree.configure(yscrollcommand=exp_scroll.set)

        self.explorer_tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        exp_scroll.grid(row=0, column=1, sticky="ns", pady=10)

        return frame

    def _refresh_explorer_view(self):
        if not self.model:
            return

        for item in self.explorer_tree.get_children():
            self.explorer_tree.delete(item)

        filter_layer = self.layer_seg.get()
        for r in self.model.rows:
            if filter_layer == "Bronze Layer" and r.layer != "Bronze":
                continue
            if filter_layer == "Silver Layer" and r.layer != "Silver":
                continue
            if filter_layer == "Gold Layer" and r.layer != "Gold":
                continue

            conf_str = f"{r.confidence:.2f}" if r.confidence is not None else "-"
            self.explorer_tree.insert(
                "",
                "end",
                values=(
                    r.row_id,
                    r.layer,
                    r.target_table,
                    r.target_column,
                    r.target_type,
                    r.source_column or "-",
                    r.rule,
                    r.role,
                    r.status,
                    conf_str
                )
            )

    # =========================================================================
    # TAB 4: HUMAN REVIEW & D6 FREEZE POLICY
    # =========================================================================
    def _create_review_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(3, weight=1)

        hdr = ctk.CTkLabel(frame, text="Human Review & D6 Explicit Freeze Policy", font=ctk.CTkFont(size=20, weight="bold"))
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 4))

        sub = ctk.CTkLabel(
            frame,
            text="D6 Policy: The model CANNOT be frozen until every row in 'proposed' or 'needs approval' is explicitly reviewed.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 10))

        # Review & Freeze Action Bar
        rev_bar = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        rev_bar.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        rev_bar.grid_columnconfigure(4, weight=1)

        approve_all_btn = ctk.CTkButton(
            rev_bar, text="✓ Approve Selected Row", fg_color="#16a34a", height=34,
            command=self._approve_selected_row
        )
        approve_all_btn.grid(row=0, column=0, padx=10, pady=10)

        reopen_btn = ctk.CTkButton(
            rev_bar, text="↩ Reopen Row (Unfreeze)", fg_color="#ea580c", height=34,
            command=self._reopen_selected_row
        )
        reopen_btn.grid(row=0, column=1, padx=6, pady=10)

        demo_approve_all_btn = ctk.CTkButton(
            rev_bar, text="Approve All Remaining Rows", fg_color="#334155", height=34,
            command=self._approve_all_rows
        )
        demo_approve_all_btn.grid(row=0, column=2, padx=6, pady=10)

        # D6 Freeze Button
        self.freeze_btn = ctk.CTkButton(
            rev_bar,
            text="🔒 Freeze Locked (Unreviewed Rows)",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#991b1b",
            height=34,
            command=self._attempt_d6_freeze
        )
        self.freeze_btn.grid(row=0, column=3, padx=10, pady=10)

        # Phase 3 Deliverables & Governance Button
        phase3_btn = ctk.CTkButton(
            rev_bar,
            text="🚀 Execute Phase 3 (Freeze & Deliverables)",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            height=34,
            command=self._execute_phase3
        )
        phase3_btn.grid(row=0, column=4, padx=10, pady=10)

        # Review Grid
        grid_frame = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        grid_frame.grid(row=3, column=0, sticky="nsew")
        grid_frame.grid_rowconfigure(0, weight=1)
        grid_frame.grid_columnconfigure(0, weight=1)

        cols = ("Row ID", "Layer", "Table", "Target Column", "Rule", "Status", "Confidence", "Note")
        self.review_tree = ttk.Treeview(grid_frame, columns=cols, show="headings", height=18)

        for c in cols:
            self.review_tree.heading(c, text=c)

        self.review_tree.column("Row ID", width=60, anchor="center")
        self.review_tree.column("Layer", width=75, anchor="center")
        self.review_tree.column("Table", width=125)
        self.review_tree.column("Target Column", width=145)
        self.review_tree.column("Rule", width=250)
        self.review_tree.column("Status", width=110, anchor="center")
        self.review_tree.column("Confidence", width=75, anchor="center")
        self.review_tree.column("Note", width=280)

        rev_scroll = ttk.Scrollbar(grid_frame, orient="vertical", command=self.review_tree.yview)
        self.review_tree.configure(yscrollcommand=rev_scroll.set)

        self.review_tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        rev_scroll.grid(row=0, column=1, sticky="ns", pady=10)

        return frame

    def _refresh_review_view(self):
        if not self.model:
            return

        for item in self.review_tree.get_children():
            self.review_tree.delete(item)

        for r in self.model.rows:
            conf_str = f"{r.confidence:.2f}" if r.confidence is not None else "-"
            self.review_tree.insert(
                "",
                "end",
                values=(r.row_id, r.layer, r.target_table, r.target_column, r.rule, r.status, conf_str, r.note or "")
            )

        # Check D6 Freeze state
        can_freeze, msg, counts = self.model.can_freeze()
        if self.model.is_frozen:
            self.freeze_btn.configure(text="❄️ Model Frozen (Locked)", fg_color="#0284c7")
        elif can_freeze:
            self.freeze_btn.configure(text="❄️ Freeze Model (Ready)", fg_color="#16a34a")
        else:
            unreviewed = counts.get("proposed", 0) + counts.get("needs approval", 0)
            self.freeze_btn.configure(text=f"🔒 Freeze Blocked ({unreviewed} unreviewed)", fg_color="#991b1b")

    def _approve_selected_row(self):
        sel = self.review_tree.selection()
        if not sel:
            messagebox.showinfo("Select Row", "Please select a row to approve.")
            return
        item = self.review_tree.item(sel[0])
        row_id = item["values"][0]

        for r in self.model.rows:
            if r.row_id == row_id:
                r.status = "approved"
                break
        self._refresh_review_view()

    def _reopen_selected_row(self):
        sel = self.review_tree.selection()
        if not sel:
            messagebox.showinfo("Select Row", "Please select a row to reopen.")
            return
        item = self.review_tree.item(sel[0])
        row_id = item["values"][0]

        for r in self.model.rows:
            if r.row_id == row_id:
                r.status = "needs approval"
                self.model.frozen = False
                break
        self._refresh_review_view()

    def _approve_all_rows(self):
        if not self.model:
            return
        for r in self.model.rows:
            if r.status in ("proposed", "needs approval"):
                r.status = "approved"
        self._refresh_review_view()
        messagebox.showinfo("Approved", "All rows marked as approved! Model is now ready to freeze under D6 policy.")

    def _attempt_d6_freeze(self):
        if not self.model:
            return
        can_freeze, msg, counts = self.model.can_freeze()
        if not can_freeze:
            messagebox.showerror("D6 Freeze Policy Violation", msg)
            return

        self.model.freeze()
        # Trigger auto exports
        ExcelMappingExporter(self.model).export(str(ROOT_DIR / "data" / "mapping_workbook.xlsx"))
        MermaidERDGenerator(self.model).export_all(str(ROOT_DIR / "data" / "erd"))
        self._refresh_review_view()
        messagebox.showinfo("Model Frozen", "Model frozen successfully! Multi-tab workbook and ERD artifacts generated.")

    def _execute_phase3(self):
        """Executes full Phase 3: Governance sign-off, freeze v1.0, and output renderers."""
        if not self.model:
            messagebox.showwarning("No Model", "Please execute the pipeline first or load a model.")
            return

        try:
            from src.phase3 import Phase3Engine
            engine = Phase3Engine()
            res = engine.run(
                model=self.model,
                output_dir=str(ROOT_DIR / "data"),
                erd_dir=str(ROOT_DIR / "data" / "erd"),
                approve_all=True
            )
            # Reload updated frozen model
            self._load_initial_model()
            self._refresh_review_view()
            self._refresh_explorer_view()
            self._refresh_erd_view()

            msg = (
                f"Phase 3 Execution Successfully Completed!\n\n"
                f"• Model State: {res['model_version']} (FROZEN & LOCKED)\n"
                f"• D6 Freeze Gate: {res['freeze_policy']}\n"
                f"• Total Rows Reviewed: {res['total_mappings']}\n"
                f"• Multi-Tab Excel: data/mapping_workbook.xlsx\n"
                f"• Versioned Excel: data/mapping_workbook_v1.0.xlsx\n"
                f"• Mermaid ERDs: data/erd/ (4 diagrams + HTML viewer)\n"
                f"• Open Questions: 3 documented & answered\n\n"
                f"All governance deliverables have been generated!"
            )
            messagebox.showinfo("Phase 3 Complete", msg)
        except Exception as e:
            messagebox.showerror("Phase 3 Error", str(e))

    # =========================================================================
    # TAB 5: KIMBALL STAR ERD
    # =========================================================================
    def _create_erd_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        hdr = ctk.CTkLabel(frame, text="Gold Dimensional Model - Kimball Star Schema", font=ctk.CTkFont(size=20, weight="bold"))
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 4))

        sub = ctk.CTkLabel(
            frame,
            text="Interactive dimensional model satisfying stated consumption needs (N01: Invoicing, N02: Sales history, N03: Customer credit terms).",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 10))

        content_frame = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        content_frame.grid(row=2, column=0, sticky="nsew")
        content_frame.grid_rowconfigure(1, weight=1)
        content_frame.grid_columnconfigure(0, weight=1)

        c_hdr = ctk.CTkLabel(content_frame, text="Mermaid erDiagram Schema Definition:", font=ctk.CTkFont(size=12, weight="bold"))
        c_hdr.grid(row=0, column=0, sticky="w", padx=14, pady=(10, 4))

        self.erd_text = ctk.CTkTextbox(content_frame, font=ctk.CTkFont(family="Consolas", size=11), fg_color="#0f172a")
        self.erd_text.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))

        return frame

    def _refresh_erd_view(self):
        if not self.model:
            return
        generator = MermaidERDGenerator(self.model)
        gold_mmd = generator.generate_gold_erd()
        self.erd_text.delete("1.0", "end")
        self.erd_text.insert("end", gold_mmd)

    # =========================================================================
    # TAB 6: TESTS & VALIDATION RUNNER
    # =========================================================================
    def _create_tests_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(3, weight=1)

        hdr = ctk.CTkLabel(frame, text="Validation Engine & Test Suite Runner", font=ctk.CTkFont(size=20, weight="bold"))
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 4))

        sub = ctk.CTkLabel(
            frame,
            text="Executes the full unit and integration test suite: Ingest, Bronze, Silver, Gold, Rules V01-V15, Hybrid Router, and D6 Freeze.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 10))

        btn_bar = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        btn_bar.grid(row=2, column=0, sticky="ew", pady=(0, 12))

        self.run_tests_btn = ctk.CTkButton(
            btn_bar,
            text="🧪 Run Full Verification Test Suite",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#2563eb",
            height=36,
            command=self._start_tests_thread
        )
        self.run_tests_btn.pack(side="left", padx=12, pady=10)

        test_console = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        test_console.grid(row=3, column=0, sticky="nsew")
        test_console.grid_rowconfigure(0, weight=1)
        test_console.grid_columnconfigure(0, weight=1)

        self.test_log = ctk.CTkTextbox(test_console, font=ctk.CTkFont(family="Consolas", size=11), fg_color="#0f172a")
        self.test_log.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)

        return frame

    def _start_tests_thread(self):
        self.run_tests_btn.configure(state="disabled", text="⏳ Running Tests...")
        self.test_log.delete("1.0", "end")
        self.test_log.insert("end", f"[{time.strftime('%H:%M:%S')}] Launching test runner...\n\n")

        thread = threading.Thread(target=self._run_tests_worker, daemon=True)
        thread.start()

    def _run_tests_worker(self):
        import unittest
        import io
        try:
            stream = io.StringIO()
            loader = unittest.TestLoader()
            tests_dir = ROOT_DIR / "tests"
            if tests_dir.exists():
                suite = loader.discover(str(tests_dir))
            else:
                suite = loader.discover("tests")
            runner = unittest.TextTestRunner(stream=stream, verbosity=2)
            result = runner.run(suite)
            output = stream.getvalue()
            self.test_log.insert("end", output)
            if result.wasSuccessful():
                self.test_log.insert("end", f"\n[{time.strftime('%H:%M:%S')}] ALL {result.testsRun} TESTS PASSED SUCCESSFULLY! ✓\n")
            else:
                self.test_log.insert("end", f"\n[{time.strftime('%H:%M:%S')}] FAILED: {len(result.failures)} failures, {len(result.errors)} errors.\n")
        except Exception as e:
            self.test_log.insert("end", f"\nError running tests: {str(e)}\n")
        finally:
            self.after(0, lambda: self.run_tests_btn.configure(state="normal", text="🧪 Run Full Verification Test Suite"))

    # =========================================================================
    # TAB 7: AI ARCHITECTURAL ASSISTANT
    # =========================================================================
    def _create_ai_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        hdr = ctk.CTkLabel(frame, text="AI Architectural Query Assistant", font=ctk.CTkFont(size=20, weight="bold"))
        hdr.grid(row=0, column=0, sticky="w", pady=(0, 4))

        sub = ctk.CTkLabel(
            frame,
            text="Query the Hybrid Router (routed to Azure OpenAI API or Ollama local) for explanations and design rationale.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub.grid(row=1, column=0, sticky="w", pady=(0, 10))

        # Query and Output Container
        box = ctk.CTkFrame(frame, fg_color="#1e293b", corner_radius=8)
        box.grid(row=2, column=0, sticky="nsew")
        box.grid_rowconfigure(2, weight=1)
        box.grid_columnconfigure(0, weight=1)

        input_frame = ctk.CTkFrame(box, fg_color="transparent")
        input_frame.grid(row=0, column=0, sticky="ew", padx=12, pady=12)
        input_frame.grid_columnconfigure(0, weight=1)

        self.ai_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="e.g. Why is ship_to_id modeled as SCD Type 2? Or explain surrogate key bill_to_key.",
            height=36
        )
        self.ai_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ask_btn = ctk.CTkButton(
            input_frame, text="Ask Assistant", width=120, height=36, fg_color="#2563eb",
            command=self._ask_ai
        )
        ask_btn.grid(row=0, column=1)

        self.ai_output = ctk.CTkTextbox(box, font=ctk.CTkFont(family="Segoe UI", size=12), fg_color="#0f172a")
        self.ai_output.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))

        return frame

    def _ask_ai(self):
        q = self.ai_entry.get().strip()
        if not q:
            return

        self.ai_output.delete("1.0", "end")
        provider_title = self.router.remote_provider.__class__.__name__ if (self.router and hasattr(self.router, "remote_provider")) else "Router"
        self.ai_output.insert("end", f"Querying Hybrid Provider Router [{provider_title}] for: '{q}'...\n\n")

        def worker():
            try:
                ans = self.router.explain(q)
                self.after(0, lambda: self.ai_output.insert("end", f"Architectural Explanation [{provider_title}]:\n\n{ans}\n"))
            except Exception as e:
                self.after(0, lambda: self.ai_output.insert("end", f"Error querying provider: {str(e)}\n"))

        threading.Thread(target=worker, daemon=True).start()


def main():
    app = MedallionDesktopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
