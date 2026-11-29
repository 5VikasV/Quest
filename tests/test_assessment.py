import json

import pytest

from quest import assessment
from tests.test_app import DemoEmbedder


@pytest.fixture(autouse=True)
def local_model(monkeypatch):
    monkeypatch.setattr(assessment, "embedding_model", DemoEmbedder)


def test_model_decision_is_used_and_saved(monkeypatch):
    monkeypatch.setattr(assessment, "model_decision", lambda text, evidence: json.dumps({
        "verdict": "duplicate", "match": "TKT-1", "reason": "Same promo-code failure.",
    }))
    reply = assessment.run("TKT-1: Checkout fails after a promo code.", "A promo code causes checkout to fail.")
    assert reply["status"] == "complete"
    assert reply["match"] == "TKT-1"
    assert reply["stored"] == "yes"
    assert reply["tool_trace"][-1] == {"name": "qdrant.upsert"}


def test_rejects_hallucinated_parent(monkeypatch):
    monkeypatch.setattr(assessment, "model_decision", lambda *args: json.dumps({
        "verdict": "duplicate", "match": "NOT-RETRIEVED", "reason": "Invalid link.",
    }))
    reply = assessment.run([], "A promo code causes checkout to fail.")
    assert reply["status"] == "failed"
    assert all(reply[field] == "" for field in ("report", "verdict", "match", "stored"))


def test_failed_search_keeps_output_fields(monkeypatch):
    def fail(*args):
        raise TimeoutError("Synthetic timeout")
    monkeypatch.setattr(assessment, "qdrant_search", fail)
    reply = assessment.run([], "A promo code causes checkout to fail.")
    assert reply["status"] == "failed"
    assert reply["stored"] == ""
