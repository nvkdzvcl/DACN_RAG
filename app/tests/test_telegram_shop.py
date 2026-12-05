"""Telegram shop: product detail, Mua ngay, quantity, stock, VietQR order message; payment settings API."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.auth import COOKIE_NAME, token_hash
from app.db.migrations import migrate
from app.db.session import get_db
from app.main import app
from app.models.support import AuthSession, Message, Order, Product, TelegramPeer, TelegramUpdate, User
from app.services import payment, shop
from app.telegram import persist_updates, process_next, send_outgoing


def text_update(update_id, content, chat_id=100):
    return {'update_id': update_id, 'message': {'message_id': update_id + 1, 'chat': {'id': chat_id, 'type': 'private'},
            'from': {'id': chat_id, 'is_bot': False, 'first_name': 'Tele'}, 'text': content}}


def button_update(update_id, data, chat_id=100):
    return {'update_id': update_id, 'callback_query': {'id': f'cb{update_id}', 'data': data,
            'from': {'id': chat_id, 'is_bot': False, 'first_name': 'Tele'},
            'message': {'message_id': 9, 'chat': {'id': chat_id, 'type': 'private'}}}}


class TelegramShopTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine('sqlite:///' + str(Path(directory.name) / 'shop.db'), connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.db.add_all([User(id=uid, username=uid, display_name=uid, role=role, password_hash='unused')
                         for uid, role in (('admin', 'admin'), ('agent', 'agent'))])
        self.db.flush()
        self.db.add_all([AuthSession(token_hash=token_hash(uid), user_id=uid, expires_at=int(time.time()) + 300) for uid in ('admin', 'agent')])
        self.db.add_all([Product(id='p1', name='iPhone 16 128GB', category='phone', price=19_990_000, stock=12, in_stock=True),
                         Product(id='p2', name='Redmi Note 14', category='phone', price=4_990_000, stock=0, in_stock=False)])
        payment.save(self.db, {'enabled': True, 'bank_bin': '970415', 'account_no': '0123456789',
                               'account_name': 'NGUYEN VAN KHANH', 'divisor': 1000})
        self.db.commit()
        answer = patch('app.services.message_service.answer_question', return_value={'answer': 'Chính sách có nguồn.', 'citations': []})
        self.answer = answer.start(); self.addCleanup(answer.stop)
        self.update_id = 0

        def db_session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = db_session
        self.addCleanup(app.dependency_overrides.clear)

    def push(self, item, chat_id=100):
        persist_updates(self.db, '42', [item])
        while process_next(self.db, '42'):
            pass
        self.db.expire_all()
        peer = self.db.get(TelegramPeer, f'42:{chat_id}')
        return [m for m in self.db.query(Message).filter_by(conversation_id=peer.conversation_id)
                .order_by(Message.created_at, Message.id).all() if m.sender_type == 'system'][-1]

    def say(self, content, chat_id=100):
        self.update_id += 1
        return self.push(text_update(self.update_id, content, chat_id), chat_id)

    def press(self, data, chat_id=100):
        self.update_id += 1
        return self.push(button_update(self.update_id, data, chat_id), chat_id)

    def checkout(self, product='p1', quantity='2', phone='0912 345 678', address='12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM', method='bank', chat_id=100):
        self.press(f'buy:{product}', chat_id)
        self.say(quantity, chat_id)
        self.say(phone, chat_id)
        summary = self.say(address, chat_id)
        return summary, self.press(f'pay:{method}', chat_id)

    def test_buy_flow_asks_delivery_then_creates_order_with_vietqr(self):
        detail = self.press('prod:p1')
        self.assertIn('📦 iPhone 16 128GB', detail.content)
        self.assertIn('🎁 Tồn kho: Còn 12', detail.content)
        self.assertEqual(detail.buttons, [[{'text': '🛒 Mua ngay', 'data': 'buy:p1'}], [{'text': '⬅️ Quay lại danh sách', 'data': 'p:phone'}]])
        prompt = self.press('buy:p1')
        self.assertIn('📥 TẠO ĐƠN HÀNG: iPhone 16 128GB', prompt.content)
        self.assertIn('Bước 1/4', prompt.content)
        self.assertIn('(1–12)', prompt.content)
        self.assertIn('Số lượng phải từ 1', self.say('0').content)
        self.assertIn('Chỉ còn 12 sản phẩm', self.say('100').content)
        self.assertIn('Bước 2/4', self.say('2').content)
        self.assertEqual(self.db.get(Product, 'p1').stock, 12)  # nothing taken before the order exists
        self.assertIn('Số điện thoại chưa đúng', self.say('12345').content)
        self.assertIn('Bước 3/4', self.say('+84 912.345.678').content)
        self.assertIn('Địa chỉ quá ngắn', self.say('Q1').content)
        summary = self.say('Nguyễn Văn A - 12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM')
        self.assertIn('Bước 4/4', summary.content)
        self.assertIn('📱 0912345678', summary.content)
        self.assertEqual([row[0]['data'] for row in summary.buttons], ['pay:bank', 'pay:cod', 'shop:stop'])
        done = self.press('pay:bank')
        order = self.db.query(Order).one()
        self.assertEqual((order.product_id, order.quantity, order.amount, order.pay_amount, order.status, order.payment_method, order.source),
                         ('p1', 2, 39_980_000, 39_980, 'processing', 'bank', 'telegram'))
        self.assertEqual((order.recipient_name, order.phone, order.address),
                         ('Tele', '0912345678', 'Nguyễn Văn A - 12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM'))
        self.assertEqual(self.db.get(Product, 'p1').stock, 10)
        self.assertIn(f'✅ ĐÃ TẠO ĐƠN HÀNG {order.id}', done.content)
        self.assertIn('chỉ chuyển 39.980₫ (giá ÷ 1000)', done.content)
        self.assertIn('VietinBank · 0123456789 · NGUYEN VAN KHANH', done.content)
        query = parse_qs(urlsplit(done.image_url).query)
        self.assertEqual((query['amount'], query['des']), (['39980'], [order.id]))
        # Phone and address never reach chat messages, stored updates or the AI.
        peer = self.db.get(TelegramPeer, '42:100')
        texts = [m.content for m in self.db.query(Message).filter_by(conversation_id=peer.conversation_id, sender_type='customer')]
        self.assertIn('Đã gửi số điện thoại nhận hàng', texts)
        self.assertIn('Đã gửi địa chỉ nhận hàng', texts)
        self.assertFalse(any('0912' in t or 'Lê Lợi' in t for t in texts), texts)
        self.assertFalse(self.db.query(TelegramUpdate).filter(TelegramUpdate.content.contains('Lê Lợi')).count())
        self.answer.assert_not_called()
        self.assertIsNone(peer.pending_product_id)
        # The purchase is over: another number is a normal message for the AI.
        self.say('3')
        self.answer.assert_called_once()
        self.assertIn(f'• {order.id} · iPhone 16 128GB × 2 · 39.980.000₫ · Chờ thanh toán', self.say('/orders').content)
        sent = []
        with patch('app.telegram.telegram_call', side_effect=lambda token, method, payload: sent.append((method, payload)) or {'message_id': len(sent)}):
            for _ in range(30):  # one message per chat per pass, in order
                send_outgoing(self.db, '42', 'token')
        photos = [payload for method, payload in sent if method == 'sendPhoto']
        self.assertEqual(len(photos), 1)
        self.assertEqual(photos[0]['photo'], done.image_url)

    def test_cash_on_delivery_has_no_qr_and_is_not_waiting_for_payment(self):
        _, done = self.checkout(method='cod', quantity='1')
        order = self.db.query(Order).one()
        self.assertEqual((order.payment_method, order.pay_amount), ('cod', None))
        self.assertIsNone(done.image_url)
        self.assertIn('Thanh toán khi nhận hàng: chuẩn bị 19.990.000₫', done.content)
        self.assertIn('· trả khi nhận hàng', self.say('/orders').content)
        self.assertNotIn('Chờ thanh toán', self.say('/orders').content)

    def test_cancel_button_unconfigured_bank_expiry_and_no_foreign_orders(self):
        self.assertNotIn('Mua ngay', str(self.press('prod:p2').buttons))
        self.assertIn('đã hết hàng', self.press('buy:p2').content)
        self.press('buy:p1'); self.say('1')
        self.assertIn('Đã hủy đặt hàng', self.press('shop:stop').content)
        self.assertIsNone(self.db.get(TelegramPeer, '42:100').pending_product_id)
        self.say('0912345678')  # no checkout any more: an ordinary message
        self.answer.assert_called_once()
        with Session(self.engine) as db:
            payment.save(db, {**payment.settings(db), 'enabled': False})
            db.commit()
        summary, done = self.checkout(method='bank')
        self.assertEqual([row[0]['data'] for row in summary.buttons], ['pay:cod', 'shop:stop'])  # no bank button
        self.assertIn('chưa nhận chuyển khoản', done.content)  # a stale "pay:bank" button does not place a bank order
        self.assertEqual(self.db.query(Order).count(), 0)
        self.assertIsNone(self.press('pay:cod').image_url)
        self.assertEqual(self.db.query(Order).one().payment_method, 'cod')
        order_id = self.db.query(Order).one().id
        # Another chat cannot read that order by typing the bot's internal line, nor pay without a checkout.
        self.say('/start', chat_id=200)
        self.assertNotIn(order_id, self.say(f'/order ok {order_id} bank', chat_id=200).content)
        self.assertIn('hết hạn', self.press('pay:bank', chat_id=200).content)
        # A step older than 15 minutes expires; then the phone number is a normal message.
        self.press('buy:p1'); self.say('1')
        peer = self.db.get(TelegramPeer, '42:100')
        peer.pending_at -= 16 * 60
        self.db.commit()
        self.say('0912345678')
        self.assertEqual(self.db.query(Order).count(), 1)

    def test_cancelling_an_order_returns_stock_and_payment_settings_api(self):
        self.checkout(quantity='3')
        order = self.db.query(Order).one()
        self.assertEqual(self.db.get(Product, 'p1').stock, 9)
        admin, agent = [TestClient(app, headers={'X-CSRF-Protection': '1'}) for _ in range(2)]
        for client, uid in ((admin, 'admin'), (agent, 'agent')):
            client.cookies.set(COOKIE_NAME, uid, path='/api')
            self.addCleanup(client.close)
        listed = agent.get('/api/v1/workspace/orders').json()['items'][0]
        self.assertEqual((listed['product_name'], listed['quantity'], listed['amount'], listed['pay_amount'], listed['payment_method'],
                          listed['phone'], listed['source']), ('iPhone 16 128GB', 3, 59_970_000, 59_970, 'bank', '0912345678', 'telegram'))
        self.assertTrue(listed['awaiting_payment'])
        # Newest first, "Chờ thanh toán" filter, search by phone.
        self.checkout(quantity='1', method='cod', phone='0987654321')
        cod = self.db.query(Order).filter_by(payment_method='cod').one()
        ids = [item['id'] for item in agent.get('/api/v1/workspace/orders').json()['items']]
        self.assertEqual(ids, [cod.id, order.id])
        waiting = agent.get('/api/v1/workspace/orders', params={'status': 'awaiting_payment'}).json()['items']
        self.assertEqual([item['id'] for item in waiting], [order.id])
        # "Đang xử lý" leaves out the unpaid transfer, and the summary counts it under its own label.
        processing = agent.get('/api/v1/workspace/orders', params={'status': 'processing'}).json()['items']
        self.assertEqual([item['id'] for item in processing], [cod.id])
        counts = agent.get('/api/v1/workspace/summary').json()['order_statuses']
        self.assertEqual((counts.get('awaiting_payment'), counts.get('processing')), (1, 1))
        found = agent.get('/api/v1/workspace/orders', params={'q': '0987654321'}).json()['items']
        self.assertEqual([item['id'] for item in found], [cod.id])
        self.assertEqual(agent.get('/api/v1/workspace/orders', params={'status': 'unpaid'}).status_code, 422)
        cod.status = 'cancelled'  # put the stock back so the checks below see 12 again
        self.db.get(Product, 'p1').stock += 1
        self.db.commit()
        edit = {'status': 'cancelled', 'tracking_code': None, 'expected': {'status': 'processing', 'tracking_code': None}}
        self.assertEqual(admin.patch(f'/api/v1/workspace/orders/{order.id}', json=edit).status_code, 200)
        self.db.expire_all()
        self.assertEqual(self.db.get(Product, 'p1').stock, 12)
        settings = agent.get('/api/v1/workspace/payment').json()
        self.assertTrue(settings['ready'])
        body = {'enabled': True, 'bank_bin': '970436', 'account_no': '1234567890', 'account_name': 'Nguyễn Văn Khánh', 'divisor': 1}
        self.assertEqual(agent.put('/api/v1/workspace/payment', json=body).status_code, 403)
        saved = admin.put('/api/v1/workspace/payment', json=body).json()
        self.assertEqual((saved['account_name'], saved['bank_bin'], saved['divisor']), ('NGUYEN VAN KHANH', '970436', 1))
        for bad in ({'bank_bin': '999999'}, {'account_no': ''}, {'account_no': '12-34'}, {'divisor': 0}, {'account_name': 'A@B'}):
            self.assertEqual(admin.put('/api/v1/workspace/payment', json=body | bad).status_code, 422, bad)
        _, done = self.checkout(quantity='1')
        self.assertIn('Số tiền chuyển: 19.990.000₫', done.content)

    def test_phone_numbers_are_normalized(self):
        for text, phone in (('0912345678', '0912345678'), ('+84 912 345 678', '0912345678'), ('84-912-345-678', '0912345678'),
                            ('(091) 234.5678', '0912345678'), ('0212345678', None), ('091234567', None), ('abc', None)):
            self.assertEqual(shop.normalize_phone(text), phone, text)


if __name__ == '__main__':
    unittest.main()
