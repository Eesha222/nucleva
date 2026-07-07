"""
Tests for NCBI API key loading (P5, docs/KNOWN_ISSUES.md K-025).

The confirmed defect: _load_ncbi_api_key() read Path("config.json") — a path
resolved against the process's current working directory, not an absolute
path next to this script. On a hosting platform where the working directory
differs from what's assumed, or where only nucleva/config.json is
provisioned, the key would silently fail to load. These tests lock in the
fix: an NCBI_API_KEY env var takes priority, and the file fallback is
resolved relative to ena_pipeline.py itself, never the caller's cwd.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ena_pipeline  # noqa: E402


def test_ncbi_key_env_var_takes_priority(monkeypatch):
    monkeypatch.setenv("NCBI_API_KEY", "env-key-123")
    assert ena_pipeline._load_ncbi_api_key() == "env-key-123"


def test_ncbi_key_load_is_not_cwd_relative(monkeypatch, tmp_path):
    """A config.json in the current working directory must never be read —
    only one located next to ena_pipeline.py itself (or the env var) should
    ever supply the key. Before the fix, Path("config.json") resolved
    relative to whatever directory the process happened to be started from,
    so a fresh working directory with its own config.json would silently
    hijack the key.
    """
    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    (tmp_path / "config.json").write_text('{"ncbi": {"api_key": "cwd-poison-key"}}')
    monkeypatch.chdir(tmp_path)

    assert ena_pipeline._load_ncbi_api_key() != "cwd-poison-key"


def test_ncbi_key_empty_when_no_env_and_no_config(monkeypatch):
    """No env var and no reachable config.json -> "" (unauthenticated rate
    limit), not a crash."""
    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    monkeypatch.setattr(ena_pipeline.Path, "exists", lambda self: False)

    assert ena_pipeline._load_ncbi_api_key() == ""
