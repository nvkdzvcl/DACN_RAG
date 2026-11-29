"""Product tool: backend candidates, bounded model choice, prices and stock from the catalogue."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.migrations import migrate
from app.models.support import Conversation, Customer, Message, Product
from app.rag.ollama import ProviderError
from app.services import product_tool
from app.services.message_service import process_message


class ProductToolTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine('sqlite:///' + str(Path(directory.name) / 'p.db'), connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.db.add_all([Product(id='p1', name='iPhone 16 128GB', category='phone', price=19_990_000, stock=12),
                         Product(id='p2', name='iPhone 16 Pro 256GB', category='phone', price=28_990_000, stock=0),
                         Product(id='p3', name='ASUS Vivobook 15 Core i5', category='laptop', price=15_490_000, stock=4),
                         Product(id='p4', name='Tai nghe AirPods 4', category='accessory', price=3_490_000, stock=7),
                         Product(id='p5', name='Galaxy Ẩn', category='phone', price=1, stock=1, active=False),
                         Customer(id='c1', display_name='Khách')])
        self.db.flush()
        self.db.add(Conversation(id='v1', customer_id='c1', channel='website'))
        self.db.commit()
        self.conversation = self.db.get(Conversation, 'v1')
        rag = patch('app.services.message_service.answer_question',
                    return_value={'answer': 'Bảo hành 12 tháng.', 'citations': [], 'grounded': False})
        self.rag = rag.start(); self.addCleanup(rag.stop)

    def names(self, text):
        return [item['name'] for item in product_tool.candidates(self.db, text)]

    def send(self, text, reply):
        with patch('app.services.product_tool.chat', return_value=json.dumps(reply)) as chat:
            result = process_message(self.db, self.conversation, text)
        self.db.expire_all()
        return result, chat

    def last(self, sender):
        return self.db.query(Message).filter_by(sender_type=sender).order_by(Message.created_at.desc(), Message.id.desc()).first()

    def test_candidates_match_names_and_categories_but_not_policy_words(self):
        self.assertEqual(self.names('iphone16 pro còn hàng không'), ['iPhone 16 Pro 256GB'])
        self.assertEqual(self.names('Iphone 16 giá bao nhiêu'), ['iPhone 16 128GB', 'iPhone 16 Pro 256GB'])
        self.assertEqual(self.names('shop có bán laptop không'), ['ASUS Vivobook 15 Core i5'])
        self.assertEqual(self.names('tai nghe airpods giá sao'), ['Tai nghe AirPods 4'])
        for text in ('tôi muốn đổi trả tại cửa hàng', 'số điện thoại của shop', 'chính sách trả góp', 'galaxy ẩn'):
            self.assertEqual(self.names(text), [], text)

    def test_price_question_is_answered_from_the_catalogue(self):
        result, chat = self.send('iPhone 16 giá bao nhiêu?', {'name': 'product_info', 'arguments': {'product_ids': ['p1', 'p2']}})
        sent = json.loads(chat.call_args.args[0][1]['content'])
        self.assertEqual(sent['candidates'], [{'id': 'p1', 'name': 'iPhone 16 128GB'}, {'id': 'p2', 'name': 'iPhone 16 Pro 256GB'}])
        self.assertEqual(chat.call_args.args[1]['properties']['arguments']['properties']['product_ids']['items']['enum'], ['p1', 'p2'])
        answer = self.last('ai').content
        self.assertIn('• iPhone 16 128GB: 19.990.000₫ · Còn 12', answer)
        self.assertIn('• iPhone 16 Pro 256GB: 28.990.000₫ · Hết hàng', answer)
        self.rag.assert_not_called()
        self.assertEqual(self.last('customer').tool_trace, {'products': ['iPhone 16 128GB', 'iPhone 16 Pro 256GB'],
                                                            'tool': 'product_info', 'status': 'executed', 'outcome': 'shown'})
        self.assertIsNotNone(result['ai_message_id'])

    def test_policy_question_about_a_product_goes_to_rag(self):
        self.send('Vivobook bảo hành bao lâu?', {'name': 'rag', 'arguments': {'product_ids': []}})
        self.rag.assert_called_once()
        self.assertEqual(self.last('ai').content, 'Bảo hành 12 tháng.')
        self.assertEqual(self.last('customer').tool_trace['status'], 'rag')

    def test_out_of_scope_choice_is_rejected_and_nothing_matches_skips_the_selector(self):
        for bad in ({'name': 'product_info', 'arguments': {'product_ids': ['p5']}},
                    {'name': 'set_price', 'arguments': {'product_ids': ['p1']}},
                    {'name': 'product_info', 'arguments': {'product_ids': ['p1'], 'price': 1}}):
            with patch('app.services.product_tool.chat', return_value=json.dumps(bad)):
                with self.assertRaises(ProviderError):
                    product_tool.select_product_tool('iphone 16', [{'id': 'p1', 'name': 'iPhone 16 128GB'}])
        result, chat = self.send('iphone 16 giá?', {'name': 'set_price', 'arguments': {'product_ids': ['p1']}})
        self.assertIsNone(result['ai_message_id'])
        self.assertEqual(self.last('customer').tool_trace['status'], 'provider_error')
        _, chat = self.send('chính sách đổi trả thế nào?', {})
        chat.assert_not_called()
        self.rag.assert_called_once()

    def test_empty_pick_shows_the_group_and_hidden_products_are_left_out(self):
        self.send('có tai nghe không?', {'name': 'product_info', 'arguments': {'product_ids': []}})
        self.assertIn('Tai nghe AirPods 4: 3.490.000₫ · Còn 7', self.last('ai').content)
        self.assertEqual(product_tool.product_answer(self.db, ['p5'])[1], 0)


    def test_catalogue_question_lists_categories_from_the_database(self):
        self.assertEqual(self.names('hiện shop đang có những loại sản phẩm nào'), ['Danh mục chung: các loại hàng cửa hàng đang bán'])
        for text in ('Shop bán gì vậy?', 'shop kinh doanh những mặt hàng gì', 'xem danh mục'):
            self.assertEqual(product_tool.candidates(self.db, text), [product_tool.CATALOGUE_CANDIDATE], text)
        self.send('hiện shop đang có những loại sản phẩm nào', {'name': 'product_info', 'arguments': {'product_ids': ['catalogue']}})
        answer = self.last('ai').content
        # Counts come from active products only (the hidden phone is left out); no price is invented.
        self.assertIn('• 📱 Điện thoại: 2 sản phẩm', answer)
        self.assertIn('• 💻 Laptop: 1 sản phẩm', answer)
        self.assertIn('• 🎧 Phụ kiện: 1 sản phẩm', answer)
        self.assertIn('/products', answer)
        self.assertNotIn('₫', answer)
        self.rag.assert_not_called()

    def test_catalogue_word_in_a_policy_question_still_goes_to_rag(self):
        self.send('Sản phẩm nào được đổi trả?', {'name': 'rag', 'arguments': {'product_ids': []}})
        self.rag.assert_called_once()
        self.assertEqual(self.last('customer').tool_trace['status'], 'rag')
        self.db.query(Product).update({'active': False})
        self.db.commit()
        self.assertEqual(product_tool.catalogue_answer(self.db), ('Hiện cửa hàng chưa có sản phẩm nào đang bán.', 0))

if __name__ == '__main__':
    unittest.main()
