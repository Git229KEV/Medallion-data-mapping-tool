"""
Standalone Native Desktop Runner Entry Point for PyInstaller build.
Launches the modern Shadcn UI desktop window via pywebview / browser.
Supports Local Ollama (default) and approved enterprise Azure OpenAI.
"""

import os
import sys
from pathlib import Path

# Load .env if present (search working dir, executable dir, and bundle dir)
_env_candidates = [
    Path.cwd() / ".env",
    Path(__file__).resolve().parent / ".env",
]
if getattr(sys, "frozen", False):
    _exe_dir = Path(sys.executable).resolve().parent
    _env_candidates.insert(0, _exe_dir / ".env")
    _env_candidates.append(_exe_dir.parent.parent / ".env")

for _env_file in _env_candidates:
    if _env_file.exists():
        try:
            with open(_env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        k_clean, v_clean = k.strip(), v.strip()
                        if k_clean and v_clean and not os.environ.get(k_clean):
                            os.environ[k_clean] = v_clean
        except Exception:
            pass

# Ensure OLLAMA_API_KEY and OPENAI_API_KEY are never unset or empty strings in environment
if not (os.environ.get("OLLAMA_API_KEY") or "").strip():
    os.environ["OLLAMA_API_KEY"] = "ollama"
if not (os.environ.get("OPENAI_API_KEY") or "").strip():
    os.environ["OPENAI_API_KEY"] = "ollama"

from src.ui.app import launch_desktop_window

if __name__ == "__main__":
    launch_desktop_window()
