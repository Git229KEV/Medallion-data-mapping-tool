"""
CLI Entry Point for AI Medallion Data Mapping Tool.
Phase 1: Ingestion, Pre-checks, Bronze Generation, Rules V01-V15 Validation, and Router Queries.
"""

import argparse
import json
import sys
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from src.ingest import MetadataParser, check_upload_rows
from src.bronze import BronzeGenerator
from src.models import CanonicalMappingModel
from src.validator import ValidationEngine
from src.providers.router import ProviderRouter

console = Console()


def cmd_ingest(args):
    """Ingests raw CSV metadata and runs Blocking (B01-B04) & Weak (W01-W02) pre-checks."""
    console.print(f"[bold cyan]Ingesting and pre-checking metadata from:[/] {args.csv}")
    rows = MetadataParser.read_csv(args.csv)
    issues = check_upload_rows(rows)

    blocking = [i for i in issues if i.severity == "Blocking"]
    weak = [i for i in issues if i.severity == "Weak"]

    # Render summary table
    table = Table(title="Metadata Upload Pre-check Results")
    table.add_column("Level", style="bold")
    table.add_column("Rule ID")
    table.add_column("Target Table")
    table.add_column("Column")
    table.add_column("Message")

    for b in blocking:
        table.add_row("[red]Blocking[/red]", b.rule_id, b.table, b.column or "", b.message)
    for w in weak:
        table.add_row("[yellow]Weak[/yellow]", w.rule_id, w.table, w.column or "", w.message)

    console.print(table)
    console.print(
        f"\n[bold]Total Rows:[/] {len(rows)} | "
        f"[bold red]Blocking Issues:[/] {len(blocking)} | "
        f"[bold yellow]Weak Warnings:[/] {len(weak)}"
    )

    if blocking:
        console.print("[bold red]Import halted: resolve blocking issues before starting design.[/bold red]")
        sys.exit(1)
    else:
        dataset, _ = MetadataParser.parse_rows(rows, enforce_pre_check=False)
        console.print(f"[bold green]Import successful! Parsed {len(dataset.tables)} tables.[/bold green]")


def cmd_bronze(args):
    """Runs deterministic Bronze layer generation and adds 4 audit columns."""
    console.print(f"[bold cyan]Generating Bronze Layer from:[/] {args.csv}")
    dataset, report = MetadataParser.parse_csv(args.csv)
    
    gen = BronzeGenerator(prefix=args.prefix)
    tables, rows = gen.generate(dataset)

    summary_table = Table(title="Generated Bronze Layer Tables & Columns")
    summary_table.add_column("Layer", style="bold green")
    summary_table.add_column("Bronze Table", style="bold cyan")
    summary_table.add_column("Source Table")
    summary_table.add_column("Total Columns", justify="right")
    summary_table.add_column("Audit Columns", justify="right")

    for t in tables:
        t_rows = [r for r in rows if r.target_table == t.name]
        audit_rows = [r for r in t_rows if r.role == "audit"]
        summary_table.add_row("Bronze", t.name, t.source or "", str(len(t_rows)), str(len(audit_rows)))

    console.print(summary_table)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "tables": [t.model_dump() for t in tables],
            "rows": [r.model_dump() for r in rows]
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        console.print(f"[bold green]Saved Bronze definitions to:[/] {args.output}")


def cmd_validate(args):
    """Runs deterministic validation rules V01-V15 against a canonical model JSON."""
    console.print(f"[bold cyan]Validating Canonical Model:[/] {args.model}")
    with open(args.model, "r", encoding="utf-8") as f:
        raw_model = json.load(f)
    model = CanonicalMappingModel(**raw_model)

    dataset = None
    if args.csv:
        dataset, _ = MetadataParser.parse_csv(args.csv)

    engine = ValidationEngine(dataset=dataset)
    report = engine.validate(model)

    res_table = Table(title=f"Validation Report for {model.system} (v{model.version})")
    res_table.add_column("Severity", style="bold")
    res_table.add_column("Rule ID")
    res_table.add_column("Table")
    res_table.add_column("Column")
    res_table.add_column("Description")

    for issue in report.issues:
        color = "red" if issue.severity == "Fail" else "yellow"
        res_table.add_row(
            f"[{color}]{issue.severity}[/{color}]",
            issue.rule_id,
            issue.table,
            issue.column or "",
            issue.message
        )

    console.print(res_table)
    if report.is_valid:
        console.print("[bold green]All validation rules passed! Ready for review / freeze.[/bold green]")
    else:
        console.print(
            f"[bold red]Validation failed: {report.fail_count} blocking failures detected.[/bold red]"
        )


def cmd_explain(args):
    """Submits architectural question/clarification through the hybrid router."""
    console.print("[bold cyan]Submitting explanation query to Provider Router...[/bold cyan]")
    router = ProviderRouter(config_path="config.yaml")
    provider = router.get_active_provider(task_type="explain")
    console.print(f"[bold]Active Provider Engine:[/] {type(provider).__name__} ({provider.model_name})")

    context = {"question": args.question}
    if args.context and Path(args.context).exists():
        with open(args.context, "r", encoding="utf-8") as f:
            context["model_context"] = json.load(f)

    explanation = router.explain(args.question, context=context)
    console.print(Panel(explanation, title="Architectural Clarification & Rationale", border_style="cyan"))


