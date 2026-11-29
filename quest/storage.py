"""Qdrant storage and the CPU embedding adapter."""

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from fastembed import TextEmbedding
from qdrant_client import QdrantClient, models

from quest.triage import Candidate, Decision, Report, Ticket

COLLECTION = "tickets_v1"
MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384


class Embedder(Protocol):
    def embed(self, text: str) -> list[float]: ...


class LocalEmbedder:
    def __init__(self, cache_dir: Path) -> None:
        self.model = TextEmbedding(MODEL, cache_dir=str(cache_dir), threads=2)

    def embed(self, text: str) -> list[float]:
        return next(self.model.embed([text])).tolist()


class QdrantStore:
    def __init__(self, client: QdrantClient, embedder: Embedder, dimensions: int = DIMENSIONS) -> None:
        self.client = client
        self.embedder = embedder
        if not self.client.collection_exists(COLLECTION):
            self.client.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(size=dimensions, distance=models.Distance.COSINE),
            )

    def get(self, request_id: UUID) -> Ticket | None:
        points = self.client.retrieve(COLLECTION, ids=[str(request_id)], with_payload=True)
        return self._read_ticket(points[0].payload or {}) if points else None

    def search(self, report: Report, score_threshold: float | None = None) -> tuple[Candidate, ...]:
        response = self.client.query_points(
            COLLECTION,
            query=self.embedder.embed(report.text),
            query_filter=models.Filter(must=[
                models.FieldCondition(key="decision.status", match=models.MatchValue(value="open")),
                models.FieldCondition(
                    key="report.product_area", match=models.MatchValue(value=report.product_area),
                ),
            ]),
            with_payload=True,
            limit=3,
            score_threshold=score_threshold,
        )
        return tuple(
            Candidate(point.payload["ticket_id"], point.payload["report"]["subject"], point.score)
            for point in response.points
            if point.payload is not None
        )

    def save(
        self,
        request_id: UUID,
        report: Report,
        decision: Decision,
        candidates: tuple[Candidate, ...],
    ) -> Ticket:
        return self._write(request_id, f"Q-{request_id.hex}", report, decision, candidates)

    def seed(self, ticket_id: str, report: Report, *, status: str = "open") -> None:
        seed_id = uuid5(NAMESPACE_URL, f"quest:seed:v1:{ticket_id}")
        if self.get(seed_id) is not None:
            return
        if status not in ("open", "needs_review"):
            raise ValueError("Seed tickets must be open or awaiting review.")
        self._write(seed_id, ticket_id, report, Decision(status, "Synthetic reference ticket."), ())

    def reopen_duplicate(self, request_id: UUID) -> None:
        ticket = self.get(request_id)
        if ticket is None or ticket.decision.status != "duplicate":
            raise ValueError("Select a saved duplicate ticket.")
        self.client.set_payload(
            COLLECTION,
            payload={"decision": asdict(Decision("open", "Reopened by a reviewer."))},
            points=[str(request_id)],
            wait=True,
        )

    def recent(self, limit: int = 25) -> list[Ticket]:
        # Qdrant local mode is sized for a small demo. Paginate so the newest
        # results are correct even when IDs sort before older submissions.
        rows = []
        offset = None
        while True:
            points, offset = self.client.scroll(
                COLLECTION, limit=100, offset=offset, with_payload=True,
            )
            rows.extend(self._read_ticket(point.payload or {}) for point in points)
            if offset is None:
                return sorted(rows, key=lambda row: row.created_at, reverse=True)[:limit]

    def _write(
        self,
        request_id: UUID,
        ticket_id: str,
        report: Report,
        decision: Decision,
        candidates: tuple[Candidate, ...],
    ) -> Ticket:
        ticket = Ticket(
            ticket_id, report, decision, candidates, datetime.now(UTC).isoformat(timespec="microseconds"),
        )
        self.client.upsert(
            COLLECTION,
            points=[models.PointStruct(
                id=str(request_id), vector=self.embedder.embed(report.text), payload={**asdict(ticket), "text": report.text},
            )],
            wait=True,
        )
        return ticket

    @staticmethod
    def _read_ticket(payload: dict[str, Any]) -> Ticket:
        return Ticket(
            ticket_id=payload["ticket_id"],
            report=Report(**payload["report"]),
            decision=Decision(**payload["decision"]),
            candidates=tuple(Candidate(**candidate) for candidate in payload["candidates"]),
            created_at=payload["created_at"],
        )
