from contextlib import closing
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient

from quest.storage import QdrantStore
from quest.triage import Candidate, Decision, Policy, Report, SubmissionConflict, Triage, TriageUnavailable

REPORT = Report("Checkout will not submit", "My checkout fails after I enter a promo code.", "Checkout")


def matches(*scores):
    return tuple(Candidate(f"TKT-{index}", "Candidate", score) for index, score in enumerate(scores))


@pytest.mark.parametrize(("candidates", "status", "parent"), [
    (matches(0.94, 0.83), "duplicate", "TKT-0"),
    (matches(0.94, 0.93), "needs_review", None),
    (matches(0.80), "needs_review", None),
    (matches(0.74), "open", None),
    ((), "open", None),
])
def test_policy(candidates, status, parent):
    result = Policy(0.75, 0.86, 0.03).decide(REPORT, candidates)
    assert (result.status, result.parent_ticket_id) == (status, parent)


def test_short_reports_and_invalid_input():
    short = Report("Checkout", "Still broken", "Checkout")
    assert Policy().decide(short, matches(1)).status == "needs_review"
    with pytest.raises(ValueError, match="description"):
        Report("Checkout", "  ", "Checkout")


class ControlledEmbedder:
    def embed(self, text):
        return [0.0, 1.0] if text.startswith("Different") else [1.0, 0.0]


def test_filter_write_retry_and_reopen(tmp_path):
    path = str(tmp_path / "qdrant")
    request_id = uuid4()
    client = QdrantClient(path=path)
    try:
        store = QdrantStore(client, ControlledEmbedder(), dimensions=2)
        store.seed("TKT-OPEN", REPORT)
        store.seed("TKT-REVIEW", REPORT, status="needs_review")
        store.seed("TKT-OTHER", Report(REPORT.subject, REPORT.description, "Account"))
        closed = uuid4()
        store.save(closed, REPORT, Decision("open", "Test record"), ())
        client.set_payload("tickets_v1", {"decision": {"status": "closed", "reason": "Test record", "parent_ticket_id": None}}, points=[str(closed)])

        service = Triage(store, Policy())
        result = service.submit(request_id, REPORT)
        assert result.decision.parent_ticket_id == "TKT-OPEN"
        assert [item.ticket_id for item in result.candidates] == ["TKT-OPEN"]
        assert service.submit(request_id, REPORT) == result
        assert [item.ticket_id for item in store.search(REPORT)] == ["TKT-OPEN"]

        distinct = Report("Different checkout issue", "The invoice download link points to the wrong order.", "Checkout")
        assert service.submit(uuid4(), distinct).decision.status == "open"
        with pytest.raises(SubmissionConflict):
            service.submit(request_id, distinct)
    finally:
        client.close()

    reopened = QdrantClient(path=path)
    try:
        store = QdrantStore(reopened, ControlledEmbedder(), dimensions=2)
        assert store.get(request_id) == result
        assert sum(ticket.ticket_id == result.ticket_id for ticket in store.recent()) == 1
    finally:
        reopened.close()


@pytest.mark.parametrize("operation", ["get", "search", "save"])
def test_store_error_does_not_report_success(operation, monkeypatch, caplog):
    with closing(QdrantClient(":memory:")) as client:
        store = QdrantStore(client, ControlledEmbedder(), dimensions=2)

        def fail(*args):
            raise OSError("Sensitive request contents")

        monkeypatch.setattr(store, operation, fail)
        request_id = uuid4()
        with pytest.raises(TriageUnavailable, match="could not confirm"):
            Triage(store, Policy()).submit(request_id, REPORT)
        assert str(request_id) in caplog.text
        assert "Sensitive request contents" not in caplog.text
        assert "triage_completed" not in caplog.text


def test_reopen_duplicate():
    with closing(QdrantClient(":memory:")) as client:
        store = QdrantStore(client, ControlledEmbedder(), dimensions=2)
        store.seed("TKT-PARENT", REPORT)
        request_id = uuid4()
        service = Triage(store, Policy())
        assert service.submit(request_id, REPORT).decision.status == "duplicate"
        store.reopen_duplicate(request_id)
        reopened = store.get(request_id)
        assert reopened.decision.status == "open"
        assert reopened.decision.parent_ticket_id is None
        assert service.submit(request_id, REPORT) == reopened
