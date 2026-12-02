"""Workspace manager for DocGraphical.

Supports multi-workspace management with named configuration profiles,
seamless migration from legacy single-config files, and in-place rename / switch.
"""

import os
import sys
import json
import re
from typing import Dict, List, Optional, Any
from . import constants

WORKSPACES_ROOT = os.path.expanduser(os.environ.get("DOCGRAPHICAL_WORKSPACES_DIR") or "~/.docgraphical/workspaces")
MANIFEST_FILE = os.path.expanduser(os.environ.get("DOCGRAPHICAL_WORKSPACES_MANIFEST") or "~/.docgraphical/workspaces.json")
DEFAULT_WORKSPACE_ID = "default"


def _ensure_dir(path: str) -> None:
    if not os.path.exists(path):
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            pass


def _sanitize_id(name: str) -> str:
    cleaned = re.sub(r"[^\w\-\.]", "_", name.strip())
    return cleaned.strip("_") or "workspace"


def get_manifest() -> Dict[str, Any]:
    """Load workspaces manifest.

    Crash-safe: two server processes (e.g. :5002 Electron + :5003 browser)
    share this file. A torn read (mid-write by the other process) must NEVER
    collapse into a default-only manifest that later gets persisted.
    On corrupt JSON we retry, then reconstruct from the workspace dirs
    (source of truth) instead of defaulting.
    """
    _ensure_dir(os.path.dirname(MANIFEST_FILE))
    _ensure_dir(WORKSPACES_ROOT)

    manifest: Optional[Dict[str, Any]] = None
    had_file = os.path.exists(MANIFEST_FILE)
    if had_file:
        import time
        for _ in range(5):
            try:
                with open(MANIFEST_FILE, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
                break
            except Exception:
                manifest = None
                time.sleep(0.05)
    if not isinstance(manifest, dict):
        # Reconstruct from workspace dirs; never invent a default-only list
        # over an existing (but unreadable) file. A genuinely fresh state
        # (no file, no dirs) still bootstraps the default workspace.
        manifest = {"active": DEFAULT_WORKSPACE_ID, "workspaces": []}
        try:
            for ws_id in sorted(os.listdir(WORKSPACES_ROOT)):
                wd = os.path.join(WORKSPACES_ROOT, ws_id)
                if not os.path.isdir(wd):
                    continue
                if ws_id == DEFAULT_WORKSPACE_ID:
                    manifest["workspaces"].append({
                        "id": DEFAULT_WORKSPACE_ID,
                        "name": "預設工作區",
                        "name_en": "Default Workspace",
                        "name_ja": "デフォルトワークスペース",
                        "icon": "🏢"
                    })
                else:
                    manifest["workspaces"].append({
                        "id": ws_id, "name": ws_id,
                        "name_en": ws_id, "name_ja": ws_id, "icon": "📁"
                    })
        except Exception:
            pass
        if manifest["workspaces"]:
            if had_file:
                # File existed but was unreadable (torn write): the
                # reconstructed list is authoritative, persist it.
                try:
                    save_manifest(manifest)
                except Exception:
                    pass
            # else: fresh state handled below by the ensure-default block
        elif not had_file:
            pass  # fresh state: fall through to ensure-default bootstrap
        else:
            # File exists but yielded zero workspace dirs: do NOT persist
            # an empty/default manifest over it; return memory-only.
            return {"active": DEFAULT_WORKSPACE_ID, "workspaces": []}

    # Ensure default workspace exists in manifest
    ws_ids = [w.get("id") for w in manifest.get("workspaces", []) if isinstance(w, dict)]
    if DEFAULT_WORKSPACE_ID not in ws_ids:
        default_item = {
            "id": DEFAULT_WORKSPACE_ID,
            "name": "預設工作區",
            "name_en": "Default Workspace",
            "name_ja": "デフォルトワークスペース",
            "icon": "🏢"
        }
        manifest.setdefault("workspaces", []).insert(0, default_item)
        save_manifest(manifest)

    if not manifest.get("active") or manifest["active"] not in [w["id"] for w in manifest["workspaces"]]:
        manifest["active"] = DEFAULT_WORKSPACE_ID
        save_manifest(manifest)

    return manifest


def save_manifest(manifest: Dict[str, Any]) -> None:
    """Save workspaces manifest atomically (tmp + replace).

    Plain open("w") truncates first: a concurrent reader in the other server
    process would see torn JSON and (pre-fix) nuke the manifest. Atomic
    replace keeps readers on either the old or the new complete file.
    """
    _ensure_dir(os.path.dirname(MANIFEST_FILE))
    try:
        tmp = MANIFEST_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
        os.replace(tmp, MANIFEST_FILE)
    except Exception as e:
        print(f"Failed to save workspaces manifest: {e}", file=sys.stderr)


def get_request_workspace_id() -> Optional[str]:
    """Return the validated per-request workspace id, or None.

    A browser tab sends its own workspace via X-Workspace-Id header
    (or ?workspace=). Stale/unknown ids return None so callers fall back
    to the manifest default instead of serving an empty ghost workspace.
    Outside a Flask request (CLI, tests, background threads) -> None.
    """
    try:
        from flask import has_request_context, request as flask_request
        if not has_request_context():
            return None
        from urllib.parse import unquote
        raw_hdr = (flask_request.headers.get("X-Workspace-Id") or "").strip()
        try:
            cand = unquote(raw_hdr).strip() if raw_hdr and "%" in raw_hdr else raw_hdr
        except Exception:
            cand = raw_hdr
        if not cand:
            cand = (flask_request.args.get("workspace") or "").strip()
        if not cand:
            return None
        try:
            ids = [w.get("id") for w in get_manifest().get("workspaces", []) if isinstance(w, dict)]
        except Exception:
            return None
        if not ids:
            return cand
        return cand if cand in ids else None
    except Exception:
        return None


def get_active_workspace_id() -> str:
    # Per-tab independence: a tab's own workspace wins inside requests.
    # Server-global env/manifest is only the fallback for CLI / first load.
    req_id = get_request_workspace_id()
    if req_id:
        return req_id
    # Explicit env override takes highest precedence (CLI --workspace or isolated mode)
    env_ws = os.environ.get("DOCGRAPHICAL_ACTIVE_WORKSPACE")
    if env_ws:
        return env_ws
    manifest = get_manifest()
    return manifest.get("active") or DEFAULT_WORKSPACE_ID


def get_workspace_dir(ws_id: Optional[str] = None, ensure: bool = True) -> str:
    target_id = ws_id or get_active_workspace_id()
    ws_dir = os.path.join(WORKSPACES_ROOT, target_id)
    if ensure:
        _ensure_dir(ws_dir)
    return ws_dir


def get_workspace_file_path(filename: str, ws_id: Optional[str] = None) -> str:
    """Return the absolute path of a specific configuration file in a workspace."""
    target_id = ws_id or get_active_workspace_id()
    ws_dir = get_workspace_dir(target_id)
    return os.path.join(ws_dir, filename)


def get_workspace_config_path(ws_id: Optional[str] = None) -> str:
    """Return repos config file path, migrating legacy single-file format if necessary."""
    target_id = ws_id or get_active_workspace_id()
    new_path = get_workspace_file_path("repos.json", target_id)
    legacy_path = os.path.join(WORKSPACES_ROOT, f"{target_id}.json")
    if not os.path.exists(new_path) and os.path.exists(legacy_path):
        try:
            import shutil
            shutil.move(legacy_path, new_path)
        except Exception:
            pass
    return new_path


def load_workspace_config(ws_id: Optional[str] = None) -> Dict[str, List[str]]:
    target_id = ws_id or get_active_workspace_id()
    ws_file = get_workspace_config_path(target_id)

    roots: List[str] = []
    excluded: List[str] = []

    if os.path.exists(ws_file):
        try:
            with open(ws_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                roots = data.get("custom_roots") or []
                excluded = data.get("excluded_paths") or []
                return {"custom_roots": roots, "excluded_paths": excluded}
        except Exception:
            pass

    # Seamless Migration: If default workspace file does not exist yet,
    # inherit from legacy ~/.docgraphical_config.json
    if target_id == DEFAULT_WORKSPACE_ID:
        legacy_cfg = os.path.expanduser("~/.docgraphical_config.json")
        if os.path.exists(legacy_cfg):
            try:
                with open(legacy_cfg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    roots = data.get("custom_roots") or []
                    excluded = data.get("excluded_paths") or []
            except Exception:
                pass

        # Fallback to standard OneDrive PythonCode folder if still empty
        if not roots and not os.environ.get("DOCGRAPHICAL_CONFIG"):
            for sr in [
                os.path.abspath(r"D:\OneDrive - 勤誠興業股份有限公司\文件\PythonCode"),
                os.path.abspath(r"C:\OneDrive - 勤誠興業股份有限公司\文件\PythonCode"),
            ]:
                if os.path.exists(sr) and sr not in roots:
                    roots.append(sr)

        cfg = {"custom_roots": roots, "excluded_paths": excluded}
        save_workspace_config(cfg, ws_id=DEFAULT_WORKSPACE_ID)
        return cfg

    return {"custom_roots": roots, "excluded_paths": excluded}


def save_workspace_config(cfg: Dict[str, List[str]], ws_id: Optional[str] = None) -> None:
    target_id = ws_id or get_active_workspace_id()
    ws_file = get_workspace_config_path(target_id)
    _ensure_dir(os.path.dirname(ws_file))
    try:
        tmp = ws_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, ws_file)
    except Exception as e:
        print(f"Failed to save workspace config ({target_id}): {e}", file=sys.stderr)


def list_workspaces() -> List[Dict[str, Any]]:
    manifest = get_manifest()
    active_id = get_active_workspace_id()
    result = []
    for item in manifest.get("workspaces", []):
        w_id = item.get("id")
        cfg = load_workspace_config(w_id)
        roots_count = len(cfg.get("custom_roots", []))
        result.append({
            "id": w_id,
            "name": item.get("name") or w_id,
            "name_en": item.get("name_en") or item.get("name") or w_id,
            "name_ja": item.get("name_ja") or item.get("name") or w_id,
            "icon": item.get("icon") or "🏢",
            "is_active": (w_id == active_id),
            "roots_count": roots_count
        })
    return result


def switch_workspace(ws_id: str) -> Dict[str, Any]:
    manifest = get_manifest()
    ws_ids = [w.get("id") for w in manifest.get("workspaces", [])]
    if ws_id not in ws_ids:
        return {"success": False, "error": f"Workspace '{ws_id}' not found"}

    manifest["active"] = ws_id
    save_manifest(manifest)
    os.environ["DOCGRAPHICAL_ACTIVE_WORKSPACE"] = ws_id
    return {"success": True, "active": ws_id}


def create_workspace(name: str, copy_from: Optional[str] = None) -> Dict[str, Any]:
    name = (name or "").strip()
    if not name:
        return {"success": False, "error": "Workspace name cannot be empty"}

    manifest = get_manifest()
    ws_ids = [w.get("id") for w in manifest.get("workspaces", [])]

    # Generate unique ID
    base_id = _sanitize_id(name)
    cand_id = base_id
    counter = 1
    while cand_id in ws_ids:
        cand_id = f"{base_id}_{counter}"
        counter += 1

    new_item = {
        "id": cand_id,
        "name": name,
        "name_en": name,
        "name_ja": name,
        "icon": "📁"
    }

    # Ensure target workspace directory
    target_dir = get_workspace_dir(cand_id)

    # Copy files from source workspace if requested
    if copy_from and copy_from in ws_ids:
        src_dir = get_workspace_dir(copy_from)
        if os.path.exists(src_dir):
            import shutil
            for item in os.listdir(src_dir):
                s_item = os.path.join(src_dir, item)
                d_item = os.path.join(target_dir, item)
                if os.path.isfile(s_item):
                    try:
                        shutil.copy2(s_item, d_item)
                    except Exception:
                        pass
    else:
        # Save clean empty repo config
        save_workspace_config({"custom_roots": [], "excluded_paths": []}, ws_id=cand_id)

    manifest.get("workspaces", []).append(new_item)
    save_manifest(manifest)

    return {"success": True, "workspace": new_item}


def rename_workspace(ws_id: str, new_name: str) -> Dict[str, Any]:
    new_name = (new_name or "").strip()
    if not new_name:
        return {"success": False, "error": "Workspace name cannot be empty"}

    manifest = get_manifest()
    found = False
    for item in manifest.get("workspaces", []):
        if item.get("id") == ws_id:
            item["name"] = new_name
            item["name_en"] = new_name
            item["name_ja"] = new_name
            found = True
            break

    if not found:
        return {"success": False, "error": f"Workspace '{ws_id}' not found"}

    save_manifest(manifest)
    return {"success": True, "id": ws_id, "name": new_name}


def delete_workspace(ws_id: str) -> Dict[str, Any]:
    if ws_id == DEFAULT_WORKSPACE_ID:
        return {"success": False, "error": "Cannot delete default workspace"}

    manifest = get_manifest()
    ws_list = manifest.get("workspaces", [])
    target = next((w for w in ws_list if w.get("id") == ws_id), None)
    if not target:
        return {"success": False, "error": f"Workspace '{ws_id}' not found"}

    manifest["workspaces"] = [w for w in ws_list if w.get("id") != ws_id]
    if manifest.get("active") == ws_id:
        manifest["active"] = DEFAULT_WORKSPACE_ID
        os.environ["DOCGRAPHICAL_ACTIVE_WORKSPACE"] = DEFAULT_WORKSPACE_ID

    save_manifest(manifest)

    # Delete workspace directory
    ws_dir = get_workspace_dir(ws_id)
    if os.path.exists(ws_dir):
        try:
            import shutil
            shutil.rmtree(ws_dir, ignore_errors=True)
        except Exception:
            pass

    # Legacy file cleanup
    legacy_file = os.path.join(WORKSPACES_ROOT, f"{ws_id}.json")
    if os.path.exists(legacy_file):
        try:
            os.remove(legacy_file)
        except OSError:
            pass

    return {"success": True, "active": manifest["active"]}
