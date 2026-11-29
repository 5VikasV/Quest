from dataclasses import replace
from datetime import UTC, datetime, timedelta

from quest.radar import detect_incidents, preview_incident
from quest.triage import Decision

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


def test_signal_has_evidence_and_export():
    tickets = preview_incident(NOW)
    signals = detect_incidents(tickets, NOW)
    assert len(signals) == 1
    signal = signals[0]
    assert len(signal.reports) == 5
    assert signal.previous_count == 0
    assert signal.parent.ticket_id in signal.brief()
    assert all(ticket.ticket_id in signal.brief() for ticket in signal.reports)
    assert 'not a confirmed outage' in signal.brief()
    assert detect_incidents(tickets + tickets, NOW) == signals


def test_baseline_blocks_steady_volume():
    tickets = preview_incident(NOW)
    for index in range(3):
        tickets.append(replace(tickets[1], ticket_id=f'OLD-{index}', created_at=(NOW - timedelta(minutes=80)).isoformat()))
    assert detect_incidents(tickets, NOW) == []


def test_window_boundaries_and_invalid_records():
    tickets = preview_incident(NOW)
    parent, report = tickets[:2]
    invalid_times = [NOW + timedelta(seconds=1), NOW - timedelta(hours=2)]
    candidates = [replace(report, ticket_id=str(i), created_at=t.isoformat()) for i, t in enumerate(invalid_times)]
    candidates += [replace(report, ticket_id='invalid', created_at='bad date')]
    assert detect_incidents([parent, *candidates], NOW) == []
    boundary = replace(report, ticket_id='boundary', created_at=(NOW - timedelta(hours=1)).isoformat())
    signal = detect_incidents(tickets + [boundary], NOW)[0]
    assert signal.previous_count == 1
    assert len(signal.reports) == 5


def test_reopened_or_cross_product_links_are_excluded():
    tickets = preview_incident(NOW)
    reopened = [tickets[0]] + [replace(t, decision=Decision('open', 'Reopened.')) for t in tickets[1:]]
    assert detect_incidents(reopened, NOW) == []
    wrong_product = replace(tickets[0], report=replace(tickets[0].report, product_area='Account'))
    assert detect_incidents([wrong_product, *tickets[1:]], NOW) == []
    assert detect_incidents(tickets[1:], NOW) == []
