# -*- coding: utf-8 -*-
"""Workspace-isolation tests for the MCP tool surface (no network, no mutation).

Uses a temp HOME so the workspace manifest/repos.json are test-local, and a
fake repo tree to prove path containment.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from docgraphical import access
from docgraphical import mcp_server
from docgraphical import workspace as ws


# ─── fixtures ──────────────────────────────────────────────────────────────

@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Two workspaces: 'alpha' has repos R1 (docs) and R2; 'beta' has R3."""
    home = tmp_path / "home"
    wsroot = home / ".docgraphical" / "workspaces"
    # repos
    r1 = tmp_path / "R1"
    (r1).mkdir()
    (r1 / "a.md").write_text("# Alpha Doc\n\n## Sec One\ncontent one\n", encoding="utf-8")
    (r1 / "sub").mkdir()
    (r1 / "sub" / "b.md").write_text("# Bee\n\n## Deep\n", encoding="utf-8")
    r2 = tmp_path / "R2"
    r2.mkdir()
    r3 = tmp_path / "R3"
    r3.mkdir()
    (r3 / "c.md").write_text("# See\n", encoding="utf-8")

    mfile = home / ".docgraphical" / "workspaces.json"
    mfile.parent.mkdir(parents=True, exist_ok=True)
    ws.MANIFEST_FILE = str(mfile)
    ws.WORKSPACES_ROOT = str(wsroot)
    for wid, roots in (("alpha", [str(r1), str(r2)]), ("beta", [str(r3)])):
        d = wsroot / wid
        d.mkdir(parents=True, exist_ok=True)
        (d / "repos.json").write_text(
            json.dumps({"custom_roots": roots, "excluded_paths": []}),
            encoding="utf-8")
    manifest = {"active": "alpha",
                "workspaces": [{"id": "alpha", "name": "alpha"},
                               {"id": "beta", "name": "beta"}]}
    open(mfile, "w", encoding="utf-8").write(json.dumps(manifest))

    monkeypatch.delenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", raising=False)
    monkeypatch.delenv("DOCGRAPHICAL_CONFIG", raising=False)
    # no flask request context
    monkeypatch.setattr(ws, "get_request_workspace_id", lambda: None)
    return {"r1": str(r1), "r2": str(r2), "r3": str(r3),
            "a_md": str(r1 / "a.md"), "b_md": str(r1 / "sub" / "b.md")}


# ─── workspace resolution ──────────────────────────────────────────────────

def test_requires_workspace_when_unlocked(env):
    with pytest.raises(access.AccessError) as ei:
        access.resolve_workspace_id(None)
    # error must name the candidates so an agent can self-correct
    assert "alpha" in str(ei.value) and "beta" in str(ei.value)


def test_explicit_workspace_validated(env):
    assert access.resolve_workspace_id("beta") == "beta"
    with pytest.raises(access.AccessError):
        access.resolve_workspace_id("ghost")


def test_env_lock(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "alpha")
    assert access.locked_workspace_id() == "alpha"
    assert access.resolve_workspace_id(None) == "alpha"
    # explicit still wins
    assert access.resolve_workspace_id("beta") == "beta"


# ─── repo resolution ───────────────────────────────────────────────────────

def test_repo_by_name_and_path(env):
    assert access.resolve_repo("R1", "alpha") == os.path.realpath(env["r1"])
    assert access.resolve_repo(env["r1"], "alpha") == os.path.realpath(env["r1"])


def test_repo_wrong_workspace_isolation(env):
    # R3 exists but belongs to beta: alpha must not reach it
    with pytest.raises(access.AccessError) as ei:
        access.resolve_repo("R3", "alpha")
    assert "not in workspace 'alpha'" in str(ei.value)


def test_repo_ambiguous_when_multiple(env):
    with pytest.raises(access.AccessError):
        access.resolve_repo("", "alpha")   # alpha has 2 repos


def test_repo_single_repo_ws_omits(env):
    assert access.resolve_repo("", "beta") == os.path.realpath(env["r3"])


# ─── path containment ──────────────────────────────────────────────────────

def test_within_repo_ok(env):
    assert access.ensure_within_repo(env["b_md"], env["r1"]) == os.path.realpath(env["b_md"])


def test_outside_repo_refused(env):
    with pytest.raises(access.AccessError):
        access.ensure_within_repo(env["r3"], env["r1"])


# ─── catalog ───────────────────────────────────────────────────────────────

def test_catalog_lists_all(env):
    cat = access.build_catalog()
    ids = [w["id"] for w in cat["workspaces"]]
    assert "alpha" in ids and "beta" in ids
    alpha = next(w for w in cat["workspaces"] if w["id"] == "alpha")
    assert {r["name"] for r in alpha["repos"]} == {"R1", "R2"}


def test_catalog_locked_single(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "beta")
    cat = access.build_catalog()
    assert [w["id"] for w in cat["workspaces"]] == ["beta"]


# ─── MCP surface ───────────────────────────────────────────────────────────

def test_mcp_workspaces_shape(env):
    data = json.loads(mcp_server.tool_workspaces())
    assert any(w["id"] == "alpha" for w in data["workspaces"])
    assert "usage" in data


def test_mcp_search_scoped(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "alpha")
    out = mcp_server.execute_mcp_tool("docgraphical_search",
                                      {"query": "Sec One", "repo": "R1"})
    assert "a.md" in out
    # R3 (beta) must never be searched from alpha
    out2 = mcp_server.execute_mcp_tool("docgraphical_search",
                                       {"query": "See", "repo": "R3"})
    assert "Error" in out2 and "not in workspace" in out2


def test_mcp_toc_section(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "alpha")
    toc = mcp_server.execute_mcp_tool("docgraphical_toc",
                                      {"filePath": env["a_md"], "repo": "R1"})
    assert "Sec One" in toc
    sec = mcp_server.execute_mcp_tool(
        "docgraphical_section",
        {"filePath": env["a_md"], "heading": "Sec One", "repo": "R1"})
    assert "content one" in sec


def test_mcp_cross_repo_path_refused(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "alpha")
    # b.md is in R1; asking with repo R2 must refuse
    out = mcp_server.execute_mcp_tool(
        "docgraphical_section",
        {"filePath": env["b_md"], "heading": "Deep", "repo": "R2"})
    assert "outside repository" in out


def test_mcp_repo_info(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "alpha")
    info = json.loads(mcp_server.execute_mcp_tool("docgraphical_repo_info",
                                                  {"repo": "R1"}))
    assert info["repo"] == os.path.realpath(env["r1"])
    assert any(f["path"].endswith("a.md") for f in info["files"])


def test_mcp_unknown_tool_hint():
    out = mcp_server.execute_mcp_tool("nope", {})
    assert "docgraphical_workspaces" in out


def test_mcp_arg_aliases(env, monkeypatch):
    monkeypatch.setenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", "alpha")
    out = mcp_server.execute_mcp_tool(
        "docgraphical_toc", {"file_path": env["a_md"], "repo_path": "R1"})
    assert "Sec One" in out
