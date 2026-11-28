"""Customer web checkout: signed-in accounts buy a product, stock is taken, VietQR details come back."""
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.customer_auth import _code_failures
from app.api.widget import COOKIE_PATH, _attempts
from app.db.migrations import migrate
from app.db.session import get_db
from app.main import app
from app.models.support import CustomerAccount, Order, Product
from app.services import payment

ACCOUNT = COOKIE_PATH + '/account'
PASSWORD = 'My customer password 2026!'


class WebCheckoutTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine('sqlite:///' + str(Path(directory.name) / 'shop.db'), connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)
        with Session(self.engine) as db:
            db.add_all([Product(id='p1', name='iPhone 16 128GB', category='phone', price=19_990_000, stock=5),
                        Product(id='p2', name='Galaxy S25', category='phone', price=None, stock=3),
                        Product(id='p3', name='Redmi', category='phone', price=4_990_000, stock=0)])
            payment.save(db, {'enabled': True, 'bank_bin': '970415', 'account_no': '0123456789',
                              'account_name': 'NGUYEN VAN KHANH', 'divisor': 1000})
            db.commit()

        def db_session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = db_session
        self.addCleanup(app.dependency_overrides.clear)
        _attempts.clear()
        _code_failures.clear()
        self.client, self.guest, self.other = [TestClient(app, headers={'X-CSRF-Protection': '1'}) for _ in range(3)]
        for client in (self.client, self.guest, self.other):
            self.addCleanup(client.close)

    def sign_in(self, client, email):
        response = client.post(ACCOUNT + '/register', json={'email': email, 'password': PASSWORD, 'display_name': 'Khách'})
        self.assertEqual(response.status_code, 201, response.text)
        with Session(self.engine) as db:
            db.query(CustomerAccount).filter_by(email=email).update({'email_verified': True})
            db.commit()

    def buy(self, client, product_id, quantity, **fields):
        body = {'quantity': quantity, 'recipient_name': 'Nguyễn Văn A', 'phone': '091 234 5678',
                'address': '12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM', 'note': '  giao giờ   hành chính ', 'payment_method': 'bank'}
        return client.post(f'{COOKIE_PATH}/products/{product_id}/buy', json=body | fields)

    def test_signed_in_customer_buys_and_sees_the_order_with_payment(self):
        self.sign_in(self.client, 'buyer@example.com')
        response = self.buy(self.client, 'p1', 2)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        order_id = data['order']['order_id']
        self.assertEqual({k: data['order'][k] for k in ('product_name', 'quantity', 'amount', 'awaiting_payment', 'status')},
                         {'product_name': 'iPhone 16 128GB', 'quantity': 2, 'amount': 39_980_000, 'awaiting_payment': True,
                          'status': 'processing'})
        pay = data['payment']
        self.assertEqual((pay['ready'], pay['pay_amount'], pay['bank_name'], pay['content']), (True, 39_980, 'VietinBank', order_id))
        query = parse_qs(urlsplit(pay['qr_url']).query)
        self.assertEqual((query['amount'], query['des']), (['39980'], [order_id]))
        self.assertEqual({k: data['order'][k] for k in ('recipient_name', 'phone', 'address', 'note', 'payment_method')},
                         {'recipient_name': 'Nguyễn Văn A', 'phone': '0912345678', 'address': '12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM',
                          'note': 'giao giờ hành chính', 'payment_method': 'bank'})
        with Session(self.engine) as db:
            self.assertEqual(db.get(Order, order_id).source, 'website')
            self.assertEqual(db.get(Product, 'p1').stock, 3)
            self.assertEqual(db.get(Order, order_id).customer_id,
                             db.query(CustomerAccount.customer_id).filter_by(email='buyer@example.com').scalar())
        mine = self.client.get(COOKIE_PATH + '/orders').json()['orders']
        self.assertEqual([(o['order_id'], o['quantity'], o['awaiting_payment']) for o in mine], [(order_id, 2, True)])
        again = self.client.get(f'{COOKIE_PATH}/orders/{order_id}/payment')
        self.assertEqual(again.json()['payment']['qr_url'], pay['qr_url'])
        # Another account cannot read the payment details; a paid order no longer offers them.
        self.sign_in(self.other, 'other@example.com')
        self.assertEqual(self.other.get(f'{COOKIE_PATH}/orders/{order_id}/payment').status_code, 404)
        with Session(self.engine) as db:
            db.get(Order, order_id).status = 'paid'
            db.commit()
        self.assertEqual(self.client.get(f'{COOKIE_PATH}/orders/{order_id}/payment').status_code, 404)
        # The next order form is prefilled with these delivery details.
        defaults = self.client.get(COOKIE_PATH + '/checkout').json()
        self.assertEqual(defaults, {'recipient_name': 'Nguyễn Văn A', 'phone': '0912345678',
                                    'address': '12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM', 'bank_ready': True})
        self.assertEqual(self.other.get(COOKIE_PATH + '/checkout').json()['address'], '')

    def test_cash_on_delivery_and_invalid_delivery_details(self):
        self.sign_in(self.client, 'buyer@example.com')
        for bad in ({'phone': '12345'}, {'phone': '0212345678'}, {'address': 'Q1'}, {'recipient_name': ' '},
                    {'payment_method': 'card'}, {'note': 'x' * 301}, {'extra': 1}):
            self.assertEqual(self.buy(self.client, 'p1', 1, **bad).status_code, 422, bad)
        data = self.buy(self.client, 'p1', 1, payment_method='cod', note=None).json()
        self.assertEqual((data['order']['payment_method'], data['order']['awaiting_payment'], data['payment']['pay_amount']), ('cod', False, None))
        self.assertEqual(self.client.get(f"{COOKIE_PATH}/orders/{data['order']['order_id']}/payment").status_code, 404)

    def test_stock_limits_unbuyable_products_and_guests(self):
        self.sign_in(self.client, 'buyer@example.com')
        over = self.buy(self.client, 'p1', 6)
        self.assertEqual(over.status_code, 409)
        self.assertIn('Chỉ còn 5', over.json()['detail'])
        self.assertEqual(self.buy(self.client, 'p3', 1).json()['detail'], 'Sản phẩm đã hết hàng.')
        self.assertEqual(self.buy(self.client, 'p2', 1).status_code, 404)  # no price
        self.assertEqual(self.buy(self.client, 'missing', 1).status_code, 404)
        self.assertEqual(self.buy(self.client, 'p1', 0).status_code, 422)
        self.assertEqual(self.buy(self.client, 'p1', 5).status_code, 201)
        self.assertEqual(self.buy(self.client, 'p1', 1).status_code, 409)
        # A guest chat has no account to keep the order: sign in first.
        self.assertEqual(self.guest.post(COOKIE_PATH + '/session', json={'display_name': 'Khách'}).status_code, 201)
        self.assertEqual(self.buy(self.guest, 'p1', 1).status_code, 403)
        self.assertEqual(TestClient(app).post(f'{COOKIE_PATH}/products/p1/buy', json={'quantity': 1}).status_code, 403)  # CSRF

    def test_bank_transfer_needs_the_shop_account(self):
        with Session(self.engine) as db:
            payment.save(db, {**payment.settings(db), 'enabled': False})
            db.commit()
        self.sign_in(self.client, 'buyer@example.com')
        self.assertFalse(self.client.get(COOKIE_PATH + '/checkout').json()['bank_ready'])
        refused = self.buy(self.client, 'p1', 1)
        self.assertEqual(refused.status_code, 409)
        self.assertIn('Chọn thanh toán khi nhận hàng', refused.json()['detail'])
        self.assertEqual(self.buy(self.client, 'p1', 1, payment_method='cod').status_code, 201)
        with Session(self.engine) as db:
            self.assertEqual(db.get(Product, 'p1').stock, 4)


if __name__ == '__main__':
    unittest.main()
