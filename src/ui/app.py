"""
Desktop Webview Application for AI Medallion Data Mapping Tool.
Provides an interactive, high-fidelity UI matching the Walkthrough:
- Ingestion pre-check with blocking/weak findings
- Section 4 Metadata CSV Template guidance & one-click download
- Medallion lineage chain (Bronze, Silver, Gold)
- Multi-Model AI Agent Selector (Azure OpenAI, Gemini, Claude, ChatGPT, Ollama)
- Tiered routing: Ollama for basic tasks, Azure OpenAI for high-end Kimball/Gold tasks
- Importer & Architect review screens with D6 explicit review freeze enforcement
- Live Gold/Silver/Bronze ERD diagram (Mermaid)
- Multi-tab Mapping Workbook with Excel export
- Interactive AI Architectural Assistant Q&A
"""

import json
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional, Dict, Any, List

from src.ingest import MetadataParser, check_upload_rows
from src.bronze import BronzeGenerator
from src.models import CanonicalMappingModel
from src.validator import ValidationEngine
from src.providers.router import ProviderRouter, SUPPORTED_MODELS

if getattr(sys, "frozen", False):
    ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    ROOT_DIR = Path(__file__).resolve().parent.parent.parent
PORT = 8765


def mask_key(k: Optional[str]) -> str:
    if not k:
        return ""
    k = k.strip()
    if len(k) <= 8:
        return "••••••••"
    return k[:4] + "••••••••" + k[-4:]


def get_active_summary(router: ProviderRouter) -> str:
    mode = (router.mode or os.getenv("AI_ROUTING_MODE", "tiered")).strip().lower()
    override = (router.active_model_override or os.getenv("ACTIVE_AI_MODEL", "")).strip()

    names = {
        # Claude
        "claude-fable-5-1": "Claude Fable 5.1",
        "claude-opus-5-5": "Claude Opus 5.5",
        "claude-sonnet-5-5": "Claude Sonnet 5.5",
        "claude-haiku-5-5": "Claude Haiku 5.5",
        "claude-3-5-sonnet-20241022": "Claude 3.5 Sonnet",
        "claude-3-7-sonnet-20250219": "Claude 3.7 Sonnet",
        "claude-3-opus-20240229": "Claude 3 Opus",
        "claude-3-5-haiku-20241022": "Claude 3.5 Haiku",
        # Gemini
        "gemini-4-argon": "Gemini 4 Argon",
        "gemini-3.8-flash": "Gemini 3.8 Flash",
        "gemini-3.6-flash": "Gemini 3.6 Flash",
        "gemini-2.5-pro": "Gemini 2.5 Pro",
        "gemini-2.5-flash": "Gemini 2.5 Flash",
        # Azure / ChatGPT
        "gpt-6.1-terra": "GPT-6.1 Terra",
        "gpt-4o": "GPT-4o",
        "gpt-4o-mini": "GPT-4o Mini",
        "o1": "o1",
        "o3-mini": "o3-mini",
        # Ollama
        "llama3.1:8b": "Llama 3.1 8B",
        "llama3.2:3b": "Llama 3.2 3B",
        "mistral:latest": "Mistral 7B",
        "qwen2.5-coder:7b": "Qwen 2.5 Coder 7B",
    }

    if mode == "tiered":
        basic_name = names.get(router.local_provider.model_name, "Basic")
        if override:
            high_name = names.get(override, override)
            if override.startswith("claude"):
                return f"Tiered: Ollama ({basic_name}) + Claude ({high_name})"
            elif override.startswith("gemini"):
                return f"Tiered: Ollama ({basic_name}) + Gemini ({high_name})"
            elif override.startswith("gpt") or override.startswith("o"):
                return f"Tiered: Ollama ({basic_name}) + Azure ({high_name})"
            elif override.startswith("llama") or override.startswith("mistral") or override.startswith("qwen"):
                return f"Tiered: Ollama ({high_name}) + Azure (GPT-6.1 Terra)"
        azure_dep = names.get(router.azure_provider.deployment_name, router.azure_provider.deployment_name)
        return f"Tiered: Ollama ({basic_name}) + Azure ({azure_dep})"

    # Dedicated Single Provider Mode
    prov_key = mode
    if prov_key == "dedicated":
        if override.startswith("claude"):
            prov_key = "claude"
        elif override.startswith("gemini"):
            prov_key = "gemini"
        elif override.startswith("llama") or override.startswith("mistral") or override.startswith("qwen"):
            prov_key = "ollama"
        elif override.startswith("gpt") or override.startswith("o"):
            prov_key = "azure" if router.azure_provider.is_configured() else "chatgpt"
        else:
            prov_key = "claude" if router.anthropic_provider.is_configured() else "azure"

    if prov_key == "claude":
        m = override if (override and override.startswith("claude")) else router.anthropic_provider.model_name
        return f"Dedicated: Claude ({names.get(m, m)})"
    elif prov_key == "gemini":
        m = override if (override and override.startswith("gemini")) else router.gemini_provider.model_name
        return f"Dedicated: Gemini ({names.get(m, m)})"
    elif prov_key == "chatgpt":
        m = override if (override and not override.startswith("claude") and not override.startswith("gemini")) else router.openai_provider.model_name
        return f"Dedicated: ChatGPT ({names.get(m, m)})"
    elif prov_key == "ollama":
        m = override if (override and (override.startswith("llama") or override.startswith("mistral") or override.startswith("qwen"))) else router.local_provider.model_name
        return f"Dedicated: Ollama ({names.get(m, m)})"
    elif prov_key == "azure":
        m = override if (override and (override.startswith("gpt") or override.startswith("o"))) else router.azure_provider.deployment_name
        return f"Dedicated: Azure ({names.get(m, m)})"

    m = override or "Active"
    return f"Dedicated: {prov_key.capitalize()} ({names.get(m, m)})"


