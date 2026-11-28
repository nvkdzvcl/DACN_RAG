from contextlib import asynccontextmanager
import asyncio
import os
from pathlib import Path
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from app.api.routes import router
from app.db.session import engine
from app.api.documents import router as document_router
from app.api.chunks import router as chunks_router
from app.api.search import router as search_router
from app.api.answer import router as answer_router
from app.api.orders import router as orders_router
from app.api.seed import router as seed_router
from app.api.process import router as process_router
from app.api.inbox import router as inbox_router
from app.api.auth import router as auth_router
from app.api.widget import router as widget_router
from app.api.customer_auth import router as customer_auth_router
from app.api.workspace import router as workspace_router
from app.api.readiness import router as readiness_router
from app.api.live import router as live_router
from app.core import events
from app.core.auth import require_admin, require_staff
from app.db.migrations import migrate
from app.rag.ollama import ProviderError
from app.rag.vector_store import vector_store
from app.telegram import start_telegram
from app.api.backups import router as backups_router
from app.services import auto_backup
from app import demo_seed
from app.core.proxy import allowed

@asynccontextmanager
async def lifespan(app):
    migrate(engine)
    backups = auto_backup.start()  # first check one minute after startup
    with engine.begin() as connection:
        connection.execute(text("UPDATE knowledge_documents SET status = 'failed', index_version = NULL, error_message = 'Xử lý bị gián đoạn. Hãy lập chỉ mục lại.' WHERE status = 'processing'"))
    demo_seed.start()  # DEMO_SEED=true only: accounts, catalogue, orders, then policies once Ollama is up
    events.bind(asyncio.get_running_loop())
    telegram = start_telegram()
    try:
        yield
    finally:
        events.unbind()
        if telegram:
            telegram[0].set()
            await asyncio.to_thread(telegram[1].join)
        if backups:
            backups[0].set()
            await asyncio.to_thread(backups[1].join, 30)
        vector_store.close()

app = FastAPI(title="AI Customer Support Platform", version="0.1.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(live_router)
app.include_router(widget_router)
app.include_router(customer_auth_router)
app.include_router(workspace_router)
for staff_router in (router, document_router, chunks_router, search_router, answer_router, orders_router, process_router, inbox_router, readiness_router):
    app.include_router(staff_router, dependencies=[Depends(require_staff)])
for admin_router in (seed_router, backups_router):
    app.include_router(admin_router, dependencies=[Depends(require_admin)])


@app.middleware('http')
async def proxy_only(request: Request, call_next):
    # With ORIGIN_SECRET set, only the frontend proxy (and the platform health check) may call the API.
    if not allowed(request):
        return JSONResponse(status_code=403, content={'detail': 'Forbidden'})
    return await call_next(request)


@app.exception_handler(ProviderError)
def provider_error(request: Request, exc: ProviderError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "customer-support-api"}


if os.getenv('SERVE_FRONTEND', '').lower() == 'true':
    from app.web import mount_frontend
    mount_frontend(app, Path(__file__).resolve().parent.parent / 'frontend' / 'dist')
