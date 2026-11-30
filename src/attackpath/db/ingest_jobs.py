import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from attackpath.db.models import Document, IngestItem, IngestJob


class IngestRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def known_ids(self) -> set[str]:
        rows = await self.session.scalars(
            select(Document.external_id).where(Document.doc_type != "record")
        )
        return {row for row in rows if row}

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
        for item in job.items:
            counts[item.status] = counts.get(item.status, 0) + 1
            pages += item.pages
        return {"job_id": job.id, "requested": job.requested, **counts, "pages": pages}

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
