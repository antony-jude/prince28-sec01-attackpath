from attackpath.ingest.store import document_id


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
    """Process one queued item; full fetch/parse/extract is added by the worker service."""
    async with ctx["sessionmaker"]() as session:
        from attackpath.db.models import IngestItem

        item = await session.get(IngestItem, item_id)
        if item is None or item.status not in {"queued", "running"}:
            return "ignored"
        item.status = "running"
        item.attempts += 1
        await session.commit()
        item.status = "skipped"
        item.error = "worker pipeline pending source fetch"
        await session.commit()
        return item.status
