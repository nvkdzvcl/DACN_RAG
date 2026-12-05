import os
import secrets
from contextlib import contextmanager
import time
from collections import deque
from threading import BoundedSemaphore, Lock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.core.auth import check_csrf, token_hash
from app.core.proxy import client_address
from app.db.session import get_db
from app.models.support import Conversation, Customer, CustomerAccount, CustomerSession, Message, Order, OrderAccess, Product, WidgetSession
from app.services.handoff_service import cancel_waiting, classify_message, waiting_info
from app.services.message_service import process_message, simple_reply
from app.services.ticket_service import complete_tickets
from app.services.order_service import active_order_access
from app.services import answer_worker, payment, shop
from app.services.products import CATEGORY_LABELS, category_counts, customer_description, product_data, visible

COOKIE = 'rag_widget_session'
COOKIE_PATH = '/api/v1/widget'
SESSION_SECONDS = 24 * 60 * 60
# "Ghi nhớ đăng nhập" on the customer login keeps the account signed in for 30 days.
REMEMBER_SECONDS = 30 * 24 * 60 * 60
_attempts = {}
_attempt_lock = Lock()
_answer_slot = BoundedSemaphore(1)


def no_cache(response: Response):
    response.headers['Cache-Control'] = 'no-store'


router = APIRouter(prefix=COOKIE_PATH, tags=['widget'], dependencies=[Depends(check_csrf), Depends(no_cache)])


class StartSession(BaseModel):
    model_config = ConfigDict(extra='forbid')
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator('display_name')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Name cannot be blank')
        return value.strip()


class WidgetAction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    client_message_id: UUID


class BuyProduct(BaseModel):
    model_config = ConfigDict(extra='forbid')
    quantity: int = Field(ge=1, le=1_000_000)
    recipient_name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=9, max_length=20)
    address: str = Field(min_length=10, max_length=300)
    note: str | None = Field(default=None, max_length=300)
    payment_method: Literal['bank', 'cod']

    @field_validator('recipient_name')
    @classmethod
    def valid_name(cls, value):
        value = shop.clean_text(value, 2, 80)
        if value is None:
            raise ValueError('Nhập họ tên người nhận.')
        return value

    @field_validator('phone')
    @classmethod
    def valid_phone(cls, value):
        phone = shop.normalize_phone(value)
        if phone is None:
            raise ValueError('Số điện thoại di động Việt Nam gồm 10 số, ví dụ 0912345678.')
        return phone

    @field_validator('address')
    @classmethod
    def valid_address(cls, value):
        address = shop.clean_address(value)
        if address is None:
            raise ValueError('Nhập địa chỉ nhận hàng đầy đủ.')
        return address

    @field_validator('note')
    @classmethod
    def valid_note(cls, value):
        return ' '.join(value.split()) or None if value else None