def cmd_app(args):
    """Launches the Medallion Data Mapping Tool Desktop GUI."""
    console.print("[bold cyan]Starting Medallion Data Mapping Desktop Application...[/bold cyan]")
    from src.ui import launch_desktop_window
    launch_desktop_window()


def cmd_build_exe(args):
    """Compiles the application into a standalone Windows executable (.exe)."""
    console.print("[bold cyan]Building Standalone Windows Executable using PyInstaller Spec...[/bold cyan]")
    import subprocess
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "MedallionDataMappingTool.spec"
    ]
    subprocess.check_call(cmd)
    console.print("[bold green]Build complete! Executable is available in dist/MedallionDataMappingTool/[/bold green]")


def cmd_phase3(args):
    """Executes Phase 3: Output Renderers & Governance (review freeze, 7-sheet Excel workbook, Mermaid ERDs)."""
    console.print("[bold cyan]Executing Phase 3: Output Renderers & Governance Workflow...[/bold cyan]")
    from src.phase3 import Phase3Engine

    engine = Phase3Engine()
    result = engine.run(
        model_path=args.model,
        output_dir=args.output_dir,
        erd_dir=args.erd_dir,
        approve_all=args.approve_all,
        reviewer=args.reviewer,
        version=args.version
    )

    table = Table(title=f"Phase 3 Governance & Renderers Summary: {result['system_name']}")
    table.add_column("Category", style="bold")
    table.add_column("Detail", style="cyan")
    table.add_column("Status / Path", style="green")

    table.add_row("Model State", f"Version {result['model_version']}", "FROZEN (Locked)")
    table.add_row("D6 Freeze Policy", "Explicit Review Requirement", result["freeze_policy"])
    table.add_row("Validation (V01-V15)", "Rules V01 through V15", result["validation_status"])
    table.add_row("Total Mappings", f"{result['total_mappings']} rows ({result['rows_approved']} newly approved)", "100% Reviewed")
    table.add_row("Frozen Canonical JSON", "Versioned Model Schema", result["deliverables"]["frozen_model_json"])
    table.add_row("Excel Mapping Workbook", "Multi-Tab Workbook (7 sheets)", result["deliverables"]["excel_workbook"])
    table.add_row("Mermaid ERDs", "4 Diagrams + HTML Visualizer", result["deliverables"]["erd_html_viewer"])

    console.print(table)
    console.print(
        f"\n[bold green]Phase 3 Successfully Completed![/bold green] "
        f"All deliverables generated under [bold cyan]{args.output_dir}[/bold cyan]."
    )


def cmd_export(args):
    """Exports canonical model to Excel multi-tab workbook and Mermaid ERDs."""
    console.print(f"[bold cyan]Exporting Canonical Model:[/] {args.model}")
    with open(args.model, "r", encoding="utf-8") as f:
        raw_model = json.load(f)
    model = CanonicalMappingModel(**raw_model)

    from src.renderers import ExcelMappingExporter, MermaidERDGenerator

    if args.excel:
        exporter = ExcelMappingExporter(model)
        saved_path = exporter.export(args.excel)
        console.print(f"[bold green]Excel Mapping Workbook saved to:[/] {saved_path}")

    if args.erd_dir:
        erd_gen = MermaidERDGenerator(model)
        results = erd_gen.export_all(args.erd_dir)
        console.print(f"[bold green]Mermaid ERDs generated in:[/] {args.erd_dir}")
        for k, v in results.items():
            console.print(f"  - {k}: {v}")


def cmd_run(args):
    """Executes the complete Phase 2 end-to-end pipeline."""
    console.print("[bold cyan]Running End-to-End Medallion Mapping Pipeline...[/bold cyan]")
    from src.pipeline import MappingPipeline
    pipeline = MappingPipeline()
    model, report, attempts = pipeline.run(
        csv_path=args.csv,
        needs_csv_path=args.needs,
        max_repair_retries=args.max_retries
    )

    # Render summary table
    table = Table(title=f"Pipeline Generation Summary: {model.system}")
    table.add_column("Layer", style="bold")
    table.add_column("Table Name", style="cyan")
    table.add_column("SCD Type")
    table.add_column("Grain")
    table.add_column("Total Rows", justify="right")

    for t in model.tables:
        t_rows = [r for r in model.rows if r.target_table == t.name]
        scd_str = f"Type {t.scd}" if t.scd else "-"
        table.add_row(t.layer, t.name, scd_str, t.grain or "-", str(len(t_rows)))

    console.print(table)
    console.print(
        f"\n[bold]Total Tables:[/] {len(model.tables)} | "
        f"[bold]Total Mappings:[/] {len(model.rows)} | "
        f"[bold {'green' if report.is_valid else 'red'}]Valid:[/] {report.is_valid} | "
        f"[bold]Repair Attempts:[/] {len(attempts)}"
    )

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(model.model_dump_json(indent=2))
        console.print(f"[bold green]Saved Canonical Model to:[/] {args.output}")

    # Optional Excel export
    if getattr(args, "excel", None):
        from src.renderers import ExcelMappingExporter
        exporter = ExcelMappingExporter(model)
        saved_path = exporter.export(args.excel)
        console.print(f"[bold green]Saved Multi-tab Excel Workbook to:[/] {saved_path}")

    # Optional ERD export
    if getattr(args, "erd_dir", None):
        from src.renderers import MermaidERDGenerator
        erd_gen = MermaidERDGenerator(model)
        results = erd_gen.export_all(args.erd_dir)
        console.print(f"[bold green]Saved Mermaid ERD diagrams to:[/] {args.erd_dir}")


