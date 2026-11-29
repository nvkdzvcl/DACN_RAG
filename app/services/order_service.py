from sqlalchemy import exists, or_
from sqlalchemy.orm import Session
from app.models.support import Conversation, Order, OrderAccess, Product, WidgetSession, CustomerSession
from app.services.products import price_text
import re
import time

# Match a whole token up to the DB/API limit; ORD IDs may be compact or multi-segment.
ORDER_PATTERN = re.compile(r"(?<![\w-])(?=[\w-]{6,64}(?![\w-]))(?ai:(?:DH(?:[-_]?)[A-Z0-9]{4,}|ORD(?:[-_]?[A-Z0-9]{4,})(?:[-_][A-Z0-9]+)*))(?![\w-])")

ORDER_STATUS_LABELS = {
    'processing': 'Đang xử lý',
    'paid': 'Đã thanh toán',
    'shipping': 'Đang giao',
    'shipped': 'Đã gửi hàng',
    'delivered': 'Đã giao',
    'cancelled': 'Đã hủy',
}

# Same text whether the order does not exist or belongs to someone else, so the reply reveals nothing.
ORDER_NOT_FOUND = ('Mình chưa tìm thấy đơn {order_id} trong tài khoản của bạn. Bạn kiểm tra lại mã đơn hoặc đăng nhập '
                   'đúng tài khoản đã đặt hàng; yêu cầu đã được chuyển cho nhân viên kiểm tra giúp.')


def payment_state(order):
    """'awaiting' (bank transfer not confirmed), 'cod', 'paid', or None when the order does not say."""
    if order.status == 'cancelled':
        return None
    if order.payment_method == 'cod':
        return 'cod'
    if order.status == 'processing' and order.pay_amount:
        return 'awaiting'
    if order.payment_method == 'bank' or order.pay_amount or order.status == 'paid':
        return 'paid'
    return None


def order_answer(result):
    """Fixed-template reply for an order the customer may see."""
    status = ORDER_STATUS_LABELS.get(result['status'], result['status'])
    lines = [f"Đơn hàng {result['order_id']}: {status}."]
    if result.get('product'):
        lines.append(f"Sản phẩm: {result['product']} × {result['quantity'] or 1}"
                     + (f" — {price_text(result['amount'])}." if result.get('amount') else '.'))
    payment = result.get('payment')
    if payment == 'awaiting':
        lines.append(f"Thanh toán: chờ chuyển khoản {price_text(result['pay_amount'])} qua mã VietQR của đơn "
                     "(xem ở mục Đơn hàng của tôi).")
    elif payment == 'cod':
        lines.append('Thanh toán: khi nhận hàng (COD).' if result['status'] != 'delivered' else 'Thanh toán: đã trả khi nhận hàng.')
    elif payment == 'paid':
        lines.append('Thanh toán: đã thanh toán.')
    if result.get('tracking_code'):
        lines.append(f"Mã vận đơn: {result['tracking_code']}.")
    return '\n'.join(lines)


def extract_order_id(content: str) -> str | None:
    match = ORDER_PATTERN.search(content)
    return match.group(0).upper() if match else None


def active_order_access(db: Session, conversation_id: str):
    now = int(time.time())
    valid_session = or_(
        exists().where(WidgetSession.conversation_id == OrderAccess.conversation_id, WidgetSession.expires_at > now),
        exists().where(CustomerSession.conversation_id == OrderAccess.conversation_id, CustomerSession.expires_at > now))
    return db.query(OrderAccess).join(Order, Order.id == OrderAccess.order_id).join(
        Conversation, Conversation.id == OrderAccess.conversation_id).filter(
             Conversation.status != 'closed', OrderAccess.conversation_id == conversation_id, OrderAccess.expires_at > now,
             valid_session, OrderAccess.customer_id == Order.customer_id)

def lookup_order(db: Session, order_id: str, customer_id: str, conversation_id: str | None = None) -> dict:
    order = db.get(Order, order_id)
    permitted = order is not None and order.customer_id == customer_id
    if order is not None and not permitted and conversation_id:
        permitted = active_order_access(db, conversation_id).filter(OrderAccess.order_id == order_id).first() is not None
    if not permitted:
        return {"found": False, "reason": "order_not_found_or_not_owned"}
    product = db.get(Product, order.product_id) if order.product_id else None
    return {"found": True, "order_id": order.id, "status": order.status, "tracking_code": order.tracking_code,
            "product": product.name if product else None, "quantity": order.quantity, "amount": order.amount,
            "payment": payment_state(order), "pay_amount": order.pay_amount}
