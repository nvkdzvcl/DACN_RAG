"""SSE endpoints: "conversation X changed" for staff (all conversations) and for a customer chat (its own).

Authentication happens once with a short database session that is closed before streaming, so a
connected browser never holds a pooled connection. The stream ends after events.STREAM_SECONDS and
EventSource reconnects, which re-checks the cookie.
"""
import time
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.widget import find_session
from app.core import events
from app.core.auth import require_staff
from app.db.session import get_db

router = APIRouter(tags=['realtime'])
HEADERS = {'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'}


@contextmanager
def short_db(request):
    """A database session for one check, honouring test overrides of get_db."""
    provider = request.app.dependency_overrides.get(get_db, get_db)
    generator = provider()
    try:
        yield next(generator)
    finally:
        generator.close()


@router.get('/api/v1/events/inbox')
def inbox_events(request: Request):
    with short_db(request) as db:
        require_staff(request, db)
    # Staff see every conversation in the inbox, so every change is relevant.
    return StreamingResponse(events.stream(lambda ids: ids), media_type='text/event-stream', headers=HEADERS)


@router.get('/api/v1/widget/events')
def widget_events(request: Request):
    with short_db(request) as db:
        session = find_session(request, db)
        if session is None:
            raise HTTPException(401, 'Phiên trò chuyện đã hết hạn. Vui lòng bắt đầu phiên mới.')
        conversation_id, key, model = session.conversation_id, session.token_hash, type(session)

    def still_valid():
        # Ending the chat or signing out removes or moves the session: stop telling this browser anything.
        with short_db(request) as db:
            current = db.get(model, key)
            return current is not None and current.expires_at > int(time.time()) and current.conversation_id == conversation_id

    return StreamingResponse(events.stream(lambda ids: ids & {conversation_id}, still_valid),
                             media_type='text/event-stream', headers=HEADERS)
