"""Pause and resume over HTTP. Needs no API key."""
import importlib
import pathlib
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "code"))

GATED = {"query": "I have knee pain, is it safe to keep training?"}
PLAIN = {"query": "Where is my order ORD-58213?"}
OK = {"decision": "approved", "reviewer_id": "rev-1", "note": "checked"}
AUTH = {"X-Review-Token": "secret"}


def load(monkeypatch, token="secret", cap="500"):
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "1000")
    monkeypatch.setenv("REVIEW_TOKEN", token)
    monkeypatch.setenv("MAX_PENDING_REVIEWS", cap)
    sys.modules.pop("app", None)
    module = importlib.import_module("app")
    return module, TestClient(module.app)


def test_gated_run_pauses_then_resumes_with_the_decision(monkeypatch):
    module, client = load(monkeypatch)
    held = client.post("/query", json=GATED).json()
    assert held["trace"]["human_gate"]["decision"] == "pending"
    assert held["trace"]["human_gate"]["reason"] == "medical_adjacent_query"

    r = client.post(f"/review/{held['trace_id']}", json=OK, headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["trace"]["human_gate"]["decision"] == "approved"
    assert body["trace"]["human_gate"]["action_executed"] is False
    # Same run continued: the original entries are intact and one was appended.
    assert body["audit_log"][:-1] == held["audit_log"]
    assert body["audit_log"][-1]["reviewer_id"] == "rev-1"
    assert not module.CHECKPOINTER.storage


def test_a_run_is_decided_once(monkeypatch):
    _, client = load(monkeypatch)
    tid = client.post("/query", json=GATED).json()["trace_id"]
    assert client.post(f"/review/{tid}", json=OK, headers=AUTH).status_code == 200
    assert client.post(f"/review/{tid}", json=OK, headers=AUTH).status_code == 404


@pytest.mark.parametrize("headers", [{}, {"X-Review-Token": "wrong"}])
def test_bad_token_is_refused_and_leaves_the_run_pending(monkeypatch, headers):
    _, client = load(monkeypatch)
    tid = client.post("/query", json=GATED).json()["trace_id"]
    assert client.post(f"/review/{tid}", json=OK, headers=headers).status_code == 401
    assert client.post(f"/review/{tid}", json=OK, headers=AUTH).status_code == 200


def test_pending_is_not_an_acceptable_decision(monkeypatch):
    _, client = load(monkeypatch)
    tid = client.post("/query", json=GATED).json()["trace_id"]
    r = client.post(f"/review/{tid}", json={**OK, "decision": "pending"}, headers=AUTH)
    assert r.status_code == 422


def test_ungated_runs_keep_nothing_in_memory(monkeypatch):
    module, client = load(monkeypatch)
    client.post("/query", json=PLAIN)
    assert not module.CHECKPOINTER.storage


def test_oldest_pending_run_is_evicted_at_the_cap(monkeypatch):
    module, client = load(monkeypatch, cap="2")
    ids = [client.post("/query", json=GATED).json()["trace_id"] for _ in range(3)]
    assert set(module.CHECKPOINTER.storage) == set(ids[1:])
    assert client.post(f"/review/{ids[0]}", json=OK, headers=AUTH).status_code == 404


def test_without_a_token_the_service_behaves_as_before(monkeypatch):
    module, client = load(monkeypatch, token="")
    assert "await_review" not in module.GRAPH.get_graph().nodes
    held = client.post("/query", json=GATED).json()
    assert held["trace"]["path"][-1] == "human_review"
    assert client.post(f"/review/{held['trace_id']}", json=OK, headers=AUTH).status_code == 503
