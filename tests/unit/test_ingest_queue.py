from attackpath.workers import queue


async def test_ingest_queue_enqueues_arq_jobs_and_closes_pool(monkeypatch):
    class FakePool:
        def __init__(self):
            self.jobs = []
            self.closed = False

        async def enqueue_job(self, name, item_id, *, _job_id):
            self.jobs.append((name, item_id, _job_id))
            return object()

        async def aclose(self):
            self.closed = True

    pool = FakePool()
    settings_seen = []

    async def fake_create_pool(settings):
        settings_seen.append(settings)
        return pool

    monkeypatch.setattr(queue, "create_pool", fake_create_pool)
    ingest_queue = queue.IngestQueue("redis://localhost:6379")

    await ingest_queue.put([12, 34])
    await ingest_queue.close()

    assert len(settings_seen) == 1
    assert pool.jobs == [
        ("ingest_document", 12, "ingest-12"),
        ("ingest_document", 34, "ingest-34"),
    ]
    assert pool.closed
