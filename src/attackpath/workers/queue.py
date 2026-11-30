import asyncio


class IngestQueue:
    """Small queue abstraction; Redis can replace this without changing API code."""

    def __init__(self, redis_url: str = ""):
        self.items: asyncio.Queue[int] = asyncio.Queue()

    async def put(self, item_ids: list[int]) -> None:
        for item_id in item_ids:
            await self.items.put(item_id)

    async def get(self) -> int:
        return await self.items.get()

    def task_done(self) -> None:
        self.items.task_done()
