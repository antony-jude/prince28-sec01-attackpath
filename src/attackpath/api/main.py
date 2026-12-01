import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from attackpath.api.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from attackpath.api.middleware import install_request_middleware
from attackpath.api.routes.chat import PROMPT_VERSION, load_prompt
from attackpath.api.routes.chat import router as chat_router
from attackpath.api.routes.documents import router as documents_router
from attackpath.api.routes.health import router as health_router
from attackpath.api.routes.ingest import router as ingest_router
from attackpath.config import Settings, get_settings
from attackpath.db.llm_calls import record_call
from attackpath.db.session import make_engine, make_sessionmaker
from attackpath.llm.gateway import build_gateway
from attackpath.logging_setup import configure_logging
from attackpath.workers.queue import IngestQueue

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(app_settings)
        app.state.engine = engine
        app.state.session_factory = make_sessionmaker(engine)
        logger.info("database pool initialized", extra={"pool_status": str(engine.pool.status())})
        try:
            yield
        finally:
            await app.state.ingest_queue.close()
            logger.info("database pool disposing", extra={"pool_status": str(engine.pool.status())})
            await engine.dispose()

    configure_logging(app_settings.log_level)
    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.settings = app_settings
    app.state.system_prompt = load_prompt(app_settings.prompts_dir, PROMPT_VERSION)
    app.state.ingest_queue = IngestQueue(app_settings.redis_url)

    async def recorder(row):
        async with app.state.session_factory() as session:
            await record_call(session, row)

    app.state.gateway = build_gateway(app_settings, recorder=recorder)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
    install_request_middleware(app)
    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(chat_router, prefix="/v1")
    app.include_router(ingest_router)
    return app
