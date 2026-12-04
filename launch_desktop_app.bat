@echo off
title Medallion Studio Desktop Application
echo Starting Medallion Studio Desktop Application...

if not defined OLLAMA_API_KEY set OLLAMA_API_KEY=ollama
if not defined OPENAI_API_KEY set OPENAI_API_KEY=ollama

if exist "dist\MedallionDataMappingTool\MedallionDataMappingTool.exe" (
    start "" "dist\MedallionDataMappingTool\MedallionDataMappingTool.exe"
) else (
    python desktop_runner.py
)

