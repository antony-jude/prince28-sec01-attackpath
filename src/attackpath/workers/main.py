from attackpath.config import get_settings
from attackpath.workers.ingest import ingest_document

try:
    from arq.connections import RedisSettings
except ImportError:  # local unit tests can import the module without optional worker deps
    RedisSettings = None


class WorkerSettings:
    functions = [ingest_document]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url) if RedisSettings else None


def create_worker_settings():
    return WorkerSettings()
