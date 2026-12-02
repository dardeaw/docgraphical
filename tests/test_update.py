# -*- coding: utf-8 -*-
"""Unit tests for the opencode-style self-update checker (no network, no mutation)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from docgraphical import update_checker as uc


def test_parse_ver():
    assert uc.parse_ver("v3.2.0") == (3, 2, 0)
    assert uc.parse_ver("3.1.0") == (3, 1, 0)
    assert uc.parse_ver("3.2") == (3, 2, 0)
    assert uc.parse_ver("v3.2.0-rc1") == (3, 2, 0)
    assert uc.parse_ver("") == (0, 0, 0)
    assert (3, 2, 0) > (3, 1, 9)
    assert not ((3, 1, 0) > (3, 1, 0))


def test_check_has_update(monkeypatch):
    monkeypatch.setattr(uc, "_fetch_latest", lambda timeout=10: {
        "tag_name": "v9.9.9", "html_url": "https://example.invalid/r",
        "body": "notes", "published_at": "2026-01-01T00:00:00Z"})
    monkeypatch.setattr(uc, "_local_version", lambda: "3.2.0")
    uc._cache.update(at=0.0, data=None)
    d = uc.check(force=True)
    assert d["has_update"] is True
    assert d["latest"] == "v9.9.9"
    assert d["current"] == "3.2.0"


def test_check_up_to_date(monkeypatch):
    monkeypatch.setattr(uc, "_fetch_latest", lambda timeout=10: {
        "tag_name": "v3.2.0", "html_url": "https://example.invalid/r",
        "body": "", "published_at": None})
    monkeypatch.setattr(uc, "_local_version", lambda: "3.2.0")
    uc._cache.update(at=0.0, data=None)
    d = uc.check(force=True)
    assert d["has_update"] is False


def test_check_failed_open(monkeypatch):
    monkeypatch.setattr(uc, "_fetch_latest", lambda timeout=10: None)
    d = uc.check(force=True)
    assert d["has_update"] is False
    assert d["error"] == "check-failed"


def test_perform_packaged(monkeypatch, tmp_path):
    monkeypatch.setattr(uc, "_repo_root", lambda: None)
    monkeypatch.setattr(uc, "_local_version", lambda: "3.2.0")
    monkeypatch.setattr(uc, "check", lambda force=False: {"release_url": "https://example.invalid/r"})
    d = uc.perform_update()
    assert d["ok"] is False and d["manual_url"] == "https://example.invalid/r"


def test_perform_clean_tree_pulls(monkeypatch, tmp_path):
    monkeypatch.setattr(uc, "_repo_root", lambda: str(tmp_path))
    monkeypatch.setattr(uc, "_local_version", lambda: "3.2.0")
    calls = []
    def fake_git(root, *args, timeout=60):
        calls.append(args)
        if args[:1] == ("status",):
            return 0, ""
        if args[:1] == ("pull",):
            return 0, "Already up to date."
        return 1, "unexpected"
    monkeypatch.setattr(uc, "_git", fake_git)
    monkeypatch.setattr(uc, "check", lambda force=False: {"latest": "v3.2.0"})
    d = uc.perform_update()
    assert d["ok"] is True and d["restart_required"] is True
    assert ("pull", "--ff-only") in calls


def test_perform_dirty_refuses(monkeypatch, tmp_path):
    monkeypatch.setattr(uc, "_repo_root", lambda: str(tmp_path))
    monkeypatch.setattr(uc, "_git", lambda root, *a, timeout=60: (0, " M docgraphical/server.py"))
    d = uc.perform_update()
    assert d["ok"] is False and "uncommitted" in d["error"]
