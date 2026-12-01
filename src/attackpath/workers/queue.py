import asyncio

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings


def redis_settings(url: str) -> RedisSettings:
    return RedisSettings.from_dsn(url)


async def enqueue_items(redis: ArqRedis, item_ids: list[int]) -> int:
    queued = 0
    for item_id in item_ids:
        job = await redis.enqueue_job("ingest_document", item_id, _job_id=f"ingest-{item_id}")
        queued += job is not None
    return queued


class IngestQueue:
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self._pool: ArqRedis | None = None
        self._pool_lock = asyncio.Lock()

    async def put(self, item_ids: list[int]) -> None:
        if self._pool is None:
            async with self._pool_lock:
                if self._pool is None:
                    self._pool = await create_pool(redis_settings(self.redis_url))
        await enqueue_items(self._pool, item_ids)

    async def close(self) -> None:
        if self._pool is not None:
            pool, self._pool = self._pool, None
            await pool.aclose()