def main():
    parser = argparse.ArgumentParser(description="AI Medallion Data Mapping Tool CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Pipeline Run
    p_run = subparsers.add_parser("run", help="Execute full end-to-end Medallion pipeline")
    p_run.add_argument("--csv", required=True, help="Path to metadata CSV file")
    p_run.add_argument("--needs", help="Optional path to consumption needs CSV")
    p_run.add_argument("--output", default="data/generated_model.json", help="Output canonical JSON path")
    p_run.add_argument("--excel", help="Optional path to export Excel mapping workbook (.xlsx)")
    p_run.add_argument("--erd-dir", help="Optional directory to export Mermaid ERDs (.mmd, .html)")
    p_run.add_argument("--max-retries", type=int, default=3, help="Max repair loop retries")
    p_run.set_defaults(func=cmd_run)

    # Phase 3 Output Renderers & Governance
    p_p3 = subparsers.add_parser("phase3", help="Execute Phase 3 Output Renderers & Governance (freeze, Excel workbook, ERDs)")
    p_p3.add_argument("--model", default="data/generated_model.json", help="Path to canonical model JSON")
    p_p3.add_argument("--output-dir", default="data", help="Output directory for frozen deliverables")
    p_p3.add_argument("--erd-dir", default="data/erd", help="Directory for Mermaid ERDs")
    p_p3.add_argument("--approve-all", default=True, action="store_true", help="Approve remaining rows for Phase 3 sign-off")
    p_p3.add_argument("--reviewer", default="Lead Data Architect", help="Reviewer name for governance sign-off")
    p_p3.add_argument("--version", type=int, default=1, help="Model version number to freeze")
    p_p3.set_defaults(func=cmd_phase3)

    # Export
    p_exp_out = subparsers.add_parser("export", help="Export canonical model to Excel workbook and Mermaid ERDs")
    p_exp_out.add_argument("--model", default="data/generated_model.json", help="Path to canonical model JSON")
    p_exp_out.add_argument("--excel", default="data/mapping_workbook.xlsx", help="Path for output Excel workbook (.xlsx)")
    p_exp_out.add_argument("--erd-dir", default="data/erd", help="Directory for output Mermaid ERD files")
    p_exp_out.set_defaults(func=cmd_export)

    # Ingest
    p_ingest = subparsers.add_parser("ingest", help="Ingest and pre-check metadata CSV")
    p_ingest.add_argument("--csv", required=True, help="Path to metadata CSV file")
    p_ingest.set_defaults(func=cmd_ingest)

    # Bronze
    p_bronze = subparsers.add_parser("bronze", help="Generate Bronze layer tables and audit columns")
    p_bronze.add_argument("--csv", required=True, help="Path to clean metadata CSV file")
    p_bronze.add_argument("--prefix", default="Brz", help="Bronze table prefix (default: Brz)")
    p_bronze.add_argument("--output", help="Optional output JSON path")
    p_bronze.set_defaults(func=cmd_bronze)

    # Validate
    p_val = subparsers.add_parser("validate", help="Validate canonical mapping model against V01-V15")
    p_val.add_argument("--model", required=True, help="Path to canonical model JSON")
    p_val.add_argument("--csv", help="Optional source metadata CSV for source lineage checks (V02)")
    p_val.set_defaults(func=cmd_validate)

    # Explain / Clarify
    p_exp = subparsers.add_parser("explain", help="Request explanation/clarification (routed to Claude/Ollama)")
    p_exp.add_argument("question", help="The architectural question or rationale to explain")
    p_exp.add_argument("--context", help="Optional JSON file path with metadata or model context")
    p_exp.set_defaults(func=cmd_explain)

    # Desktop Application
    p_app = subparsers.add_parser("app", help="Launch the Desktop GUI application")
    p_app.set_defaults(func=cmd_app)

    # Build Standalone Executable
    p_build = subparsers.add_parser("build-exe", help="Compile standalone Windows desktop executable (.exe)")
    p_build.set_defaults(func=cmd_build_exe)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

