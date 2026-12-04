"""
Helper script to upload/update the locally built Windows EXE (and portable ZIP)
to the GitHub Releases page for Git229KEV/Medallion-data-mapping-tool.

Usage:
    set GITHUB_TOKEN=<personal_access_token_with_repo_scope>
    python scripts/publish_release.py --tag latest
"""

import argparse
import json
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

OWNER = "Git229KEV"
REPO = "Medallion-data-mapping-tool"
API_BASE = f"https://api.github.com/repos/{OWNER}/{REPO}"
UPLOAD_BASE = f"https://uploads.github.com/repos/{OWNER}/{REPO}"


def gh_request(url: str, token: str, method: str = "GET", data: bytes = None, content_type: str = "application/json"):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "Medallion-Release-Publisher",
    }
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req) as resp:
        raw = resp.read()
        return json.loads(raw.decode("utf-8")) if raw else {}


def ensure_release(token: str, tag: str, name: str, notes: str) -> dict:
    try:
        return gh_request(f"{API_BASE}/releases/tags/{urllib.parse.quote(tag)}", token)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        payload = json.dumps({
            "tag_name": tag,
            "name": name,
            "body": notes,
            "draft": False,
            "prerelease": False,
        }).encode("utf-8")
        return gh_request(f"{API_BASE}/releases", token, method="POST", data=payload)


def upload_asset(token: str, release: dict, file_path: Path):
    asset_name = file_path.name
    # Delete existing asset with the same name so it gets cleanly replaced
    for asset in release.get("assets", []):
        if asset.get("name") == asset_name:
            print(f"Removing previous release asset: {asset_name}")
            gh_request(f"{API_BASE}/releases/assets/{asset['id']}", token, method="DELETE")

    upload_url = f"{UPLOAD_BASE}/releases/{release['id']}/assets?name={urllib.parse.quote(asset_name)}"
    print(f"Uploading {asset_name} ({file_path.stat().st_size / (1024*1024):.2f} MB)...")
    with open(file_path, "rb") as f:
        data = f.read()
    res = gh_request(upload_url, token, method="POST", data=data, content_type="application/octet-stream")
    print(f"Uploaded successfully: {res.get('browser_download_url')}")


def build_clean_portable_zip(dist_dir: Path, out_zip: Path):
    """Zips dist/MedallionDataMappingTool while excluding any local .env or log files."""
    excluded_names = {".env", ".env.local", "agent_calls.log"}
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in dist_dir.rglob("*"):
            if file_path.is_file():
                if file_path.name in excluded_names or file_path.suffix == ".log":
                    continue
                arcname = file_path.relative_to(dist_dir)
                zf.write(file_path, arcname)


def main():
    parser = argparse.ArgumentParser(description="Publish MedallionDataMappingTool EXE to GitHub Releases")
    parser.add_argument("--tag", default="latest", help="Release tag name (default: latest)")
    parser.add_argument("--name", default="Medallion Data Mapping Studio (Latest Build)", help="Release display title")
    parser.add_argument("--exe", default="dist/MedallionDataMappingTool/MedallionDataMappingTool.exe", help="Path to built EXE")
    parser.add_argument("--dist-dir", default="dist/MedallionDataMappingTool", help="Path to PyInstaller dist folder")
    args = parser.parse_args()

    token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if not token:
        raise SystemExit("Error: Set GITHUB_TOKEN (with repo write permission) before running this script.")

    exe_path = Path(args.exe)
    dist_dir = Path(args.dist_dir)
    if not exe_path.exists():
        raise SystemExit(f"Error: Executable not found at {exe_path}. Build it first with PyInstaller.")

    notes = (
        "Windows Desktop Build of **Medallion Data Mapping Studio**.\n\n"
        "- `MedallionDataMappingTool-Windows-Portable.zip`: Extract and run `MedallionDataMappingTool.exe`.\n"
        "- `MedallionDataMappingTool.exe`: Executable binary."
    )
    release = ensure_release(token, args.tag, args.name, notes)

    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = Path(tmpdir) / "MedallionDataMappingTool-Windows-Portable.zip"
        if dist_dir.is_dir():
            print("Creating sanitized portable ZIP (excluding .env and logs)...")
            build_clean_portable_zip(dist_dir, zip_path)
            upload_asset(token, release, zip_path)
        upload_asset(token, release, exe_path)

    print(f"Release updated: {release.get('html_url')}")


if __name__ == "__main__":
    main()
