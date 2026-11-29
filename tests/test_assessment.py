import json

import pytest

from quest import assessment
from tests.test_app import DemoEmbedder


@pytest.fixture(autouse=True)
def local_model(monkeypatch):
    monkeypatch.setattr(assessment, "embedding_model", DemoEmbedder)


def test_duplicate_uses_model_and_does_not_file_another_ticket(monkeypatch):
    monkeypatch.setattr(assessment, "model_decision", lambda text, evidence: json.dumps({
        "verdict": "duplicate", "match": "TKT-1", "reason": "Same promo-code failure.", "summary": "Checkout fails after applying a promo code",
    }))
    reply = assessment.run("TKT-1: Checkout fails after a promo code.", "A promo code causes checkout to fail.")
    assert reply["status"] == "complete"
    assert reply["match"] == "TKT-1"
    assert reply["stored"] == "no"
    assert reply["tool_trace"][-1] == {"name": "qdrant.search"}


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


def test_new_ticket_has_explicit_no_match_and_is_stored(monkeypatch):
    monkeypatch.setattr(assessment, "model_decision", lambda *args: json.dumps({
        "verdict": "new", "match": "", "reason": "No related issue exists.", "summary": "Download an invoice for each order",
    }))
    reply = assessment.run([], "Please add an invoice download for each order.")
    assert "invoice" in reply["report"]
    assert reply["verdict"] == "new"
    assert reply["match"] == "none"
    assert reply["stored"] == "yes"
    assert reply["tool_trace"][-1] == {"name": "qdrant.upsert"}


def test_rejects_missing_issue_summary(monkeypatch):
    monkeypatch.setattr(assessment, "model_decision", lambda *args: json.dumps({
        "verdict": "new", "match": "", "reason": "No related issue exists.",
    }))
    reply = assessment.run([], "Please add an invoice download for each order.")
    assert reply["status"] == "failed"
    assert reply["stored"] == ""
