"""Realtime change notifications (Server-Sent Events) for the staff inbox and the customer chat.

Every committed SQLAlchemy session that touched a conversation, its messages, tickets, notes or events
publishes the conversation IDs. Browsers listen on an SSE stream and reload through the normal APIs,
so the stream never carries message content or bypasses permission checks: it only says "conversation
X changed". The bus lives in this process (one API replica, see docs/DEPLOY_VERCEL_RAILWAY.md);
commits from worker threads (Telegram, request threadpool) are handed to the event loop thread-safely.
Clients keep polling slowly as a fallback, so a missed notification only delays an update.
"""
import asyncio
import json
import threading

from sqlalchemy import event
from sqlalchemy.orm import Session
from sqlalchemy.orm.util import identity_key

from app.models.support import Conversation, Message, TelegramDelivery

STREAM_SECONDS = 50     # reconnect before proxies (Vercel waits 120 s) cut a long response
HEARTBEAT_SECONDS = 15  # comment line so idle connections are not dropped
_loop = None
_signal = None
_seq = 0
_recent = []            # (seq, frozenset of conversation IDs), newest last
_lock = threading.Lock()
KEEP = 500


def bind(loop):
    """Called at startup on the server event loop; before that, publishing is a no-op (CLI, tests)."""
    global _loop, _signal
    _loop, _signal = loop, asyncio.Event()


def unbind():
    global _loop, _signal
    _loop = _signal = None


def _wake():
    global _signal
    if _signal is not None:
        old, _signal = _signal, asyncio.Event()
        old.set()


def publish(ids):
    global _seq
    if not ids:
        return
    with _lock:
        _seq += 1
        _recent.append((_seq, frozenset(ids)))
        del _recent[:-KEEP]
    loop = _loop
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_wake)


def changes_since(seq):
    """(latest seq, set of conversation IDs changed after seq); None as IDs if seq fell out of the buffer."""
    with _lock:
        latest = _seq
        if seq >= latest:
            return latest, set()
        if not _recent or _recent[0][0] > seq + 1:
            return latest, None
        changed = set()
        for item_seq, ids in _recent:
            if item_seq > seq:
                changed |= ids
        return latest, changed


def current():
    with _lock:
        return _seq


@event.listens_for(Session, 'after_flush')
def _collect(session, flush_context):
    ids = session.info.setdefault('changed_conversations', set())
    for item in (*session.new, *session.dirty, *session.deleted):
        if isinstance(item, Conversation):
            ids.add(item.id)
        elif isinstance(item, TelegramDelivery):
            # Delivery ticks in the inbox: the message is normally loaded already; never query inside a flush.
            message = session.identity_map.get(identity_key(Message, item.message_id))
            if message is not None:
                ids.add(message.conversation_id)
        else:
            conversation_id = getattr(item, 'conversation_id', None)
            if isinstance(conversation_id, str):
                ids.add(conversation_id)


@event.listens_for(Session, 'after_commit')
def _commit(session):
    publish(session.info.pop('changed_conversations', None))


@event.listens_for(Session, 'after_soft_rollback')
def _rollback(session, previous_transaction):
    session.info.pop('changed_conversations', None)


async def stream(allowed, is_valid=lambda: True):
    """SSE body. allowed(ids) -> ids this client may hear about (empty set: nothing to send); it must not
    touch the database. is_valid() (may read the DB) is re-checked before each notification, so an ended
    session stops receiving."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + STREAM_SECONDS
    seq = current()
    yield 'retry: 3000\n\n'
    yield 'event: ready\ndata: {}\n\n'
    while loop.time() < deadline:
        signal = _signal
        timeout = min(HEARTBEAT_SECONDS, deadline - loop.time())
        if signal is None:
            await asyncio.sleep(timeout)
        else:
            try:
                await asyncio.wait_for(signal.wait(), timeout)
            except asyncio.TimeoutError:
                pass
        seq, changed = changes_since(seq)
        visible = {'*'} if changed is None else allowed(changed) if changed else set()
        if not visible:
            yield ': ping\n\n'
            continue
        # The session may have ended since the stream opened; the check reads the DB, so off the event loop.
        if not await asyncio.to_thread(is_valid):
            return
        if changed is None:  # too many changes to list: the client reloads everything
            yield 'event: change\ndata: {"all": true}\n\n'
        else:
            yield f'event: change\ndata: {json.dumps({"conversations": sorted(visible)})}\n\n'
