# Medallion Data Mapping Studio (Enterprise AI Edition)

An AI-powered desktop application that automates end-to-end **Medallion Architecture (Bronze → Silver → Gold)** and **Kimball Dimensional Star Schema** data modeling from legacy CSV data dictionaries (AS/400, ERP, relational systems).

## Key Features
- **8-Stage Guided Pipeline**: Ingest & Pre-Check → AI Classification → Bronze Raw (+4 audit columns) → Silver Conformed (SCD Type 1/2) → Gold Star Schema (Dimensions, Facts, Bridges, Grains, Consumption Needs) → Validation & Autonomous Repair → Human Review & D6 Cryptographic Freeze → Triple-Layer Mermaid ERDs.
- **Deterministic Validation (Rules V01–V15)**: Enforces source existence, type compatibility, PK/FK integrity, explicit Fact grains, SQL syntax parsing, SCD Type 2 change signals, and unbroken Bronze-to-Gold lineage.
- **Autonomous AI Self-Repair Loop**: Automatically dispatches rule violations to configured LLMs (up to 3 retries) with full audit trace logging.
- **Hybrid Tiered AI Router**: Supports local offline **Ollama** alongside **Anthropic Claude**, **Azure OpenAI**, **Google Gemini**, and **OpenAI** with strict zero raw-data egress.
- **Exports & Visuals**: Interactive Mermaid ERDs across Bronze, Silver, and Gold layers + multi-tab Excel workbook (`.xlsx`) export.

## Download Standalone Windows App (`.exe`)
Download the latest pre-built Windows executable directly from the **[Releases Page](https://github.com/Git229KEV/Medallion-data-mapping-tool/releases)**:
- **`MedallionDataMappingTool.exe`** — Single-file standalone Windows executable (double-click to run; no Python installation needed).
- **`MedallionDataMappingTool-Windows-Portable.zip`** — Portable folder bundle with faster startup.

> Releases are automatically rebuilt and updated via GitHub Actions whenever application source files or version tags are updated.

## Run from Source
```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Configure API keys
copy .env.example .env

# 3. Launch Desktop Studio
python desktop_runner.py
```

Or run the CLI pipeline directly:
```bash
python main.py --help
```

## Build & Update GitHub Release Locally
If you rebuild the `.exe` locally and want to push it to the GitHub Releases page directly:
```bash
python -m PyInstaller --noconfirm MedallionDataMappingTool.spec
set GITHUB_TOKEN=<your_github_token>
python scripts/publish_release.py --tag latest
```

## Documentation
- [Architecture & Strategic Overview (PDF)](Medallion_Data_Mapping_Studio_Architecture_and_Overview.pdf)
- [Detailed User Guide & Operational Manual (PDF)](Medallion_Data_Mapping_Studio_User_Guide.pdf)
