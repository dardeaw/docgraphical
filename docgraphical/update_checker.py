# -*- coding: utf-8 -*-
"""Self-update checker (opencode-style): compare local version against the
latest GitHub Release tag, then either fast-forward the source checkout
(`git pull --ff-only`) or point packaged installs at the release page.

Pure stdlib, no OS-specific code: identical behaviour on Linux / macOS /
Windows. All network I/O is best-effort with short timeouts and a 6-hour
in-memory cache; a failed check never breaks the caller.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from typing import Any, Dict, Optional, Tuple

REPO = "dardeaw/docgraphical"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
CACHE_TTL = 6 * 3600

_cache: Dict[str, Any] = {"at": 0.0, "data": None}
_lock = threading.Lock()


def _local_version() -> str:
    try:
        from . import __version__ as v
        return str(v)
    except Exception:
        return "0.0.0"


def parse_ver(s: str) -> Tuple[int, ...]:
    """'v3.2.0' / '3.2.0-rc1' -> (3, 2, 0). Non-numeric suffixes ignored."""
    s = (s or "").strip().lstrip("vV")
    parts = []
    for piece in s.split("."):
        m = re.match(r"(\d+)", piece)
        parts.append(int(m.group(1)) if m else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _fetch_latest(timeout: int = 10) -> Optional[Dict[str, Any]]:
    req = urllib.request.Request(
        API_LATEST,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "docgraphical-update-check",
        },
    )
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status != 200:
                return None
            return json.load(r)
    except Exception:
        return None


def check(force: bool = False) -> Dict[str, Any]:
    """Return {current, latest, has_update, release_url, notes, error}."""
    current = _local_version()
    now = time.time()
    with _lock:
        if not force and _cache["data"] and (now - _cache["at"]) < CACHE_TTL:
            d = dict(_cache["data"])
            d["cached"] = True
            return d
    rel = _fetch_latest()
    if not rel:
        return {"current": current, "latest": None, "has_update": False,
                "release_url": None, "notes": "", "error": "check-failed",
                "cached": False}
    latest = (rel.get("tag_name") or "").strip()
    has_update = parse_ver(latest) > parse_ver(current)
    data = {
        "current": current,
        "latest": latest or None,
        "has_update": has_update,
        "release_url": rel.get("html_url"),
        "notes": (rel.get("body") or "")[:2000],
        "published_at": rel.get("published_at"),
        "error": None,
        "cached": False,
    }
    with _lock:
        _cache["at"] = now
        _cache["data"] = dict(data)
    return data


def _repo_root() -> Optional[str]:
    here = os.path.abspath(os.path.dirname(__file__))
    root = os.path.abspath(os.path.join(here, os.pardir))
    if os.path.isdir(os.path.join(root, ".git")):
        return root
    return None


def _git(root: str, *args: str, timeout: int = 60) -> Tuple[int, str]:
    try:
        r = subprocess.run(
            ["git", "-C", root, *args],
            capture_output=True, timeout=timeout,
        )
        out = (r.stdout or b"").decode("utf-8", errors="replace")
        err = (r.stderr or b"").decode("utf-8", errors="replace")
        return r.returncode, (out + err).strip()[:2000]
    except FileNotFoundError:
        return 127, "git not found"
    except Exception as e:
        return 1, str(e)[:500]


def perform_update() -> Dict[str, Any]:
    """Source checkout: `git pull --ff-only` iff the tree is clean.

    Refuses on dirty trees (never clobbers user changes) and on packaged
    installs (no .git) where it returns the manual download URL instead.
    Works identically on Linux / macOS / Windows.
    """
    current = _local_version()
    root = _repo_root()
    if not root:
        info = check()
        return {"ok": False, "updated": False, "current": current,
                "manual_url": info.get("release_url"),
                "error": "not a source checkout; download the installer from the release page"}
    rc, status = _git(root, "status", "--porcelain")
    if rc != 0:
        return {"ok": False, "updated": False, "current": current,
                "error": "git status failed: " + status}
    if status.strip():
        dirty = status.strip().splitlines()
        return {"ok": False, "updated": False, "current": current,
                "error": "working tree has %d uncommitted change(s); commit or stash first: %s"
                         % (len(dirty), ", ".join(dirty[:5]))}
    rc, out = _git(root, "pull", "--ff-only", timeout=180)
    if rc != 0:
        return {"ok": False, "updated": False, "current": current,
                "error": "git pull failed: " + out}
    with _lock:
        _cache["at"] = 0.0
        _cache["data"] = None
    info = check(force=True)
    return {"ok": True, "updated": True, "current": current,
            "latest": info.get("latest"),
            "restart_required": True,
            "log": out[-1500:]}
