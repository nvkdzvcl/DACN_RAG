"""Web chat answers in the background: the request returns before a slow model, the answer arrives later."""
import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.widget import COOKIE_PATH, _answer_slot, _attempts
from app.core import events
from app.db.migrations import migrate
from app.db.session import get_db
from app.main import app
from app.models.support import Conversation, Message
from app.rag.ollama import ProviderError
from app.services import answer_worker


class BackgroundAnswerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine('sqlite:///' + str(Path(directory.name) / 'bg.db'), connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)

        def db_session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = db_session
        self.addCleanup(app.dependency_overrides.clear)
        _attempts.clear()
        wait = patch.dict(os.environ, {'WIDGET_ANSWER_WAIT': '0'})  # never wait: model work always finishes later
        wait.start(); self.addCleanup(wait.stop)
        self.client = TestClient(app, headers={'X-CSRF-Protection': '1'})
        self.addCleanup(self.client.close)
        self.cid = self.client.post(COOKIE_PATH + '/session', json={'display_name': 'Khách'}).json()['conversation_id']
        self.entered, self.release = Event(), Event()

    def send(self, content='Bảo hành tính từ khi nào?'):
        return self.client.post(COOKIE_PATH + '/messages', json={'content': content, 'client_message_id': str(uuid4())})

    def slow(self, answer='Bảo hành tính từ ngày xuất hóa đơn.'):
        def model(*args, **kwargs):
            self.assertFalse(kwargs['db'].in_transaction())  # no SQLite transaction held while the model works
            self.entered.set()
            self.assertTrue(self.release.wait(8))
            if isinstance(answer, Exception):
                raise answer
            return {'answer': answer, 'grounded': False, 'citations': []}
        return patch('app.services.message_service.answer_question', side_effect=model)

    def finish(self):
        self.release.set()
        for _ in range(100):
            if not answer_worker.answering(self.cid):
                return
            Event().wait(0.05)
        self.fail('background answer did not finish')

    def ai_messages(self):
        with Session(self.engine) as db:
            return [m.content for m in db.query(Message).filter_by(conversation_id=self.cid, sender_type='ai')]

    def test_request_returns_before_the_model_and_the_answer_arrives_later(self):
        start = events.current()
        with self.slow():
            response = self.send()
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()['answering'])
            self.assertEqual([m['sender_type'] for m in response.json()['messages']], ['customer'])
            self.assertTrue(self.entered.wait(5))
            # One answer at a time, as before: the slot stays taken until the background answer is stored.
            self.assertEqual(self.send('Câu khác').status_code, 429)
            self.assertTrue(self.client.get(COOKIE_PATH + '/session').json()['answering'])
            self.finish()
        snapshot = self.client.get(COOKIE_PATH + '/session').json()
        self.assertFalse(snapshot['answering'])
        self.assertEqual([m['sender_type'] for m in snapshot['messages']], ['customer', 'ai'])
        self.assertEqual(self.ai_messages(), ['Bảo hành tính từ ngày xuất hóa đơn.'])
        self.assertIn(self.cid, events.changes_since(start)[1])  # the realtime stream tells the browser
        self.assertTrue(_answer_slot.acquire(blocking=False))
        _answer_slot.release()

    def test_provider_error_is_reported_and_the_slot_freed(self):
        with self.slow(ProviderError('Ollama chưa sẵn sàng.')):
            self.send()
            self.assertTrue(self.entered.wait(5))
            self.finish()
        snapshot = self.client.get(COOKIE_PATH + '/session').json()
        self.assertTrue(snapshot['answer_error'])
        self.assertEqual(self.ai_messages(), [])
        self.assertTrue(_answer_slot.acquire(blocking=False))
        _answer_slot.release()

    def test_handoff_while_answering_drops_the_late_answer(self):
        with self.slow('Late AI'):
            self.send()
            self.assertTrue(self.entered.wait(5))
            handoff = self.client.post(COOKIE_PATH + '/handoff', json={'client_message_id': str(uuid4())})
            self.assertEqual(handoff.json()['status'], 'handoff_requested')
            self.finish()
        self.assertEqual(self.ai_messages(), [])
        with Session(self.engine) as db:
            self.assertEqual(db.get(Conversation, self.cid).status, 'handoff_requested')

    def test_fast_answers_still_come_back_in_the_same_response(self):
        with patch.dict(os.environ, {'WIDGET_ANSWER_WAIT': '5'}), \
                patch('app.services.message_service.answer_question',
                      return_value={'answer': 'Nhanh.', 'grounded': False, 'citations': []}):
            data = self.send().json()
        self.assertFalse(data['answering'])
        self.assertEqual([m['content'] for m in data['messages'] if m['sender_type'] == 'ai'], ['Nhanh.'])


if __name__ == '__main__':
    unittest.main()
