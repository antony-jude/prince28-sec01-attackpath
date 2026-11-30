import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from attackpath.db.ingest_jobs import IngestRepository
from attackpath.db.llm_calls import UsageRepository
from attackpath.db.repository import DocumentRepository
from attackpath.llm.gateway import LLMGateway
from attackpath.workers.queue import IngestQueue


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


async def check_db(request: Request) -> bool:
    try:
        async with request.app.state.session_factory() as session:
            await session.execute(text("select 1"))
        return True
    except Exception:
        return False


SessionDependency = Annotated[AsyncSession, Depends(get_session)]


def get_repository(session: SessionDependency) -> DocumentRepository:
    return DocumentRepository(session)


def get_gateway(request: Request) -> LLMGateway:
    return request.app.state.gateway


def get_usage_repository(session: SessionDependency) -> UsageRepository:
    return UsageRepository(session)


def get_ingest_repository(session: SessionDependency) -> IngestRepository:
    return IngestRepository(session)


def get_queue(request: Request) -> IngestQueue:
    return request.app.state.ingest_queue


def get_manifest(request: Request) -> list[dict]:
    path = request.app.state.settings.manifest_file
    if not path.exists():
        return []
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


async def require_admin(request: Request) -> None:
    from fastapi import HTTPException

    expected = request.app.state.settings.admin_token
    if expected and request.headers.get("X-Admin-Token") != expected:
        raise HTTPException(status_code=401, detail="Invalid admin token")


GatewayDep = Annotated[LLMGateway, Depends(get_gateway)]
UsageDep = Annotated[UsageRepository, Depends(get_usage_repository)]
IngestRepoDep = Annotated[IngestRepository, Depends(get_ingest_repository)]
QueueDep = Annotated[IngestQueue, Depends(get_queue)]
ManifestDep = Annotated[list[dict], Depends(get_manifest)]
