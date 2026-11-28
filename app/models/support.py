from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base

def now_utc() -> datetime: return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="agent")
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[int]

class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    conversations: Mapped[list["Conversation"]] = relationship(back_populates="customer")

class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'handoff_requested', 'assigned', 'resolved', 'closed')", name="ck_conversations_status"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_conversations_priority"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    channel: Mapped[str] = mapped_column(String(32), default="website")
    status: Mapped[str] = mapped_column(String(32), default="open")
    assigned_agent_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    last_customer_message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), default="normal")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    customer: Mapped[Customer] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan",
        foreign_keys="Message.conversation_id")

class ConversationRead(Base):
    __tablename__ = "conversation_reads"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(64))
    message_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class WidgetSession(Base):
    __tablename__ = "widget_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), unique=True)
    expires_at: Mapped[int] = mapped_column(index=True)

class CustomerAccount(Base):
    __tablename__ = "customer_accounts"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), unique=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class CustomerEmailToken(Base):
    __tablename__ = "customer_email_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("customer_accounts.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[int] = mapped_column(index=True)
    expires_at: Mapped[int] = mapped_column(index=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False)

class CustomerSession(Base):
    __tablename__ = "customer_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("customer_accounts.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    expires_at: Mapped[int] = mapped_column(index=True)

class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index('ix_messages_conversation_created_id', 'conversation_id', 'created_at', 'id'),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    sender_type: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    external_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    citations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    tool_trace: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reply_to_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Telegram inline keyboard for bot replies: [[{"text": ..., "data": ...}], ...]; ignored on the website.
    buttons: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Telegram photo sent with the reply (e.g. the VietQR payment image); the text becomes its caption.
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    conversation: Mapped[Conversation] = relationship(
        back_populates="messages", foreign_keys=[conversation_id])

class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        Index('ix_tickets_conversation_created', 'conversation_id', 'created_at'),
        CheckConstraint("status IN ('open', 'assigned', 'resolved', 'closed')", name="ck_tickets_status"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_tickets_priority"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    status: Mapped[str] = mapped_column(String(32), default="open")
    priority: Mapped[str] = mapped_column(String(16), default="normal")
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    completion_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("status IN ('processing', 'paid', 'shipping', 'shipped', 'delivered', 'cancelled')", name="ck_orders_status"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    status: Mapped[str] = mapped_column(String(32), default="processing")
    tracking_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Orders placed in the Telegram shop (v14): one product line and the bank transfer amount.
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # VND, unit_price × quantity
    pay_amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # VND to transfer (amount / demo divisor)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=now_utc)
    # Shop orders (v15): delivery details and payment method; staff-created orders leave them empty.
    recipient_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    delivery_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(8), nullable=True)  # 'bank' (VietQR) or 'cod'
    source: Mapped[str | None] = mapped_column(String(16), nullable=True)  # 'telegram' or 'website'

class OrderAccess(Base):
    __tablename__ = "order_access"
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    issued_by_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[int]
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)

class ConversationNote(Base):
    """Staff-only note on a conversation. Kept out of `messages` so customer views and channels never see it."""
    __tablename__ = "conversation_notes"
    __table_args__ = (Index('ix_conversation_notes_conversation_created', 'conversation_id', 'created_at'),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class ConversationEvent(Base):
    """Steps the timeline cannot derive from tickets: staff accepted, customer cancelled a handoff."""
    __tablename__ = "conversation_events"
    __table_args__ = (
        Index('ix_conversation_events_conversation_created', 'conversation_id', 'created_at'),
        CheckConstraint("kind IN ('accepted', 'handoff_cancelled')", name="ck_conversation_events_kind"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    kind: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

PRODUCT_CATEGORIES = ('phone', 'laptop', 'tablet', 'watch', 'accessory', 'other')

class Product(Base):
    """Store catalogue managed by staff; the Telegram /products command lists active ones."""
    __tablename__ = "products"
    __table_args__ = (
        Index('ix_products_category_name', 'category', 'name'),
        CheckConstraint("category IN ('phone', 'laptop', 'tablet', 'watch', 'accessory', 'other')", name="ck_products_category"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(16))
    price: Mapped[int | None] = mapped_column(Integer, nullable=True)  # VND; None = liên hệ
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)  # kept equal to stock > 0
    stock: Mapped[int] = mapped_column(Integer, default=0)  # units available; the Telegram shop decrements it
    active: Mapped[bool] = mapped_column(Boolean, default=True)  # hidden from customers when False
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class TelegramCursor(Base):
    __tablename__ = "telegram_cursors"
    bot_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    next_update_id: Mapped[int] = mapped_column(BigInteger, default=0)

class TelegramPeer(Base):
    __tablename__ = "telegram_peers"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(32), index=True)
    chat_id: Mapped[str] = mapped_column(String(32))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), unique=True)
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)
    # "Mua ngay" pressed: the next number the customer sends is the quantity (expires after 15 minutes).
    pending_product_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pending_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Checkout steps after the quantity (v15): quantity → phone → address → payment method.
    pending_step: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pending_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pending_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pending_address: Mapped[str | None] = mapped_column(String(300), nullable=True)

class AppSetting(Base):
    """Small admin-edited settings stored as JSON, e.g. key 'payment' for the VietQR bank account."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)

class TelegramUpdate(Base):
    __tablename__ = "telegram_updates"
    __table_args__ = (
        CheckConstraint("state IN ('pending', 'processing', 'done')", name="ck_telegram_updates_state"),
    )
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(32), index=True)
    update_id: Mapped[int] = mapped_column(BigInteger)
    peer_id: Mapped[str] = mapped_column(ForeignKey("telegram_peers.id"))
    content: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="pending")
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)

class TelegramDelivery(Base):
    __tablename__ = "telegram_deliveries"
    __table_args__ = (
        CheckConstraint("state IN ('pending', 'sending', 'sent', 'failed', 'uncertain', 'skipped')", name="ck_telegram_deliveries_state"),
    )
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id"), primary_key=True)
    state: Mapped[str] = mapped_column(String(16), default="pending")
    error: Mapped[str | None] = mapped_column(String(80), nullable=True)
    external_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint("status IN ('uploaded', 'processing', 'indexed', 'failed', 'deleting')", name="ck_knowledge_documents_status"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="uploaded")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    index_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id"))
    chunk_index: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(255))
    page: Mapped[int | None] = mapped_column(nullable=True)
    location: Mapped[str | None] = mapped_column(String(160), nullable=True)
