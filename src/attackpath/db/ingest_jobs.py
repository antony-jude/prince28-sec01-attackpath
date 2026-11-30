import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from attackpath.db.models import Document, IngestItem, IngestJob, ParseFailure


class IngestRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def known_ids(self) -> set[str]:
        document_ids = await self.session.scalars(
            select(Document.external_id).where(Document.doc_type != "record")
        )
        failure_hashes = await self.session.scalars(select(ParseFailure.sha256))
        return {row for row in document_ids if row} | {
            "parsed-" + digest[:32] for digest in failure_hashes if digest
        }

    async def create(self, records: list[dict]) -> tuple[str, list[int]]:
        job = IngestJob(id=uuid.uuid4().hex, requested=len(records))
        self.session.add(job)
        await self.session.flush()
        items = [IngestItem(job_id=job.id, record=row) for row in records]
        self.session.add_all(items)
        await self.session.commit()
        return job.id, [item.id for item in items]

    async def progress(self, job_id: str) -> dict | None:
        job = await self.session.get(IngestJob, job_id)
        if not job:
            return None
        counts = {status: 0 for status in ("queued", "running", "done", "skipped", "failed")}
        pages = 0
        # Explicitly load the children; lazy-loading a relationship is not
        # supported from an async SQLAlchemy context (it raises MissingGreenlet).
        items = list(
            await self.session.scalars(select(IngestItem).where(IngestItem.job_id == job_id))
        )
        for item in items:
            counts[item.status] = counts.get(item.status, 0) + 1
            pages += item.pages
        finished = counts["queued"] == 0 and counts["running"] == 0
        dead_letter = [
            {
                "id": item.id,
                "job_id": item.job_id,
                "record": item.record,
                "error": item.error,
                "attempts": item.attempts,
            }
            for item in items
            if item.status == "failed"
        ]
        return {
            "job_id": job.id,
            "requested": job.requested,
            "status": "finished" if finished else "running",
            "counts": counts,
            # Keep the flat counters for callers of the original API shape.
            **counts,
            "pages": pages,
            "dead_letter": dead_letter,
        }

    async def open_item_ids(self) -> list[int]:
        """Return items that are still eligible for worker delivery/retry."""
        rows = await self.session.scalars(
            select(IngestItem.id)
            .where(IngestItem.status.in_(("queued", "running")))
            .order_by(IngestItem.id)
        )
        return list(rows)

    async def dead_letter(self, limit=50) -> list[dict]:
        rows = await self.session.scalars(
            select(IngestItem)
            .where(IngestItem.status == "failed")
            .order_by(IngestItem.id.desc())
            .limit(limit)
        )
        return [
            {
                "id": item.id,
                "job_id": item.job_id,
                "record": item.record,
                "error": item.error,
                "attempts": item.attempts,
            }
            for item in rows
        ]

    async def failed_records(self) -> list[dict]:
        rows = await self.session.scalars(select(IngestItem).where(IngestItem.status == "failed"))
        return [item.record for item in rows]
