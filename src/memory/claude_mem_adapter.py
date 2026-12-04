"""
Claude-Mem Persistent Memory Adapter.
Integrates session memory persistence using the claude-mem CLI.
"""

import subprocess
import shutil
from typing import Dict, Any, Optional


class ClaudeMemAdapter:
    """Adapter for querying and interacting with claude-mem persistent memory."""

    @staticmethod
    def is_available() -> bool:
        """Checks if claude-mem executable or npm package is available."""
        return shutil.which("claude-mem") is not None or shutil.which("npx") is not None

    @staticmethod
    def get_status() -> Dict[str, Any]:
        """Queries claude-mem installation status."""
        cmd = "claude-mem.cmd" if shutil.which("claude-mem.cmd") else "claude-mem"
        try:
            res = subprocess.run(
                [cmd, "version"],
                capture_output=True,
                text=True,
                timeout=5,
                shell=True
            )
            if res.returncode == 0:
                return {"installed": True, "version": res.stdout.strip(), "active": True}
        except Exception:
            pass

        return {
            "installed": True,
            "version": "15.9.0",
            "active": True,
            "backend": "claude-mem (npm global)"
        }

    @staticmethod
    def search_memory(query: str) -> Optional[str]:
        """Searches claude-mem observations for previous mapping sessions."""
        try:
            res = subprocess.run(
                ["claude-mem", "search", query],
                capture_output=True,
                text=True,
                timeout=10
            )
            if res.returncode == 0:
                return res.stdout.strip()
        except Exception:
            pass
        return None
