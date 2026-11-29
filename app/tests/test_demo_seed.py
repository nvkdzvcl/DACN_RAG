"""Demo seed for docker compose: accounts, catalogue, orders, policies; idempotent and opt-in."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import demo_seed
from app.api.widget import _attempts
from app.db.migrations import migrate
from app.db.session import get_db
from app.main import app
from app.models.support import CustomerAccount, KnowledgeDocument, Order, Product, User


class DemoSeedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.engine = create_engine(f"sqlite:///{self.root / 'seed.db'}", connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)
        env = patch.dict(os.environ, {'DEMO_ADMIN_PASSWORD': 'Admin@Demo2026', 'DEMO_AGENT_PASSWORD': 'Agent@Demo2026',
                                      'DEMO_CUSTOMER_PASSWORD': 'Khach@Demo2026', 'DEMO_CUSTOMER_EMAIL': 'khachhang@example.com',
                                      'KNOWLEDGE_PATH': str(self.root / 'kb')})
        env.start(); self.addCleanup(env.stop)
        _attempts.clear()

    def seed(self):
        with Session(self.engine) as db:
            customer = demo_seed.seed_accounts(db)
            return customer, demo_seed.seed_products(db), demo_seed.seed_orders(db, customer)

    def test_seed_is_idempotent_and_accounts_can_sign_in(self):
        customer, products, orders = self.seed()
        self.assertEqual((products, orders), (24, 3))
        self.assertEqual(self.seed()[1:], (0, 0))
        with Session(self.engine) as db:
            self.assertEqual(sorted(u.username for u in db.query(User)), ['admin', 'agent'])
            self.assertEqual(db.query(Product).count(), 24)
            self.assertTrue(db.query(CustomerAccount).filter_by(email='khachhang@example.com').one().email_verified)
            orders = db.query(Order).filter_by(customer_id=customer).all()
            self.assertEqual(sorted(o.status for o in orders), ['delivered', 'processing', 'shipping'])
            self.assertTrue(all(o.address and o.phone == '0912345678' for o in orders))

        def db_session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = db_session
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app, headers={'X-CSRF-Protection': '1'}); self.addCleanup(client.close)
        self.assertEqual(client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'Admin@Demo2026'}).status_code, 200)
        customer_login = client.post('/api/v1/widget/account/login', json={'email': 'khachhang@example.com', 'password': 'Khach@Demo2026'})
        self.assertEqual(customer_login.status_code, 200, customer_login.text)
        self.assertEqual(len(client.get('/api/v1/widget/orders').json()['orders']), 3)

    def test_old_demo_order_ids_are_renamed_so_the_chat_can_read_them(self):
        from app.services.order_service import ORDER_PATTERN
        customer, _, _ = self.seed()
        with Session(self.engine) as db:
            db.query(Order).filter_by(id='DHDEMO0002').update({'id': 'DH-DEMO-0002'})
            db.commit()
            demo_seed.seed_orders(db, customer)
            self.assertIsNotNone(db.get(Order, 'DHDEMO0002'))
            self.assertIsNone(db.get(Order, 'DH-DEMO-0002'))
        for order_id in ('DHDEMO0001', 'DHDEMO0002', 'DHDEMO0003'):
            self.assertEqual([m.group() for m in ORDER_PATTERN.finditer(f'Kiểm tra đơn hàng #{order_id}')], [order_id])

    def test_accounts_need_their_password_variable_and_seeding_is_opt_in(self):
        with patch.dict(os.environ, {'DEMO_ADMIN_PASSWORD': '', 'DEMO_CUSTOMER_PASSWORD': ''}):
            with Session(self.engine) as db:
                self.assertIsNone(demo_seed.seed_accounts(db))
                self.assertEqual([u.username for u in db.query(User)], ['agent'])
        with patch.dict(os.environ, {'DEMO_SEED': ''}):
            self.assertIsNone(demo_seed.start())

    def test_policies_are_uploaded_once_and_failed_ones_retried(self):
        vectors = []
        with patch('app.services.document_service.embed', side_effect=lambda texts: [[0.1] * 4 for _ in texts]), \
                patch('app.services.document_service.vector_store') as store:
            store.upsert.side_effect = lambda batch, embeddings: vectors.extend(batch)
            with Session(self.engine) as db:
                self.assertEqual(demo_seed.seed_knowledge(db), 12)
                self.assertEqual(demo_seed.seed_knowledge(db), 0)
                record = db.query(KnowledgeDocument).first()
                record.status = 'failed'
                db.commit()
                self.assertEqual(demo_seed.seed_knowledge(db), 1)
                self.assertEqual(db.query(KnowledgeDocument).filter_by(status='indexed').count(), 12)
        self.assertTrue(vectors)


if __name__ == '__main__':
    unittest.main()