class RedeemOrderAccess(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    order_id: str = Field(min_length=6, max_length=64,
                          pattern=r'^(?:DH(?:[-_]?)[A-Z0-9]{4,}|ORD(?:[-_]?[A-Z0-9]{4,})(?:[-_][A-Z0-9]+)*)$')
    code: SecretStr = Field(min_length=43, max_length=43)


class WidgetMessage(WidgetAction):
    content: str = Field(min_length=1, max_length=4000)

    @field_validator('content')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Message cannot be blank')
        return value.strip()


def rate_limit(request, bucket, limit):
    # ponytail: one API worker; use shared limits before multi-worker/public hosting.
    now = time.monotonic()
    address = client_address(request)
    with _attempt_lock:
        for key in list(_attempts):
            if _attempts[key][-1] <= now - 60:
                del _attempts[key]
        attempts = _attempts.setdefault((bucket, address), deque(maxlen=limit))
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= limit:
            raise HTTPException(429, 'Gửi yêu cầu quá nhanh. Chờ một phút rồi thử lại.', headers={'Retry-After': '60'})
        attempts.append(now)


def find_session(request, db):
    token = request.cookies.get(COOKIE, '')
    session = (db.get(WidgetSession, token_hash(token)) or db.get(CustomerSession, token_hash(token))) if token else None
    return session if session and session.expires_at > int(time.time()) else None


UNVERIFIED = 'Bạn cần nhập mã xác minh gửi qua email để hoàn tất đăng ký trước khi trò chuyện.'


def require_session(request: Request, db: Session = Depends(get_db)):
    session = find_session(request, db)
    if session is None:
        raise HTTPException(401, 'Phiên trò chuyện đã hết hạn. Vui lòng bắt đầu phiên mới.')
    return session


def require_chat_session(request: Request, db: Session = Depends(get_db)):
    """A customer account may chat only after its email code is verified; until then it can only finish registration."""
    session = require_session(request, db)
    if isinstance(session, CustomerSession) and not db.query(CustomerAccount.email_verified).filter_by(id=session.account_id).scalar():
        raise HTTPException(403, UNVERIFIED)
    return session


def session_opener(request):
    """A context manager giving a fresh database session (honours test overrides of get_db) for background work."""
    provider = request.app.dependency_overrides.get(get_db, get_db)

    @contextmanager
    def open_session():
        generator = provider()
        try:
            yield next(generator)
        finally:
            generator.close()
    return open_session


def snapshot(db, session, before=None, limit=50):
    conversation = db.get(Conversation, session.conversation_id)
    if conversation is None:
        raise HTTPException(401, 'Phiên trò chuyện không còn hiệu lực.')
    query = db.query(Message).filter_by(conversation_id=conversation.id)
    if before is not None:
        anchor = query.filter(Message.id == before).first()
        if anchor is None:
            raise HTTPException(404, 'Không tìm thấy mốc tin nhắn trong phiên này.')
        query = query.filter((Message.created_at < anchor.created_at) |
                             ((Message.created_at == anchor.created_at) & (Message.id < anchor.id)))
    recent = query.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1).all()
    has_more = len(recent) > limit
    messages = list(reversed(recent[:limit]))
    account = db.get(CustomerAccount, session.account_id) if isinstance(session, CustomerSession) else None
    return {'account': {'email': account.email, 'email_verified': account.email_verified} if account else None,
            'conversation_id': conversation.id, 'display_name': conversation.customer.display_name,
            'status': conversation.status, 'expires_at': session.expires_at, 'history_truncated': has_more,
            'message_page': {'limit': limit, 'before': before, 'has_more': has_more,
                             'next_before': messages[0].id if has_more else None},
            'handoff': waiting_info(db, conversation),
            'answering': answer_worker.answering(conversation.id), 'answer_error': answer_worker.last_error(conversation.id) is not None,
            'order_access': [{'order_id': access.order_id, 'expires_at': min(access.expires_at, session.expires_at)}
                             for access in active_order_access(db, conversation.id)] if conversation.status != 'closed' else [],
            'messages': [{'id': m.id, 'sender_type': m.sender_type, 'content': m.content, 'created_at': m.created_at,
                          'client_message_id': m.external_message_id if m.sender_type == 'customer' else None,
                          'citations': [{k: c.get(k) for k in ('source', 'page', 'location', 'quote')} for c in (m.citations or [])]}
                         for m in messages]}


@router.post('/session', status_code=201)
def start_session(payload: StartSession, request: Request, response: Response, db: Session = Depends(get_db)):
    rate_limit(request, 'session', 6)
    session = find_session(request, db)
    if session:
        return snapshot(db, session)
    token = secrets.token_urlsafe(32)
    customer = Customer(id=str(uuid4()), display_name=payload.display_name)
    db.add(customer)
    db.flush()
    conversation = Conversation(id=str(uuid4()), customer_id=customer.id, channel='website')
    db.add(conversation)
    db.flush()
    session = WidgetSession(token_hash=token_hash(token), conversation_id=conversation.id,
                            expires_at=int(time.time()) + SESSION_SECONDS)
    db.execute(delete(WidgetSession).where(WidgetSession.expires_at <= int(time.time())))
    db.add(session)
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=os.getenv('APP_ENV', 'development') != 'development', samesite='strict', path=COOKIE_PATH)
    return snapshot(db, session)


@router.get('/session')
def get_session(session: WidgetSession = Depends(require_session), db: Session = Depends(get_db),
                before: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
                limit: Annotated[int, Query(ge=1, le=100)] = 50):
    return snapshot(db, session, before=before, limit=limit)


