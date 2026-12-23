"""Looks for a newer version on the project's own GitHub releases. Silent until the project has a public address (REPOSITORY)."""
import hashlib
import re
from pathlib import Path

import requests

from . import REPOSITORY, VERSION
from .tv import TVError

SETUP = "Region-Changer-for-LG-TVs-Setup.exe"


def number(text):
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(text))
    return tuple(map(int, found.groups())) if found else None


def newer():
    """{'version', 'address', 'digest'} of a newer release, or None. A release without the exact file and its checksum is not offered."""
    if not REPOSITORY:
        return None
    try:
        reply = requests.get(f"https://api.github.com/repos/{REPOSITORY}/releases/latest", timeout=10, headers={"Accept": "application/vnd.github+json"})
        reply.raise_for_status()
        release = reply.json()
        asset, = [a for a in release["assets"] if a["name"] == SETUP]
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset["digest"])[1]
        address = asset["browser_download_url"]
        if not (number(release["tag_name"]) or ()) > number(VERSION) or not address.startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
            return None
        return {"version": release["tag_name"].lstrip("v"), "address": address, "digest": digest}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


def fetch(found, folder):
    path, seen = Path(folder) / SETUP, hashlib.sha256()
    try:
        with requests.get(found["address"], stream=True, timeout=30) as reply, open(path, "wb") as file:
            reply.raise_for_status()
            for block in reply.iter_content(1 << 18):
                file.write(block)
                seen.update(block)
    except (requests.RequestException, OSError) as exc:
        raise TVError("update_failed", exc) from exc
    if seen.hexdigest() != found["digest"]:
        path.unlink(missing_ok=True)
        raise TVError("update_failed", "wrong checksum")
    return path
