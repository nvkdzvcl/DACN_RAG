"""Realtime: committed changes publish conversation IDs; SSE streams filter them per client."""
import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.widget import _attempts
from app.core import events
from app.core.auth import COOKIE_NAME, token_hash
from app.db.migrations import migrate
from app.db.session import get_db
from app.main import app
from app.models.support import AuthSession, Conversation, Customer, Message, User


def changes(body):
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith('data: {"')]


class RealtimeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine('sqlite:///' + str(Path(directory.name) / 'live.db'), connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)
        with Session(self.engine) as db:
            db.add(User(id='agent', username='agent', display_name='agent', role='agent', password_hash='unused'))
            db.add(Customer(id='other-customer', display_name='Khác'))
            db.flush()
            db.add(AuthSession(token_hash=token_hash('agent'), user_id='agent', expires_at=int(time.time()) + 300))
            db.add(Conversation(id='other', customer_id='other-customer', channel='website'))
            db.commit()

        def db_session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = db_session
        self.addCleanup(app.dependency_overrides.clear)
        _attempts.clear()
        old = events.STREAM_SECONDS, events.HEARTBEAT_SECONDS
        events.STREAM_SECONDS, events.HEARTBEAT_SECONDS = 1.2, 0.2
        self.addCleanup(lambda: setattr(events, 'STREAM_SECONDS', old[0]) or setattr(events, 'HEARTBEAT_SECONDS', old[1]))

    def add_message(self, conversation_id, delay=0.0):
        def run():
            time.sleep(delay)
            with Session(self.engine) as db:
                db.add(Message(id=str(uuid4()), conversation_id=conversation_id, sender_type='agent', content='Xin chào'))
                db.commit()
        thread = threading.Thread(target=run)
        thread.start()
        return thread

    def test_commit_publishes_conversation_ids_and_rollback_does_not(self):
        start = events.current()
        self.add_message('other').join()
        latest, changed = events.changes_since(start)
        self.assertEqual(changed, {'other'})
        with Session(self.engine) as db:
            db.add(Message(id=str(uuid4()), conversation_id='other', sender_type='agent', content='Bỏ'))
            db.flush()
            db.rollback()
        self.assertEqual(events.changes_since(latest), (latest, set()))
        # A client that fell behind the buffer is told to reload everything.
        for i in range(events.KEEP + 1):
            events.publish({f'x{i}'})
        self.assertIsNone(events.changes_since(latest)[1])

    def test_stream_wakes_on_publish_from_another_thread(self):
        async def run():
            events.bind(asyncio.get_running_loop())
            try:
                threading.Timer(0.1, events.publish, args=[{'a', 'b'}]).start()
                started = time.monotonic()
                parts = []
                async for part in events.stream(lambda ids: ids & {'a'}):
                    parts.append(part)
                    if part.startswith('event: change'):
                        return parts, time.monotonic() - started
            finally:
                events.unbind()
        parts, waited = asyncio.run(run())
        self.assertEqual(changes(''.join(parts)), [{'conversations': ['a']}])
        self.assertLess(waited, events.HEARTBEAT_SECONDS + 0.15)  # woken by the publish, not by the timeout

    def test_customer_stream_only_hears_its_own_conversation(self):
        guest = TestClient(app, headers={'X-CSRF-Protection': '1'}); self.addCleanup(guest.close)
        mine = guest.post('/api/v1/widget/session', json={'display_name': 'Khách'}).json()['conversation_id']
        writers = [self.add_message('other', 0.3), self.add_message(mine, 0.5)]
        response = guest.get('/api/v1/widget/events')
        for writer in writers:
            writer.join()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers['content-type'].startswith('text/event-stream'))
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertIn('retry: 3000', response.text)
        self.assertEqual(changes(response.text), [{'conversations': [mine]}])
        # Ending the chat stops notifications for the old conversation.
        guest.delete('/api/v1/widget/session')
        self.assertEqual(TestClient(app).get('/api/v1/widget/events').status_code, 401)

    def test_staff_stream_hears_every_conversation_and_needs_a_session(self):
        self.assertEqual(TestClient(app).get('/api/v1/events/inbox').status_code, 401)
        staff = TestClient(app); self.addCleanup(staff.close)
        staff.cookies.set(COOKIE_NAME, 'agent', path='/api')
        writer = self.add_message('other', 0.3)
        response = staff.get('/api/v1/events/inbox')
        writer.join()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(changes(response.text), [{'conversations': ['other']}])


if __name__ == '__main__':
    unittest.main()
