# -*- coding: utf-8 -*-
"""HTTP endpoint tests for the workspace-isolation catalog APIs."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from docgraphical import workspace as ws


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    wsroot = home / ".docgraphical" / "workspaces"
    r1 = tmp_path / "R1"
    (r1).mkdir()
    (r1 / "a.md").write_text("# Alpha Doc\n\n## Sec One\ncontent one\n", encoding="utf-8")
    r3 = tmp_path / "R3"
    r3.mkdir()
    (r3 / "c.md").write_text("# See\n", encoding="utf-8")
    mfile = home / ".docgraphical" / "workspaces.json"
    mfile.parent.mkdir(parents=True, exist_ok=True)
    ws.MANIFEST_FILE = str(mfile)
    ws.WORKSPACES_ROOT = str(wsroot)
    for wid, roots in (("alpha", [str(r1)]), ("beta", [str(r3)])):
        d = wsroot / wid
        d.mkdir(parents=True, exist_ok=True)
        (d / "repos.json").write_text(
            json.dumps({"custom_roots": roots, "excluded_paths": []}), encoding="utf-8")
    manifest = {"active": "alpha",
                "workspaces": [{"id": "alpha", "name": "alpha"},
                               {"id": "beta", "name": "beta"}]}
    open(mfile, "w", encoding="utf-8").write(json.dumps(manifest))
    monkeypatch.delenv("DOCGRAPHICAL_ACTIVE_WORKSPACE", raising=False)
    monkeypatch.delenv("DOCGRAPHICAL_CONFIG", raising=False)


def _make_app():
    from docgraphical.server import create_app
    return create_app()


def test_catalog_endpoint(app_env):
    app = _make_app()
    client = app.test_client()
    resp = client.get("/api/catalog")
    assert resp.status_code == 200
    data = resp.get_json()
    ids = [w["id"] for w in data["workspaces"]]
    assert "alpha" in ids and "beta" in ids


def test_repo_info_scoped(app_env):
    app = _make_app()
    client = app.test_client()
    # alpha -> R1
    resp = client.get("/api/repo/info?repo=R1&workspace=alpha")
    assert resp.status_code == 200
    assert resp.get_json()["repo"].endswith("R1")
    # R3 belongs to beta; asking within alpha must be refused (403)
    resp2 = client.get("/api/repo/info?repo=R3&workspace=alpha")
    assert resp2.status_code == 403


def test_repo_info_workspace_isolation(app_env):
    app = _make_app()
    client = app.test_client()
    # beta workspace cannot see R1 (alpha's repo)
    resp = client.get("/api/repo/info?repo=R1&workspace=beta")
    assert resp.status_code == 403
