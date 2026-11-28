"""Shop orders for the Telegram bot and the customer web page.

Telegram checkout is a short state machine on the chat (TelegramPeer.pending_*), 15 minutes per step:
"Mua ngay" → quantity → phone → address → payment method (bank transfer by VietQR, or cash on delivery).
The web page sends the same details in one form. Placing the order takes the units from stock in one
conditional UPDATE (two buyers cannot take the same last units) and creates a processing order.
Phone and address are stored only on the order (and on the chat while checking out), never in chat
messages or the text sent to the AI.
"""
import re
import time
from datetime import datetime, timezone

from sqlalchemy import update

from app.models.support import Customer, Order, Product
from app.services import payment

PENDING_SECONDS = 15 * 60
METHODS = ('bank', 'cod')
PHONE = re.compile(r'(?:\+?84|0)([35789]\d{8})')


def normalize_phone(text):
    """Vietnamese mobile number as 0xxxxxxxxx, or None. Spaces, dots, dashes and brackets are ignored."""
    digits = re.sub(r'[\s.\-()]', '', text or '')
    match = PHONE.fullmatch(digits)
    return '0' + match.group(1) if match else None


def clean_text(text, low, high):
    value = ' '.join((text or '').split())
    return value if low <= len(value) <= high and re.search(r'[^\W\d_]', value) else None


def clean_address(text):
    return clean_text(text, 10, 300)


def pending(peer, now=None):
    now = now or int(time.time())
    return peer.pending_product_id if peer.pending_product_id and peer.pending_at and now - peer.pending_at <= PENDING_SECONDS else None


def clear(peer):
    peer.pending_product_id = peer.pending_at = peer.pending_step = None
    peer.pending_quantity = peer.pending_phone = peer.pending_address = None


def awaiting_payment(order):
    """A bank-transfer order the shop has not confirmed yet (cash on delivery never waits for a transfer)."""
    return order.status == 'processing' and order.payment_method != 'cod' and bool(order.pay_amount)


def buyable(product):
    return product is not None and product.active and product.price is not None and product.stock > 0


def start(db, peer, product_id):
    clear(peer)
    product = db.get(Product, product_id)
    if not buyable(product):
        return 'none'
    peer.pending_product_id, peer.pending_at, peer.pending_step = product.id, int(time.time()), 'quantity'
    return 'ok'


def set_quantity(db, peer, quantity):
    """Step 1. Outcomes: ok, zero, over (more than in stock), gone. Stock is taken only when the order is placed."""
    product = db.get(Product, peer.pending_product_id)
    if quantity < 1:
        return 'zero'
    if not buyable(product):
        clear(peer)
        return 'gone'
    if quantity > product.stock:
        return 'over'
    peer.pending_quantity, peer.pending_step, peer.pending_at = quantity, 'phone', int(time.time())
    return 'ok'


def set_phone(peer, text):
    phone = normalize_phone(text)
    if phone is None:
        return 'bad'
    peer.pending_phone, peer.pending_step, peer.pending_at = phone, 'address', int(time.time())
    return 'ok'


def set_address(peer, text):
    address = clean_address(text)
    if address is None:
        return 'bad'
    peer.pending_address, peer.pending_step, peer.pending_at = address, 'payment', int(time.time())
    return 'ok'


def create_order(db, customer_id, product_id, quantity, *, method='bank', recipient_name=None, phone=None,
                 address=None, note=None, source=None):
    """Takes stock and creates a processing order. Returns (outcome, order or None); outcomes ok, zero, over, gone.
    The caller commits. Bank orders carry the VietQR transfer amount; cash on delivery has none."""
    from app.api.workspace import new_order_id
    if method not in METHODS:
        raise ValueError('payment method')
    product = db.get(Product, product_id) if product_id else None
    if quantity < 1:
        return 'zero', None
    if not buyable(product):
        return 'gone', None
    taken = db.execute(update(Product).where(Product.id == product.id, Product.stock >= quantity)
                       .values(stock=Product.stock - quantity))
    if taken.rowcount != 1:
        return 'over', None
    db.refresh(product)
    product.in_stock = product.stock > 0
    amount = product.price * quantity
    order = Order(id=new_order_id(db), customer_id=customer_id, status='processing', product_id=product.id,
                  quantity=quantity, unit_price=product.price, amount=amount,
                  pay_amount=payment.pay_amount(amount, payment.settings(db)) if method == 'bank' else None,
                  payment_method=method, recipient_name=recipient_name, phone=phone, address=address,
                  delivery_note=note, source=source, created_at=datetime.now(timezone.utc))
    db.add(order)
    db.flush()
    return 'ok', order


def place(db, peer, method):
    """Telegram, last step: the chosen payment method. Returns (outcome, order or None); the checkout ends."""
    if peer.pending_step != 'payment' or method not in METHODS:
        return 'gone', None
    if method == 'bank' and not payment.ready(payment.settings(db)):
        return 'nobank', None  # the shop turned transfers off meanwhile: keep the checkout, offer cash on delivery
    customer = db.get(Customer, peer.customer_id)
    outcome, order = create_order(db, peer.customer_id, peer.pending_product_id, peer.pending_quantity or 0, method=method,
                                  recipient_name=customer.display_name if customer else None, phone=peer.pending_phone,
                                  address=peer.pending_address, source='telegram')
    clear(peer)
    return outcome, order
