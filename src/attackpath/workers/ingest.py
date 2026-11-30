from pathlib import Path

from sqlalchemy import select

from attackpath.db.models import Document, IngestItem
from attackpath.ingest.parse import ParseError, parse_file
from attackpath.ingest.store import document_id, save_failure, save_parsed


def plan(
    records: list[dict], done_ids: set[str], *, source: str = "", limit: int = 0
) -> list[dict]:
    todo, seen = [], set(done_ids)
    for record in records:
        if record.get("status") != "downloaded" or (source and record.get("source") != source):
            continue
        key = document_id(record["sha256"])
        if key in seen:
            continue
        seen.add(key)
        todo.append(record)
    return todo[:limit] if limit else todo


async def ingest_document(ctx: dict, item_id: int) -> str:
    """Process one local manifest item with hash-based idempotency."""
    async with ctx["sessionmaker"]() as session:
        item = await session.get(IngestItem, item_id)
        if item is None or item.status not in {"queued", "running"}:
            return "ignored"
        item.status = "running"
        item.attempts += 1
        await session.commit()
        record = dict(item.record)
        path = Path(record["path"])
        if not path.exists():
            item.status = "failed"
            item.error = "download unavailable: source file is not present locally"
            await session.commit()
            return item.status
        existing = await session.scalar(
            select(Document).where(Document.external_id == document_id(record["sha256"]))
        )
        if existing is not None:
            item.status = "skipped"
            item.pages = int(existing.metadata_.get("pages", 0))
            await session.commit()
            return item.status
        try:
            parsed = parse_file(path)
            await save_parsed(session, path, parsed, root=Path.cwd(), source=record)
            item.pages = len(parsed.pages)
            item.status = "done"
        except ParseError as error:
            await save_failure(session, path, error, root=Path.cwd(), source=record)
            item.status = "failed"
            item.error = f"parse: {error.reason}"
        await session.commit()
        return item.status
