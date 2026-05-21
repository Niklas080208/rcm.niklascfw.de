#!/usr/bin/env python3
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


REPO_ROOT = Path(__file__).resolve().parent.parent
PAYLOADS_DIR = REPO_ROOT / "payloads"
MANIFEST_PATH = PAYLOADS_DIR / "manifest.json"

HEKATE_API = "https://api.github.com/repos/CTCaer/hekate/releases/latest"
FUSEE_API = "https://api.github.com/repos/Atmosphere-NX/Atmosphere/releases/latest"
HEKATE_ASSET_PATTERN = re.compile(r"^hekate_ctcaer_([\d.]+)\.bin$")
GITHUB_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "payload-updater",
    "X-GitHub-Api-Version": "2022-11-28",
}


def fetch_json(url: str) -> dict:
    request = Request(url, headers=GITHUB_HEADERS)
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def download_binary(url: str) -> bytes:
    request = Request(
        url,
        headers={"Accept": "application/octet-stream", "User-Agent": "payload-updater"},
    )
    with urlopen(request, timeout=60) as response:
        return response.read()


def load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def save_manifest(manifest: dict) -> None:
    manifest["lastUpdated"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def parse_version(tag_name: str) -> str:
    return tag_name.removeprefix("v")


def trim_old_versions(entry: dict, payload_type: str, max_versions: int) -> None:
    if len(entry["versions"]) <= max_versions:
        return
    removed = entry["versions"][max_versions:]
    entry["versions"] = entry["versions"][:max_versions]
    for old in removed:
        old_path = PAYLOADS_DIR / payload_type / old["file"]
        if old_path.exists():
            old_path.unlink()
            print(f"Removed old version: {old['file']}")


def update_hekate(manifest: dict) -> bool:
    release = fetch_json(HEKATE_API)
    version = parse_version(release.get("tag_name", ""))
    if manifest["hekate"]["latest"] == version:
        print(f"Hekate is up to date (v{version})")
        return False

    asset = None
    for candidate in release.get("assets", []):
        name = candidate.get("name", "")
        if HEKATE_ASSET_PATTERN.match(name) and "ram8GB" not in name:
            asset = candidate
            break
    if not asset:
        raise RuntimeError("Could not find Hekate payload binary in release assets")

    file_name = f"hekate_ctcaer_{version}.bin"
    dest_path = PAYLOADS_DIR / "hekate" / file_name
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(download_binary(asset["browser_download_url"]))

    manifest["hekate"]["versions"].insert(
        0,
        {
            "version": version,
            "file": file_name,
            "date": release["published_at"].split("T")[0],
            "url": release["html_url"],
        },
    )
    manifest["hekate"]["latest"] = version
    trim_old_versions(manifest["hekate"], "hekate", manifest["maxVersionsToKeep"])
    print(f"Hekate updated to v{version}")
    return True


def update_fusee(manifest: dict) -> bool:
    release = fetch_json(FUSEE_API)
    version = parse_version(release.get("tag_name", ""))
    if manifest["fusee"]["latest"] == version:
        print(f"Fusee is up to date (v{version})")
        return False

    asset = next((a for a in release.get("assets", []) if a.get("name") == "fusee.bin"), None)
    if not asset:
        raise RuntimeError("Could not find fusee.bin in release assets")

    file_name = f"fusee_{version}.bin"
    dest_path = PAYLOADS_DIR / "fusee" / file_name
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(download_binary(asset["browser_download_url"]))

    manifest["fusee"]["versions"].insert(
        0,
        {
            "version": version,
            "file": file_name,
            "date": release["published_at"].split("T")[0],
            "url": release["html_url"],
        },
    )
    manifest["fusee"]["latest"] = version
    trim_old_versions(manifest["fusee"], "fusee", manifest["maxVersionsToKeep"])
    print(f"Fusee updated to v{version}")
    return True


def main() -> int:
    if not MANIFEST_PATH.exists():
        raise RuntimeError(f"Manifest not found at {MANIFEST_PATH}")

    manifest = load_manifest()
    updated = update_hekate(manifest) or update_fusee(manifest)
    if updated:
        save_manifest(manifest)
        print("Manifest updated successfully.")
    else:
        print("No updates available.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HTTPError, URLError, TimeoutError, RuntimeError, KeyError) as exc:
        print(f"Payload update failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
