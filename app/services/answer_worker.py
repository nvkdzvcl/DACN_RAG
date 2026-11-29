"""Background AI answers for the web chat.

The widget request saves the customer message, starts the model work here and waits at most
WIDGET_ANSWER_WAIT seconds (default 25). A fast answer (GPU, tests) still comes back in the same
response; a slow one (CPU hosting) returns "answering" and reaches the browser through the realtime
stream when it is stored, so no request ever runs into a proxy timeout (Vercel stops at 120 s).
One answer runs at a time, the same limit the widget always had; the worker uses its own session.
"""
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from app.core import events

log = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='web-answer')
_lock = threading.Lock()
_running = {}  # conversation_id -> Job
_errors = {}   # conversation_id -> message for the last background answer that failed


class Job:
    def __init__(self, conversation_id):
        self.conversation_id = conversation_id
        self.done = threading.Event()
        self.result = None


def wait_seconds():
    try:
        return max(0.0, float(os.getenv('WIDGET_ANSWER_WAIT', '25')))
    except ValueError:
        return 25.0


def answering(conversation_id):
    with _lock:
        return conversation_id in _running


def last_error(conversation_id):
    with _lock:
        return _errors.get(conversation_id)


def start(conversation_id, work, open_session, release=None):
    """Runs work(db) in the worker with a session from open_session(); returns the Job to wait on."""
    job = Job(conversation_id)
    with _lock:
        _running[conversation_id] = job
        _errors.pop(conversation_id, None)

    def run():
        try:
            with open_session() as db:
                try:
                    job.result = work(db)
                except Exception:
                    db.rollback()
                    log.exception('Background answer failed for conversation %s', conversation_id)
                    job.result = {'ai_error': 'AI chưa trả lời được tin nhắn này.'}
        finally:
            with _lock:
                if _running.get(conversation_id) is job:
                    del _running[conversation_id]
                if job.result and job.result.get('ai_error'):
                    _errors[conversation_id] = job.result['ai_error']
            if release:
                release()
            job.done.set()
            # Also when nothing was stored (provider error, newer message): the widget stops showing "answering".
            events.publish({conversation_id})

    _executor.submit(run)
    return job
