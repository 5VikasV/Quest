"""Ticket decision policy and the workflow that persists each submission."""

import logging
import os
from dataclasses import dataclass
from threading import Lock
from time import perf_counter
from typing import Literal, Protocol
from uuid import UUID

logger = logging.getLogger(__name__)

AREAS = ("Checkout", "Account", "Delivery")
Status = Literal["open", "duplicate", "needs_review"]


@dataclass(frozen=True)
class Report:
    subject: str
    description: str
    product_area: str

    def __post_init__(self) -> None:
        for field in ("subject", "description"):
            object.__setattr__(self, field, getattr(self, field).strip())
        if not 1 <= len(self.subject) <= 120:
            raise ValueError("Enter a subject of up to 120 characters.")
        if not 1 <= len(self.description) <= 1500:
            raise ValueError("Enter a description of up to 1,500 characters.")
        if self.product_area not in AREAS:
            raise ValueError("Select a supported product area.")

    @property
    def text(self) -> str:
        return f"{self.subject}\n{self.description}"


@dataclass(frozen=True)
class Candidate:
    ticket_id: str
    subject: str
    score: float


@dataclass(frozen=True)
class Decision:
    status: Status
    reason: str
    parent_ticket_id: str | None = None


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    report: Report
    decision: Decision
    candidates: tuple[Candidate, ...]
    created_at: str


@dataclass(frozen=True)
class Policy:
    review_score: float = 0.72
    duplicate_score: float = 0.84
    duplicate_margin: float = 0.05

    def __post_init__(self) -> None:
        if not 0 <= self.review_score < self.duplicate_score <= 1:
            raise ValueError("Review and duplicate thresholds must increase from 0 to 1.")
        if not 0 <= self.duplicate_margin <= 1:
            raise ValueError("The duplicate margin must be between 0 and 1.")

    @classmethod
    def from_env(cls) -> "Policy":
        return cls(
            float(os.getenv("QUEST_REVIEW_SCORE", str(cls.review_score))),
            float(os.getenv("QUEST_DUPLICATE_SCORE", str(cls.duplicate_score))),
            float(os.getenv("QUEST_DUPLICATE_MARGIN", str(cls.duplicate_margin))),
        )

    def decide(self, report: Report, candidates: tuple[Candidate, ...]) -> Decision:
        if len(report.description.split()) < 6:
            return Decision("needs_review", "The description is too short to identify the symptoms.")
        if not candidates or candidates[0].score < self.review_score:
            return Decision("open", "No open ticket in this product area cleared the review threshold.")

        best = candidates[0]
        has_clear_lead = len(candidates) == 1 or (
            best.score - candidates[1].score >= self.duplicate_margin
        )
        if best.score >= self.duplicate_score and has_clear_lead:
            return Decision("duplicate", "One open ticket is a strong semantic match.", best.ticket_id)
        return Decision("needs_review", "Related tickets exist, but the match is not decisive.")


class Store(Protocol):
    def get(self, request_id: UUID) -> Ticket | None: ...
    def search(self, report: Report) -> tuple[Candidate, ...]: ...
    def save(
        self,
        request_id: UUID,
        report: Report,
        decision: Decision,
        candidates: tuple[Candidate, ...],
    ) -> Ticket: ...


class TriageUnavailable(RuntimeError):
    """A read, search, or write operation could not be completed."""


class SubmissionConflict(ValueError):
    """A caller reused a submission ID with different ticket text."""


class Triage:
    def __init__(self, store: Store, policy: Policy) -> None:
        self.store = store
        self.policy = policy
        self.lock = Lock()

    def submit(self, request_id: UUID, report: Report) -> Ticket:
        started = perf_counter()
        with self.lock:
            operation = "retrieve"
            try:
                ticket = self.store.get(request_id)
                if ticket is not None:
                    if ticket.report != report:
                        raise SubmissionConflict("This submission ID already belongs to a different report.")
                else:
                    operation = "search"
                    candidates = self.store.search(report)
                    decision = self.policy.decide(report, candidates)
                    operation = "save"
                    ticket = self.store.save(request_id, report, decision, candidates)
            except SubmissionConflict:
                raise
            except Exception as exc:
                logger.error(
                    "triage_failed request_id=%s operation=%s error_type=%s elapsed_ms=%.1f",
                    request_id, operation, type(exc).__name__, (perf_counter() - started) * 1000,
                )
                raise TriageUnavailable("Quest could not confirm the ticket was saved. Retry the same submission.") from exc
        logger.info(
            "triage_completed request_id=%s status=%s elapsed_ms=%.1f",
            request_id, ticket.decision.status, (perf_counter() - started) * 1000,
        )
        return ticket
