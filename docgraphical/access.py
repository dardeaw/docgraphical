"""Workspace-scoped access control for MCP tools and catalog APIs.

Physical isolation model
------------------------
* One discovery surface (``build_catalog``) may cross workspaces; it only
  exposes coordinates (workspace id, repo name/path, counts), never content.
* Every content call must carry a target. ``resolve_repo`` validates the
  repo belongs to the requested workspace; ``ensure_within_repo`` validates
  the file lies under that repo root (realpath, symlink-safe).
* When a workspace is locked (env ``DOCGRAPHICAL_ACTIVE_WORKSPACE`` or the
  per-server default), callers may omit it; when nothing is locked they must
  state it explicitly.
* Errors are actionable: they list the valid candidates so an agent can
  self-correct without human help.

Pure stdlib; identical behaviour on Linux / macOS / Windows.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional


class AccessError(Exception):
    """Raised when a target is missing, unknown, or outside the allowed scope.

    ``candidates`` carries the valid options so callers can render a
    self-correcting hint."""

    def __init__(self, message: str, candidates: Optional[List[str]] = None):
        super().__init__(message)
        self.candidates = list(candidates or [])


# ─── workspaces ────────────────────────────────────────────────────────────

def _ws_module():
    from . import workspace
    return workspace


def locked_workspace_id() -> Optional[str]:
    """Explicit lock: only ``DOCGRAPHICAL_ACTIVE_WORKSPACE`` (per-server env)
    counts. The manifest's global "active" is NOT a lock — that would make
    an unlocked server silently scoped to whichever tab switched last."""
    v = (os.environ.get("DOCGRAPHICAL_ACTIVE_WORKSPACE") or "").strip()
    return v or None


def list_workspace_ids() -> List[str]:
    try:
        return [w.get("id") for w in _ws_module().list_workspaces() if w.get("id")]
    except Exception:
        return []


def resolve_workspace_id(workspace_id: Optional[str] = None) -> str:
    """Return the effective workspace id.

    An explicit request always wins (and is validated). With no argument,
    only an env-locked server may fall back; otherwise the caller must
    choose — silently searching another workspace is exactly what we prevent.
    """
    ws = _ws_module()
    cand = (workspace_id or "").strip()
    ids = list_workspace_ids()
    if cand:
        if ids and cand not in ids:
            raise AccessError(
                "Unknown workspace '%s'. Valid workspaces: [%s]. "
                "Call docgraphical_workspaces() to list them."
                % (cand, ", ".join(ids)),
                candidates=ids)
        return cand
    locked = locked_workspace_id()
    if locked:
        return locked
    req = ws.get_request_workspace_id()
    if req:
        return req
    if len(ids) == 1:
        return ids[0]
    raise AccessError(
        "A 'workspace' argument is required: this server is not locked to a "
        "single workspace. Available workspaces: [%s]. Either pass "
        "workspace='...' or start the server with env "
        "DOCGRAPHICAL_ACTIVE_WORKSPACE set to lock it."
        % ", ".join(ids),
        candidates=ids)


# ─── repos ─────────────────────────────────────────────────────────────────

def _ws_repo_paths(ws_id: str) -> List[str]:
    """Custom roots of a workspace = its repo list (what the UI shows)."""
    try:
        cfg = _ws_module().load_workspace_config(ws_id=ws_id)
    except Exception:
        return []
    out: List[str] = []
    for p in cfg.get("custom_roots", []) or []:
        try:
            ap = os.path.realpath(p)
        except Exception:
            continue
        if os.path.isdir(ap) and ap not in out:
            out.append(ap)
    return out


def list_workspace_repos(ws_id: str) -> List[Dict[str, Any]]:
    from .db import get_db_stats
    repos = []
    for p in _ws_repo_paths(ws_id):
        try:
            st = get_db_stats(p)
        except Exception:
            st = {"has_db": False, "nodes": 0, "links": 0}
        repos.append({
            "name": os.path.basename(p.rstrip("\\/")) or p,
            "path": p,
            "indexed": bool(st.get("has_db")),
            "nodes": st.get("nodes", 0),
            "links": st.get("links", 0),
        })
    return repos


def build_catalog() -> Dict[str, Any]:
    """The single cross-workspace discovery payload: coordinates only."""
    locked = locked_workspace_id()
    ids = list_workspace_ids()
    scoped = [locked] if locked else ids
    workspaces = []
    for wid in scoped:
        if not wid:
            continue
        workspaces.append({
            "id": wid,
            "locked": bool(locked),
            "repos": list_workspace_repos(wid),
        })
    return {
        "locked_workspace": locked,
        "workspaces": workspaces,
        "usage": "Pick a workspace id and a repo path from this list, then "
                 "pass them to every other tool. Content tools never cross "
                 "the selected repo's boundary.",
    }


def resolve_repo(repo: str, workspace_id: Optional[str] = None) -> str:
    """Validate a repo (path, name, or '' when unambiguous) inside a
    workspace. Returns its realpath."""
    ws_id = resolve_workspace_id(workspace_id)
    paths = _ws_repo_paths(ws_id)
    if not paths:
        raise AccessError(
            "Workspace '%s' has no repositories configured. Add a folder in "
            "the UI, or choose another workspace: [%s]."
            % (ws_id, ", ".join(list_workspace_ids())),
            candidates=list_workspace_ids())
    cand = (repo or "").strip()
    if not cand:
        if len(paths) == 1:
            return paths[0]
        raise AccessError(
            "A 'repo' argument is required for workspace '%s'. Repositories: "
            "[%s]. Call docgraphical_workspaces()."
            % (ws_id, ", ".join(os.path.basename(p) for p in paths)),
            candidates=[os.path.basename(p) for p in paths])
    # exact path
    try:
        rp = os.path.realpath(cand)
    except Exception:
        rp = cand
    if rp in paths:
        return rp
    # by name (case-insensitive)
    low = cand.replace("\\", "/").rstrip("/").lower()
    base = os.path.basename(low)
    for p in paths:
        pb = os.path.basename(p).lower()
        if pb == base or p.lower() == low:
            return p
    names = [os.path.basename(p) for p in paths]
    raise AccessError(
        "Repository '%s' is not in workspace '%s'. Repositories of '%s': "
        "[%s]. Other workspaces: [%s]. Call docgraphical_workspaces()."
        % (cand, ws_id, ws_id, ", ".join(names),
           ", ".join(i for i in list_workspace_ids() if i != ws_id)),
        candidates=names)


def ensure_within_repo(path: str, repo_path: str) -> str:
    """realpath containment check (symlink-safe). Raises AccessError."""
    if not path:
        raise AccessError("A 'filePath' argument is required.")
    try:
        rp = os.path.realpath(path)
        rr = os.path.realpath(repo_path)
    except Exception:
        raise AccessError("Cannot resolve path '%s'." % path)
    if rp == rr:
        return rp
    try:
        inside = os.path.commonpath([rr, rp]) == rr
    except ValueError:
        inside = False
    if not inside:
        raise AccessError(
            "Path '%s' is outside repository '%s'. Physical isolation: files "
            "must live under the selected repo. Call docgraphical_repo_info "
            "for that repo's file list." % (path, rr))
    return rp


# ─── MCP arg normalisation ─────────────────────────────────────────────────

_ALIASES = {
    "workspace": "workspace", "workspace_id": "workspace", "workspaceid": "workspace",
    "ws": "workspace", "wsid": "workspace",
    "repo": "repo", "repo_path": "repo", "repopath": "repo", "repository": "repo",
    "filepath": "filePath", "file_path": "filePath", "path": "filePath",
    "includeSubsections": "includeSubsections",
    "includesubsections": "includeSubsections",
    "include_subsections": "includeSubsections",
    "query": "query", "limit": "limit", "format": "format",
}


def norm_args(arguments: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in (arguments or {}).items():
        key = _ALIASES.get(str(k).strip().lower(), str(k))
        out[key] = v
    return out