@router.post('/order-access')
def redeem_order_access(payload: RedeemOrderAccess, request: Request,
                        session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    rate_limit(request, 'order-access', 6)
    conversation_id = session.conversation_id
    db.execute(update(Conversation).where(Conversation.id == conversation_id).values(status=Conversation.status))
    # Re-read under the write lock: the session may have ended while this request waited.
    db.expire_all()
    session = require_session(request, db)
    conversation = db.get(Conversation, conversation_id)
    if conversation.status == 'closed':
        raise HTTPException(409, 'Hội thoại đã đóng. Vui lòng bắt đầu phiên mới.')
    owner = select(Order.customer_id).where(Order.id == payload.order_id).scalar_subquery()
    result = db.execute(update(OrderAccess).where(
        OrderAccess.order_id == payload.order_id,
        OrderAccess.token_hash == token_hash(payload.code.get_secret_value()),
        OrderAccess.expires_at > int(time.time()), OrderAccess.customer_id == owner,
        or_(OrderAccess.conversation_id.is_(None), OrderAccess.conversation_id == conversation_id)
    ).values(conversation_id=conversation_id).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(400, 'Mã không hợp lệ, đã hết hạn hoặc đã được dùng ở phiên khác.')
    db.commit()
    return snapshot(db, session)


def own_customer_id(db, session):
    """The customer of this chat. Staff attach an order to that customer when they create it, which is the
    ownership check; chat lookups (order_service.lookup_order) use the same rule."""
    conversation = db.get(Conversation, session.conversation_id)
    if conversation is None or conversation.status == 'closed':
        return None
    return conversation.customer_id


awaiting_payment = shop.awaiting_payment


def order_view(order, db=None, owned=False):
    view = {'order_id': order.id, 'status': order.status, 'tracking_code': order.tracking_code}
    if order.product_id and db is not None:
        product = db.get(Product, order.product_id)
        view |= {'product_name': product.name if product else None, 'quantity': order.quantity,
                 'amount': order.amount, 'awaiting_payment': awaiting_payment(order), 'payment_method': order.payment_method}
        if owned:  # delivery details only for the customer the order belongs to, not for an access-code holder
            view |= {'recipient_name': order.recipient_name, 'phone': order.phone, 'address': order.address,
                     'note': order.delivery_note}
    return view


@router.get('/products')
def catalogue(request: Request, response: Response, db: Session = Depends(get_db)):
    """Public catalogue for the customer portal: active products only, same data as Telegram /products."""
    rate_limit(request, 'catalogue', 30)
    response.headers['Cache-Control'] = 'no-store'
    items = visible(db)
    return {'categories': [{'id': c, 'label': CATEGORY_LABELS[c].split(' ', 1)[1], 'count': n} for c, n in category_counts(db)],
            'products': [{**{key: value for key, value in product_data(p).items() if key not in ('active', 'updated_at')},
                          'description': customer_description(p)} for p in items]}


@router.get('/orders')
def own_orders(request: Request, response: Response,
               session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    """Orders that belong to the customer of this chat: no access code needed (signed-in accounts keep one customer)."""
    rate_limit(request, 'order-read', 30)
    response.headers['Cache-Control'] = 'no-store'
    customer_id = own_customer_id(db, session)
    orders = db.query(Order).filter(Order.customer_id == customer_id).order_by(Order.id.desc()).limit(20).all() if customer_id else []
    return {'orders': [order_view(order, db, owned=True) for order in orders]}


@router.get('/orders/{order_id}')
def get_authorized_order(order_id: str, request: Request, response: Response,
                         session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    rate_limit(request, 'order-read', 30)
    response.headers['Cache-Control'] = 'no-store'
    order = db.get(Order, order_id) if len(order_id) <= 64 else None
    owned = order is not None and order.customer_id == own_customer_id(db, session)
    if order is None or not (owned or active_order_access(db, session.conversation_id).filter(OrderAccess.order_id == order_id).first()):
        raise HTTPException(404, 'Không tìm thấy đơn hoặc quyền truy cập đã hết hạn.')
    return order_view(order, db, owned=owned)


def account_customer(db, session):
    """Buying needs a verified customer account, so the order stays visible after this chat ends."""
    if not isinstance(session, CustomerSession):
        raise HTTPException(403, 'Vui lòng đăng nhập tài khoản khách hàng để đặt mua.')
    customer_id = own_customer_id(db, session)
    if customer_id is None:
        raise HTTPException(409, 'Hội thoại đã đóng. Vui lòng tải lại trang.')
    return customer_id


@router.get('/checkout')
def checkout_defaults(request: Request, session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    """Prefill for the order form: the last delivery details of this customer, and whether bank transfer is on."""
    rate_limit(request, 'order-read', 30)
    customer_id = account_customer(db, session)
    last = db.query(Order).filter(Order.customer_id == customer_id, Order.address.isnot(None)).order_by(Order.created_at.desc()).first()
    customer = db.get(Customer, customer_id)
    return {'recipient_name': last.recipient_name if last else customer.display_name if customer else '',
            'phone': last.phone if last else '', 'address': last.address if last else '',
            'bank_ready': payment.ready(payment.settings(db))}


@router.post('/products/{product_id}/buy', status_code=201)
def buy_product(product_id: str, payload: BuyProduct, request: Request,
                session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    """Same order as the Telegram shop: stock is taken at once; the customer pays by VietQR, staff confirm."""
    rate_limit(request, 'buy', 10)
    customer_id = account_customer(db, session)
    if payload.payment_method == 'bank' and not payment.ready(payment.settings(db)):
        raise HTTPException(409, 'Cửa hàng chưa nhận chuyển khoản. Chọn thanh toán khi nhận hàng.')
    outcome, order = shop.create_order(db, customer_id, product_id, payload.quantity, method=payload.payment_method,
                                       recipient_name=payload.recipient_name, phone=payload.phone, address=payload.address,
                                       note=payload.note, source='website')
    if outcome == 'over':
        db.rollback()
        left = db.query(Product.stock).filter_by(id=product_id).scalar() or 0
        raise HTTPException(409, f'Chỉ còn {left} sản phẩm. Chọn số lượng từ 1 đến {left}.' if left else 'Sản phẩm vừa hết hàng.')
    if outcome != 'ok':
        db.rollback()
        product = db.get(Product, product_id) if len(product_id) <= 64 else None
        if product is not None and product.active and product.price is not None:
            raise HTTPException(409, 'Sản phẩm đã hết hàng.')
        raise HTTPException(404, 'Sản phẩm không còn bán hoặc chưa có giá.')
    db.commit()
    return {'order': order_view(order, db, owned=True), 'payment': payment.order_payment(payment.settings(db), order)}


@router.get('/orders/{order_id}/payment')
def order_payment(order_id: str, request: Request, session: WidgetSession = Depends(require_chat_session),
                  db: Session = Depends(get_db)):
    """Transfer details again for an own order that still waits for payment."""
    rate_limit(request, 'order-read', 30)
    order = db.get(Order, order_id) if len(order_id) <= 64 else None
    if order is None or order.customer_id != own_customer_id(db, session) or not awaiting_payment(order):
        raise HTTPException(404, 'Đơn không chờ thanh toán hoặc không thuộc tài khoản này.')
    return {'order': order_view(order, db, owned=True), 'payment': payment.order_payment(payment.settings(db), order)}

@router.post('/messages')
def send_message(payload: WidgetMessage, request: Request, session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    rate_limit(request, 'message', 10)
    conversation = db.get(Conversation, session.conversation_id)
    needs_slot = conversation.status == 'open' and not classify_message(payload.content)[1] and simple_reply(payload.content) is None
    acquired = _answer_slot.acquire(blocking=False) if needs_slot else False
    if needs_slot and not acquired:
        raise HTTPException(429, 'AI đang bận. Tin nhắn chưa được gửi; thử lại hoặc chọn Gặp nhân viên.', headers={'Retry-After': '15'})
    job = None

    def defer(work):
        # The answer slot passes to the worker and is released when the answer is stored or fails.
        nonlocal job
        job = answer_worker.start(conversation.id, work, session_opener(request), _answer_slot.release if acquired else None)

    try:
        result = process_message(db, conversation, payload.content, str(payload.client_message_id), defer=defer)
    finally:
        if acquired and job is None:
            _answer_slot.release()
    # Wait briefly: a fast model answers in this response; a slow one arrives later over the realtime stream.
    if job is not None and job.done.wait(answer_worker.wait_seconds()):
        result = {**result, **(job.result or {})}
    # Public clients receive their messages and excerpts, never retrieval results or staff ticket notes.
    db.rollback()
    db.expunge_all()
    return {**snapshot(db, require_session(request, db)), 'message_id': result['message_id'], 'duplicate': result.get('duplicate', False),
            'ai_error': result.get('ai_error')}


@router.post('/handoff')
def request_handoff(payload: WidgetAction, request: Request, session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    rate_limit(request, 'handoff', 6)
    process_message(db, db.get(Conversation, session.conversation_id), 'Tôi cần gặp nhân viên.', str(payload.client_message_id))
    db.expunge_all()
    return snapshot(db, require_session(request, db))


@router.post('/handoff/cancel')
def cancel_handoff(request: Request, session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    """The customer withdraws a handoff nobody has accepted yet; the AI answers again. Once staff accept, it stays with them."""
    rate_limit(request, 'handoff', 6)
    if not cancel_waiting(db, session.conversation_id):
        db.rollback()
        raise HTTPException(409, 'Nhân viên đã tiếp nhận hoặc yêu cầu không còn chờ. Bạn có thể nhắn tiếp cho nhân viên.')
    db.add(Message(id=str(uuid4()), conversation_id=session.conversation_id, sender_type='system',
                   content='Bạn đã hủy yêu cầu gặp nhân viên. Trợ lý AI tiếp tục hỗ trợ; chọn Gặp nhân viên nếu cần lại.'))
    db.commit()
    return snapshot(db, session)


@router.delete('/session')
def end_session(response: Response, session: WidgetSession = Depends(require_chat_session), db: Session = Depends(get_db)):
    db.execute(update(Conversation).where(Conversation.id == session.conversation_id).values(status='closed'))
    complete_tickets(db, session.conversation_id, 'closed')
    if isinstance(session, CustomerSession):
        account = db.get(CustomerAccount, session.account_id)
        conversation = Conversation(id=str(uuid4()), customer_id=account.customer_id, channel='website')
        db.add(conversation)
        db.flush()
        session.conversation_id = conversation.id
        db.commit()
        return snapshot(db, session)
    db.delete(session)
    db.commit()
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    return {'status': 'ended'}