class MappingAppServer:
    """Manages the backend API and local server for the desktop application."""

    def __init__(self, port: int = PORT):
        self.port = port
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.model: Optional[CanonicalMappingModel] = None
        self.router = ProviderRouter(config_path=str(ROOT_DIR / "config.yaml"))
        # Start completely empty — no file or model preloaded until user selects a file and runs the pipeline
        self.current_csv_path: str = ""
        self.current_filename: str = ""
        self.current_raw_rows: List[Dict[str, Any]] = []
        self.last_classifications: Optional[Dict[str, Any]] = None
        self.last_validation_report: Optional[Dict[str, Any]] = None
        self.last_repair_attempts: List[Dict[str, Any]] = []

    def _save_uploaded_rows_to_csv(self, rows: List[Dict[str, Any]], filename: str = "uploaded_metadata.csv") -> str:
        """Persists uploaded rows to a normalized CSV file for pipeline execution."""
        import csv
        data_dir = ROOT_DIR / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        out_path = data_dir / "uploaded_metadata.csv"
        if rows:
            fieldnames: List[str] = []
            for r in rows:
                for k in r.keys():
                    if k and k not in fieldnames:
                        fieldnames.append(k)
            with open(out_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for r in rows:
                    writer.writerow({k: r.get(k, "") for k in fieldnames})
        self.current_csv_path = str(out_path)
        self.current_filename = filename or "uploaded_metadata.csv"
        self.current_raw_rows = rows
        self._reset_pipeline_state()
        return str(out_path)

    def _reset_pipeline_state(self):
        """Clears any previously generated model/results when a new file is selected."""
        self.model = None
        self.last_classifications = None
        self.last_validation_report = None
        self.last_repair_attempts = []

    def _build_file_selected_response(self, raw_rows: List[Dict[str, Any]], filename: str = "") -> Dict[str, Any]:
        """Returns lightweight file selection metadata without executing pre-check or pipeline stages."""
        system_name = (raw_rows[0].get("system_name") if raw_rows else "") or "CUSTOM_SOURCE"
        distinct_tables = list(dict.fromkeys(str(r.get("table_name", "")).strip() for r in raw_rows if str(r.get("table_name", "")).strip()))
        return {
            "success": True,
            "staged_only": True,
            "filename": filename or self.current_filename,
            "system_name": system_name,
            "table_count": len(distinct_tables),
            "row_count": len(raw_rows),
        }

    def _build_pre_check_response(self, raw_rows: List[Dict[str, Any]], filename: str = "") -> Dict[str, Any]:
        """Evaluates deterministic pre-check rules for uploaded rows (called when Run AI Pipeline executes)."""
        issues = check_upload_rows(raw_rows) if raw_rows else []
        blocking = [i for i in issues if i.severity == "Blocking"]
        weak = [i for i in issues if i.severity == "Weak"]
        flagged_indices = {i.row_index for i in issues if i.row_index is not None}
        clean_count = max(0, len(raw_rows) - len(flagged_indices))

        system_name = (raw_rows[0].get("system_name") if raw_rows else "") or "CUSTOM_SOURCE"
        distinct_tables = list(dict.fromkeys(str(r.get("table_name", "")).strip() for r in raw_rows if str(r.get("table_name", "")).strip()))

        return {
            "success": True,
            "filename": filename or self.current_filename,
            "system_name": system_name,
            "table_count": len(distinct_tables),
            "rows": raw_rows,
            "issues": [i.model_dump() for i in issues],
            "stats": {
                "total": len(raw_rows),
                "clean": clean_count,
                "weak": len(weak),
                "blocking": len(blocking)
            }
        }

    def _load_initial_model(self):
        demo_path = ROOT_DIR / "data" / "generated_model.json"
        if not demo_path.exists():
            demo_path = ROOT_DIR / "data" / "canonical_demo_model.json"
        if demo_path.exists():
            try:
                with open(demo_path, "r", encoding="utf-8") as f:
                    self.model = CanonicalMappingModel(**json.load(f))
            except Exception:
                pass

    def run_server(self):
        class CustomHandler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

            def _send_json(self, data: Any, status: int = 200):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode("utf-8"))

            def do_OPTIONS(self):
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

            def do_GET(self):
                # 1. Main Application Route
                if self.path in ("/", "/index.html", "/app"):
                    template_path = ROOT_DIR / "src" / "ui" / "templates" / "index.html"
                    if template_path.exists():
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.end_headers()
                        with open(template_path, "rb") as f:
                            self.wfile.write(f.read())
                        return
                    self.path = "/Mapping Tool Walkthrough (1).html"
                    return super().do_GET()

                if self.path in ("/walkthrough", "/walkthrough.html"):
                    self.path = "/Mapping Tool Walkthrough (1).html"
                    return super().do_GET()

                # 2. Template Download & Info
                if self.path == "/api/download_template":
                    tmpl_path = ROOT_DIR / "data" / "metadata_template.csv"
                    if tmpl_path.exists():
                        self.send_response(200)
                        self.send_header("Content-Type", "text/csv; charset=utf-8")
                        self.send_header("Content-Disposition", 'attachment; filename="metadata_template.csv"')
                        self.end_headers()
                        with open(tmpl_path, "rb") as f:
                            self.wfile.write(f.read())
                        return
                    self._send_json({"error": "Template file not found"}, 404)
                    return

                if self.path == "/api/template_info":
                    import csv
                    tmpl_path = ROOT_DIR / "data" / "metadata_template.csv"
                    columns = [
                        "system_name", "schema_name", "table_name", "column_name",
                        "data_type", "length, precision, scale", "nullable", "is_pk",
                        "fk_reference", "description", "profile"
                    ]
                    sample_rows = []
                    if tmpl_path.exists():
                        with open(tmpl_path, "r", encoding="utf-8-sig") as f:
                            reader = csv.DictReader(f)
                            for r in reader:
                                sample_rows.append(r)
                    self._send_json({
                        "columns": columns,
                        "sample_rows": sample_rows[:6],
                        "total_samples": len(sample_rows)
                    })
                    return

                # 3. Settings & Providers Status
                if self.path in ("/api/settings", "/api/providers_status"):
                    p_az = app_server.router.azure_provider
                    p_ol = app_server.router.local_provider
                    p_ge = app_server.router.gemini_provider
                    p_cl = app_server.router.anthropic_provider
                    p_oa = app_server.router.openai_provider

                    self._send_json({
                        "routing_mode": app_server.router.mode,
                        "active_model_override": app_server.router.active_model_override,
                        "active_provider_summary": get_active_summary(app_server.router),
                        "catalog": SUPPORTED_MODELS,
                        "providers": {
                            "azure": {
                                "name": "Azure OpenAI (Enterprise)",
                                "is_configured": p_az.is_configured(),
                                "endpoint": p_az.endpoint,
                                "deployment_name": p_az.deployment_name,
                                "api_version": p_az.effective_api_version,
                                "masked_key": mask_key(p_az.api_key),
                                "models": [m["id"] for m in SUPPORTED_MODELS["azure"]],
                                "tier": "High-End & Main Tasks"
                            },
                            "ollama": {
                                "name": "Ollama (Local / Private)",
                                "is_available": p_ol.is_available(),
                                "base_url": p_ol.base_url,
                                "model_name": p_ol.model_name,
                                "masked_key": mask_key(os.getenv("OLLAMA_API_KEY")),
                                "models": [m["id"] for m in SUPPORTED_MODELS["ollama"]],
                                "tier": "Basic Tasks & Fast Summaries"
                            },
                            "gemini": {
                                "name": "Google Gemini",
                                "is_configured": p_ge.is_configured(),
                                "model_name": p_ge.model_name,
                                "masked_key": mask_key(p_ge.api_key),
                                "models": [m["id"] for m in SUPPORTED_MODELS["gemini"]],
                                "tier": "Hybrid High-End Reasoning"
                            },
                            "claude": {
                                "name": "Anthropic Claude",
                                "is_configured": p_cl.is_configured(),
                                "model_name": p_cl.model_name,
                                "masked_key": mask_key(p_cl.api_key),
                                "models": [m["id"] for m in SUPPORTED_MODELS["claude"]],
                                "tier": "Deep Architecture & Reasoning"
                            },
                            "chatgpt": {
                                "name": "OpenAI ChatGPT Direct",
                                "is_configured": p_oa.is_configured(),
                                "model_name": p_oa.model_name,
                                "masked_key": mask_key(p_oa.api_key),
                                "models": [m["id"] for m in SUPPORTED_MODELS["chatgpt"]],
                                "tier": "Direct Frontier Models"
                            }
                        }
                    })
                    return

                # 4. Model & Status Inspection
                if self.path == "/api/model":
                    if app_server.model:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.end_headers()
                        self.wfile.write(app_server.model.model_dump_json().encode("utf-8"))
                    else:
                        self._send_json({"error": "No model loaded"}, 404)
                    return

                if self.path in ("/api/status", "/api/can_freeze"):
                    azure_conf = app_server.router.azure_provider.is_configured()
                    ollama_avail = app_server.router.local_provider.is_available()
                    if not app_server.model:
                        self._send_json({
                            "has_model": False,
                            "can_freeze": False,
                            "message": "No model generated yet. Select a metadata file and click Run AI Pipeline.",
                            "counts": {"proposed": 0, "needs_approval": 0, "approved": 0},
                            "is_frozen": False,
                            "version": 0,
                            "current_filename": app_server.current_filename,
                            "is_azure_configured": azure_conf,
                            "is_ollama_available": ollama_avail,
                            "routing_mode": app_server.router.mode,
                            "active_model_override": app_server.router.active_model_override,
                            "active_provider_summary": get_active_summary(app_server.router)
                        })
                        return
                    can, msg, counts = app_server.model.can_freeze()
                    self._send_json({
                        "has_model": True,
                        "can_freeze": can,
                        "message": msg,
                        "counts": counts,
                        "is_frozen": app_server.model.is_frozen,
                        "version": app_server.model.version,
                        "current_filename": app_server.current_filename,
                        "is_azure_configured": azure_conf,
                        "is_ollama_available": ollama_avail,
                        "routing_mode": app_server.router.mode,
                        "active_model_override": app_server.router.active_model_override,
                        "active_provider_summary": get_active_summary(app_server.router)
                    })
                    return

                # 5. Live ERD Generation
                if self.path.startswith("/api/erd"):
                    if not app_server.model:
                        self._send_json({"error": "No model loaded"}, 404)
                        return
                    from src.renderers import MermaidERDGenerator
                    import urllib.parse
                    parsed = urllib.parse.urlparse(self.path)
                    params = urllib.parse.parse_qs(parsed.query)
                    # Support ?fast=true or default to Claude AI Agent synthesis
                    use_agent = params.get("fast", ["false"])[0].lower() != "true"
                    erd_gen = MermaidERDGenerator(app_server.model, router=app_server.router)
                    self._send_json({
                        "gold": erd_gen.generate_gold_erd(use_agent=use_agent),
                        "silver": erd_gen.generate_silver_erd(use_agent=use_agent),
                        "bronze": erd_gen.generate_bronze_erd(use_agent=use_agent),
                        "lineage": erd_gen.generate_lineage_erd(use_agent=use_agent),
                        "agent_model": app_server.router.anthropic_provider.model_name if use_agent else "heuristic"
                    })
                    return

                if self.path == "/api/export_excel":
                    if not app_server.model:
                        self._send_json({"error": "No model loaded"}, 404)
                        return
                    from src.renderers import ExcelMappingExporter
                    wb_path = ROOT_DIR / "data" / "mapping_workbook.xlsx"
                    ExcelMappingExporter(app_server.model).export(str(wb_path))
                    self._send_json({"success": True, "path": str(wb_path)})
                    return

                if self.path in ("/api/test_provider", "/api/test_azure"):
                    self._handle_test_provider(app_server.router.mode or "tiered")
                    return

                return super().do_GET()

            def _handle_test_provider(self, target_prov: str):
                target_prov = (target_prov or app_server.router.mode or "tiered").strip().lower()
                t0 = time.time()
                try:
                    ans = ""
                    prov_name = ""
                    model_name = ""

                    if target_prov == "tiered":
                        # Test the active remote high-end provider if configured, otherwise local Ollama
                        if app_server.router.anthropic_provider.is_configured():
                            target_prov = "claude"
                        elif app_server.router.azure_provider.is_configured():
                            target_prov = "azure"
                        elif app_server.router.gemini_provider.is_configured():
                            target_prov = "gemini"
                        elif app_server.router.openai_provider.is_configured():
                            target_prov = "chatgpt"
                        else:
                            target_prov = "ollama"

                    if target_prov == "azure":
                        prov_name = "Azure OpenAI (Enterprise)"
                        model_name = app_server.router.azure_provider.deployment_name
                        ans = app_server.router.azure_provider.generate_text("Reply with 'READY - Medallion Studio Azure Connected.'")
                    elif target_prov == "ollama":
                        prov_name = "Ollama (Basic Tasks Engine)"
                        model_name = app_server.router.local_provider.model_name
                        ans = app_server.router.local_provider.generate_text("Reply with 'READY - Ollama Connected.'")
                    elif target_prov == "gemini":
                        prov_name = "Google Gemini"
                        model_name = app_server.router.gemini_provider.model_name
                        ans = app_server.router.gemini_provider.generate_text("Reply with 'READY - Gemini Connected.'")
                    elif target_prov in ("claude", "anthropic"):
                        prov_name = "Anthropic Claude"
                        model_name = app_server.router.anthropic_provider.model_name
                        ans = app_server.router.anthropic_provider.generate_text("Reply with 'READY - Claude Connected.'")
                    elif target_prov in ("chatgpt", "openai"):
                        prov_name = "OpenAI ChatGPT"
                        model_name = app_server.router.openai_provider.model_name
                        ans = app_server.router.openai_provider.generate_text("Reply with 'READY - ChatGPT Connected.'")
                    else:
                        raise ValueError(f"Unsupported provider: {target_prov}")

                    dt = time.time() - t0
                    self._send_json({
                        "success": True,
                        "provider": prov_name,
                        "model": model_name,
                        "latency_s": round(dt, 2),
                        "response": ans.strip()
                    })
                except Exception as exc:
                    dt = time.time() - t0
                    self._send_json({
                        "success": False,
                        "provider": target_prov,
                        "error": str(exc),
                        "latency_s": round(dt, 2)
                    }, 400)

            def do_POST(self):
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
                req = json.loads(body) if body else {}

                # Test Provider Endpoint
                if self.path in ("/api/test_provider", "/api/test_azure"):
                    target_prov = req.get("provider") or app_server.router.mode or "tiered"
                    self._handle_test_provider(target_prov)
                    return

                # Save Settings & API Keys
                if self.path == "/api/save_settings":
                    routing_mode = req.get("routing_mode", "").strip()
                    active_model = req.get("active_model", "").strip()
                    active_provider = req.get("active_provider", "").strip()

                    # Resolve effective routing mode
                    if routing_mode == "dedicated":
                        if active_provider in ("claude", "gemini", "azure", "chatgpt", "ollama"):
                            effective_mode = active_provider
                        elif active_model.startswith("claude"):
                            effective_mode = "claude"
                        elif active_model.startswith("gemini"):
                            effective_mode = "gemini"
                        elif active_model.startswith("llama") or active_model.startswith("mistral") or active_model.startswith("qwen"):
                            effective_mode = "ollama"
                        elif active_model.startswith("gpt") or active_model.startswith("o"):
                            effective_mode = "azure"
                        else:
                            effective_mode = "claude"
                    elif routing_mode in ("claude", "gemini", "azure", "chatgpt", "ollama"):
                        effective_mode = routing_mode
                    else:
                        effective_mode = "tiered"

                    # Azure fields
                    azure_key = req.get("azure_key", "").strip()
                    azure_endpoint = req.get("azure_endpoint", "").strip()
                    azure_deployment = req.get("azure_deployment", "").strip()
                    azure_version = req.get("azure_version", "").strip()

                    # Ollama fields
                    ollama_key = req.get("ollama_key", "").strip()
                    ollama_url = req.get("ollama_url", "").strip()
                    ollama_model = req.get("ollama_model", "").strip()

                    # Gemini fields
                    gemini_key = req.get("gemini_key", "").strip()
                    gemini_model = req.get("gemini_model", "").strip()

                    # Claude fields
                    claude_key = req.get("claude_key", "").strip()
                    claude_model = req.get("claude_model", "").strip()

                    # ChatGPT fields
                    chatgpt_key = req.get("chatgpt_key", "").strip()
                    chatgpt_model = req.get("chatgpt_model", "").strip()

                    # Update Environment Variables
                    os.environ["AI_ROUTING_MODE"] = effective_mode
                    if active_model:
                        os.environ["ACTIVE_AI_MODEL"] = active_model

                    if azure_key and not azure_key.startswith("••••"):
                        os.environ["AZURE_OPENAI_API_KEY"] = azure_key
                    if azure_endpoint:
                        os.environ["AZURE_OPENAI_ENDPOINT"] = azure_endpoint
                    if azure_deployment:
                        os.environ["AZURE_OPENAI_DEPLOYMENT_NAME"] = azure_deployment
                    if azure_version:
                        os.environ["AZURE_OPENAI_API_VERSION"] = azure_version

                    if ollama_key and not ollama_key.startswith("••••"):
                        os.environ["OLLAMA_API_KEY"] = ollama_key
                    if ollama_url:
                        os.environ["OLLAMA_BASE_URL"] = ollama_url
                    if ollama_model:
                        os.environ["OLLAMA_MODEL"] = ollama_model

                    if gemini_key and not gemini_key.startswith("••••"):
                        os.environ["GEMINI_API_KEY"] = gemini_key
                    if gemini_model:
                        os.environ["GEMINI_MODEL"] = gemini_model

                    if claude_key and not claude_key.startswith("••••"):
                        os.environ["ANTHROPIC_API_KEY"] = claude_key
                        os.environ["CLAUDE_API_KEY"] = claude_key
                    if claude_model:
                        os.environ["ANTHROPIC_MODEL"] = claude_model

                    if chatgpt_key and not chatgpt_key.startswith("••••"):
                        os.environ["OPENAI_API_KEY"] = chatgpt_key
                    if chatgpt_model:
                        os.environ["OPENAI_MODEL"] = chatgpt_model

                    # Re-write .env file cleanly
                    env_path = ROOT_DIR / ".env"
                    env_content = (
                        f"# Medallion AI Provider Configuration\n"
                        f"AI_ROUTING_MODE={os.getenv('AI_ROUTING_MODE', 'tiered')}\n"
                        f"ACTIVE_AI_MODEL={os.getenv('ACTIVE_AI_MODEL', '')}\n\n"
                        f"# Azure OpenAI Configuration (Enterprise High-End Provider)\n"
                        f"AZURE_OPENAI_API_KEY={os.getenv('AZURE_OPENAI_API_KEY', '')}\n"
                        f"AZURE_OPENAI_ENDPOINT={os.getenv('AZURE_OPENAI_ENDPOINT', '')}\n"
                        f"AZURE_OPENAI_DEPLOYMENT_NAME={os.getenv('AZURE_OPENAI_DEPLOYMENT_NAME', '')}\n"
                        f"AZURE_OPENAI_API_VERSION={os.getenv('AZURE_OPENAI_API_VERSION', '2023-05-15')}\n\n"
                        f"# Ollama Configuration (Basic Tasks Provider)\n"
                        f"OLLAMA_API_KEY={os.getenv('OLLAMA_API_KEY') or 'ollama'}\n"
                        f"OLLAMA_BASE_URL={os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434/v1')}\n"
                        f"OLLAMA_MODEL={os.getenv('OLLAMA_MODEL', 'llama3.1:8b')}\n\n"
                        f"# Google Gemini Configuration\n"
                        f"GEMINI_API_KEY={os.getenv('GEMINI_API_KEY', '')}\n"
                        f"GEMINI_MODEL={os.getenv('GEMINI_MODEL', 'gemini-4-argon')}\n\n"
                        f"# Anthropic Claude Configuration\n"
                        f"ANTHROPIC_API_KEY={os.getenv('ANTHROPIC_API_KEY', '')}\n"
                        f"CLAUDE_API_KEY={os.getenv('ANTHROPIC_API_KEY', '')}\n"
                        f"ANTHROPIC_MODEL={os.getenv('ANTHROPIC_MODEL', 'claude-sonnet-5-5')}\n\n"
                        f"# OpenAI ChatGPT Direct Configuration\n"
                        f"OPENAI_API_KEY={os.getenv('OPENAI_API_KEY', '')}\n"
                        f"OPENAI_MODEL={os.getenv('OPENAI_MODEL', 'gpt-4o')}\n\n"
                        f"# Cognee Configuration\n"
                        f"ENABLE_BACKEND_ACCESS_CONTROL=false\n"
                        f"CACHING=false\n"
                    )
                    try:
                        with open(env_path, "w", encoding="utf-8") as f:
                            f.write(env_content)
                    except Exception:
                        pass

                    # Reinitialize Router in memory
                    app_server.router = ProviderRouter(config_path=str(ROOT_DIR / "config.yaml"))
                    app_server.router.mode = effective_mode
                    if active_model:
                        app_server.router.active_model_override = active_model
                        if active_model.startswith("claude"):
                            app_server.router.anthropic_provider.model_name = active_model
                        elif active_model.startswith("gemini"):
                            app_server.router.gemini_provider.model_name = active_model
                        elif active_model.startswith("gpt") or active_model.startswith("o"):
                            app_server.router.azure_provider.deployment_name = active_model
                            app_server.router.openai_provider.model_name = active_model
                        elif active_model.startswith("llama") or active_model.startswith("mistral") or active_model.startswith("qwen"):
                            app_server.router.local_provider.model_name = active_model

                    summary_str = get_active_summary(app_server.router)
                    self._send_json({
                        "success": True,
                        "message": f"AI settings updated: {summary_str}",
                        "routing_mode": app_server.router.mode,
                        "active_model_override": app_server.router.active_model_override,
                        "active_provider_summary": summary_str
                    })
                    return

                # AI Explanation Q&A
                if self.path == "/api/explain":
                    try:
                        question = req.get("question", "")
                        context = req.get("context", {})
                        ans = app_server.router.explain(question, context)
                        self._send_json({"response": ans})
                    except Exception as exc:
                        self._send_json({"response": f"Architectural Assistant Note: {str(exc)}"})
                    return

                # Approval Actions
                if self.path == "/api/approve_table":
                    tbl = req.get("table", "")
                    count = 0
                    if app_server.model:
                        for r in app_server.model.rows:
                            if r.target_table == tbl and r.status == "proposed" and not r.individual:
                                r.status = "approved"
                                count += 1
                    self._send_json({"success": True, "table": tbl, "approved_count": count})
                    return

                if self.path == "/api/approve_row":
                    row_id = req.get("row_id")
                    col_name = req.get("target_column")
                    updated = False
                    if app_server.model:
                        for r in app_server.model.rows:
                            if r.row_id == row_id:
                                if col_name and col_name != r.target_column:
                                    r.target_column = col_name
                                    r.status = "changed"
                                else:
                                    r.status = "approved"
                                updated = True
                                break
                    self._send_json({"success": updated, "row_id": row_id})
                    return

                if self.path == "/api/reopen_row":
                    row_id = req.get("row_id")
                    reopened = False
                    if app_server.model:
                        for r in app_server.model.rows:
                            if r.row_id == row_id:
                                r.status = "needs approval"
                                app_server.model.frozen = False
                                reopened = True
                                break
                    self._send_json({"success": reopened, "row_id": row_id})
                    return

                if self.path == "/api/freeze":
                    if not app_server.model:
                        self._send_json({"success": False, "message": "No model loaded"}, 400)
                        return
                    can, msg, counts = app_server.model.can_freeze()
                    if can:
                        app_server.model.freeze()
                        from src.renderers import ExcelMappingExporter, MermaidERDGenerator
                        ExcelMappingExporter(app_server.model).export(str(ROOT_DIR / "data" / "mapping_workbook.xlsx"))
                        MermaidERDGenerator(app_server.model).export_all(str(ROOT_DIR / "data" / "erd"))
                        self._send_json({"success": True, "message": "Model frozen and artifacts exported successfully.", "counts": counts})
                    else:
                        self._send_json({"success": False, "message": msg, "counts": counts}, 400)
                    return

                if self.path in ("/api/pre_check", "/api/upload"):
                    import base64
                    dataset_type = req.get("type")
                    csv_content = req.get("csv_content")
                    file_base64 = req.get("file_base64")
                    filename = req.get("filename") or ""
                    raw_rows: List[Dict[str, Any]] = []

                    try:
                        if dataset_type == "clean":
                            p = ROOT_DIR / "data" / "sample_upload_clean.csv"
                            if p.exists():
                                raw_rows = MetadataParser.read_csv(str(p))
                                app_server.current_csv_path = str(p)
                                app_server.current_filename = "sample_upload_clean.csv"
                                app_server.current_raw_rows = raw_rows
                                app_server._reset_pipeline_state()
                        elif dataset_type == "planted":
                            p = ROOT_DIR / "data" / "sample_upload_with_errors.csv"
                            if p.exists():
                                raw_rows = MetadataParser.read_csv(str(p))
                                app_server.current_csv_path = str(p)
                                app_server.current_filename = "sample_upload_with_errors.csv"
                                app_server.current_raw_rows = raw_rows
                                app_server._reset_pipeline_state()
                        elif dataset_type == "template":
                            p = ROOT_DIR / "data" / "metadata_template.csv"
                            if p.exists():
                                raw_rows = MetadataParser.read_csv(str(p))
                                app_server.current_csv_path = str(p)
                                app_server.current_filename = "metadata_template.csv"
                                app_server.current_raw_rows = raw_rows
                                app_server._reset_pipeline_state()
                        elif file_base64:
                            b64_str = file_base64.split(",", 1)[1] if "," in file_base64 else file_base64
                            raw_bytes = base64.b64decode(b64_str)
                            if filename.lower().endswith((".xlsx", ".xls")):
                                raw_rows = MetadataParser.read_excel_bytes(raw_bytes)
                            else:
                                text_content = raw_bytes.decode("utf-8-sig", errors="replace")
                                raw_rows = MetadataParser.read_csv_content(text_content)
                            if not raw_rows:
                                self._send_json({"success": False, "error": "Uploaded file contains no valid metadata rows."}, 400)
                                return
                            app_server._save_uploaded_rows_to_csv(raw_rows, filename or "uploaded_metadata.csv")
                        elif csv_content:
                            raw_rows = MetadataParser.read_csv_content(csv_content)
                            if not raw_rows:
                                self._send_json({"success": False, "error": "Uploaded CSV contains no valid metadata rows."}, 400)
                                return
                            app_server._save_uploaded_rows_to_csv(raw_rows, filename or "uploaded_metadata.csv")
                        else:
                            raw_rows = app_server.current_raw_rows

                        if not raw_rows:
                            self._send_json({"success": False, "error": "No file selected."}, 400)
                            return

                        resp = app_server._build_file_selected_response(raw_rows, filename=app_server.current_filename)
                        self._send_json(resp)
                    except Exception as exc:
                        self._send_json({"success": False, "error": f"Failed to parse file: {str(exc)}"}, 400)
                    return

                if self.path == "/api/browse_file":
                    try:
                        chosen_path = None
                        try:
                            import webview
                            if webview.windows:
                                file_types = ("Metadata Files (*.csv;*.xlsx;*.xls)", "All files (*.*)")
                                res = webview.windows[0].create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=file_types)
                                if res and len(res) > 0:
                                    chosen_path = res[0]
                        except Exception:
                            chosen_path = None

                        if not chosen_path:
                            import tkinter as tk
                            from tkinter import filedialog
                            root = tk.Tk()
                            root.withdraw()
                            root.attributes("-topmost", True)
                            chosen_path = filedialog.askopenfilename(
                                title="Select Source Metadata File (.csv, .xlsx)",
                                filetypes=[("Metadata CSV / Excel", "*.csv *.xlsx *.xls *.tsv *.txt"), ("All Files", "*.*")]
                            )
                            root.destroy()

                        if not chosen_path:
                            self._send_json({"success": False, "cancelled": True})
                            return

                        raw_rows = MetadataParser.read_csv(chosen_path)
                        fname = Path(chosen_path).name
                        app_server._save_uploaded_rows_to_csv(raw_rows, fname)
                        resp = app_server._build_file_selected_response(raw_rows, filename=fname)
                        self._send_json(resp)
                    except Exception as exc:
                        self._send_json({"success": False, "error": str(exc)}, 400)
                    return

                if self.path == "/api/classify":
                    try:
                        from src.agent.classify_agent import ClassifyAgent
                        rows_to_use = app_server.current_raw_rows
                        if not rows_to_use and app_server.current_csv_path and Path(app_server.current_csv_path).exists():
                            rows_to_use = MetadataParser.read_csv(app_server.current_csv_path)
                        if not rows_to_use:
                            self._send_json({"success": False, "error": "Please select a metadata file and run the AI pipeline first."}, 400)
                            return
                        dataset, _ = MetadataParser.parse_rows(rows_to_use, enforce_pre_check=False)
                        cls_out = ClassifyAgent(router=app_server.router).classify(dataset)
                        app_server.last_classifications = cls_out.model_dump()
                        self._send_json({"success": True, "classifications": app_server.last_classifications})
                    except Exception as exc:
                        self._send_json({"success": False, "error": str(exc)}, 400)
                    return

                if self.path == "/api/run_pipeline":
                    try:
                        from src.pipeline import MappingPipeline
                        csv_p = req.get("csv") or app_server.current_csv_path
                        if not csv_p or not Path(csv_p).exists():
                            self._send_json({
                                "success": False,
                                "error": "No metadata file selected. Please choose a file first, then click Run AI Pipeline."
                            }, 400)
                            return

                        raw_rows = app_server.current_raw_rows or MetadataParser.read_csv(csv_p)
                        pre_check = app_server._build_pre_check_response(raw_rows, filename=app_server.current_filename)
                        if pre_check["stats"]["blocking"] > 0:
                            self._send_json({
                                "success": False,
                                "error": f"Pre-check found {pre_check['stats']['blocking']} blocking error(s). Fix them before generating the Medallion model.",
                                "pre_check": pre_check
                            }, 400)
                            return

                        needs_p = req.get("needs") or str(ROOT_DIR / "data" / "consumption_needs.csv")
                        pipeline = MappingPipeline(config_path=str(ROOT_DIR / "config.yaml"))
                        model, report, attempts = pipeline.run(csv_p, needs_p)
                        app_server.model = model
                        app_server.last_classifications = (
                            pipeline.last_classifications.model_dump()
                            if pipeline.last_classifications else None
                        )
                        app_server.last_validation_report = report.model_dump()
                        app_server.last_repair_attempts = [a.model_dump() for a in attempts]
                        try:
                            out_p = ROOT_DIR / "data" / "generated_model.json"
                            out_p.parent.mkdir(parents=True, exist_ok=True)
                            with open(out_p, "w", encoding="utf-8") as f:
                                f.write(model.model_dump_json(indent=2))
                        except Exception:
                            pass
                        self._send_json({
                            "success": True,
                            "valid": report.is_valid,
                            "tables": len(model.tables),
                            "rows": len(model.rows),
                            "attempts": len(attempts),
                            "source_file": app_server.current_filename,
                            "pre_check": pre_check,
                            "classifications": app_server.last_classifications,
                            "validation": app_server.last_validation_report,
                            "repair_attempts": app_server.last_repair_attempts
                        })
                    except Exception as exc:
                        self._send_json({"success": False, "error": str(exc)}, 400)
                    return

                super().do_POST()

            def log_message(self, format, *args):
                pass

        ThreadingHTTPServer.allow_reuse_address = True
        for candidate_port in range(self.port, self.port + 15):
            try:
                self.server = ThreadingHTTPServer(("127.0.0.1", candidate_port), CustomHandler)
                self.port = candidate_port
                break
            except OSError:
                continue
        if self.server:
            self.server.serve_forever()

    def start_background(self):
        self.thread = threading.Thread(target=self.run_server, daemon=True)
        self.thread.start()


app_server = MappingAppServer()


def launch_desktop_window():
    """Launches the desktop GUI window via pywebview or system browser."""
    import time
    import webbrowser

    app_server.start_background()
    for _ in range(20):
        if app_server.server is not None:
            break
        time.sleep(0.05)
    url = f"http://127.0.0.1:{app_server.port}/"
    print(f"Medallion Studio Server active at {url}")

    try:
        import webview
        window = webview.create_window(
            title="Medallion Data Mapping Studio - Enterprise AI Edition",
            url=url,
            width=1380,
            height=900,
            min_size=(960, 640),
            resizable=True
        )
        webview.start()
    except Exception as exc:
        print(f"pywebview GUI failed to initialize ({exc}). Launching browser at {url}...")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Server shutting down.")
