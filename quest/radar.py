"""Detect growing bursts of linked reports without altering ticket decisions."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from quest.triage import Decision, Report, Ticket


@dataclass(frozen=True)
class IncidentSignal:
    parent: Ticket
    reports: tuple[Ticket, ...]
    previous_count: int
    detected_at: datetime

    def brief(self) -> str:
        evidence = '\n'.join(
            f'- {ticket.created_at} | {ticket.ticket_id} | {ticket.report.subject}'
            for ticket in self.reports
        )
        return (
            f'# Investigation brief — {self.parent.report.subject}\n\n'
            f'Product: {self.parent.report.product_area}\n'
            f'Parent issue: {self.parent.ticket_id}\n'
            f'Checked at: {self.detected_at.isoformat()}\n\n'
            f'{len(self.reports)} linked reports in the last 60 minutes, '
            f'compared with {self.previous_count} in the preceding 60 minutes.\n\n'
            f'This is a volume signal for investigation, not a confirmed outage.\n\n'
            f'## Evidence\n{evidence}\n\n'
            '## Suggested investigation\n'
            '- Reproduce the parent issue and verify the duplicate links.\n'
            '- Check recent product changes and service health.\n'
            '- Assess customer impact before escalating.\n'
        )


def detect_incidents(tickets: list[Ticket], now: datetime | None = None) -> list[IncidentSignal]:
    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError('The detection time must include a timezone.')
    records = {ticket.ticket_id: ticket for ticket in tickets}
    current = defaultdict(list)
    previous = defaultdict(int)
    for ticket in records.values():
        parent = records.get(ticket.decision.parent_ticket_id)
        if ticket.decision.status != 'duplicate' or parent is None:
            continue
        if parent.decision.status != 'open' or parent.report.product_area != ticket.report.product_area:
            continue
        try:
            created = datetime.fromisoformat(ticket.created_at)
        except ValueError:
            continue
        if created.tzinfo is None or created > now:
            continue
        age = now - created
        if age < timedelta(hours=1):
            current[parent.ticket_id].append(ticket)
        elif age < timedelta(hours=2):
            previous[parent.ticket_id] += 1
    signals = []
    for parent_id, reports in current.items():
        baseline = previous[parent_id]
        if len(reports) >= 3 and len(reports) >= 2 * max(baseline, 1):
            signals.append(IncidentSignal(
                records[parent_id], tuple(sorted(reports, key=lambda t: t.created_at)), baseline, now,
            ))
    return sorted(signals, key=lambda signal: (-len(signal.reports), signal.parent.ticket_id))


def preview_incident(now: datetime) -> list[Ticket]:
    """Synthetic preview records, never persisted or mixed into live counts."""
    parent = Ticket(
        'DEMO-ROOT', Report('Promo codes break checkout', 'Checkout returns an error after applying a discount code.', 'Checkout'),
        Decision('open', 'Synthetic preview issue.'), (), (now - timedelta(hours=3)).isoformat(),
    )
    reports = [parent]
    for index, minutes in enumerate((48, 34, 21, 12, 4), start=1):
        reports.append(Ticket(
            f'DEMO-{index}', Report(f'Checkout failure report {index}', 'Payment fails after entering a promo code at checkout.', 'Checkout'),
            Decision('duplicate', 'Synthetic preview link.', parent.ticket_id), (),
            (now - timedelta(minutes=minutes)).isoformat(),
        ))
    return reports
