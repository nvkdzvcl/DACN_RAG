"""Demo data so `docker compose up -d` gives a working system: accounts, catalogue, orders and policies.

With DEMO_SEED=true the API seeds on startup, in a background thread:
  1. staff accounts `admin` and `agent` and the customer account DEMO_CUSTOMER_EMAIL (email already verified),
     each only when its password variable is set (DEMO_ADMIN_PASSWORD, DEMO_AGENT_PASSWORD, DEMO_CUSTOMER_PASSWORD);
  2. the demo product catalogue (app/demo/products.json, upsert by name);
  3. three sample orders for the demo customer (once);
  4. the FPT Shop policy documents in DEMO_KNOWLEDGE_DIR, indexed as soon as Ollama answers embeddings.
Every step is idempotent: restarting the stack never duplicates data or resets passwords that were changed.
Embedded Qdrant allows one process, so seeding runs inside the API; the CLI is for a stopped API:

    python -m app.demo_seed --env-file .env
"""
import argparse
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
STAFF = (('admin', 'admin', 'Quản trị Demo', 'DEMO_ADMIN_PASSWORD'), ('agent', 'agent', 'Nhân viên Demo', 'DEMO_AGENT_PASSWORD'))
# IDs follow the order pattern the chat recognises (DH + letters/digits), so "Kiểm tra đơn hàng #DHDEMO0002" works.
ORDERS = (('DHDEMO0001', 'delivered', 'VN2026112801', 'bank', 3), ('DHDEMO0002', 'shipping', 'VN2026112802', 'cod', 1),
          ('DHDEMO0003', 'processing', None, 'cod', 0))
LEGACY_IDS = {'DH-DEMO-0001': 'DHDEMO0001', 'DH-DEMO-0002': 'DHDEMO0002', 'DH-DEMO-0003': 'DHDEMO0003'}


def enabled():
    return os.getenv('DEMO_SEED', '').strip().lower() in ('1', 'true', 'yes')


def seed_accounts(db):
    """Creates missing demo accounts; returns the demo customer's id (or None)."""
    from app.core.auth import hash_password
    from app.models.support import Customer, CustomerAccount, User
    for username, role, name, variable in STAFF:
        password = os.getenv(variable, '')
        if password and len(password) >= 12 and db.query(User).filter_by(username=username).first() is None:
            db.add(User(id=str(uuid4()), username=username, display_name=name, role=role, password_hash=hash_password(password)))
    email = os.getenv('DEMO_CUSTOMER_EMAIL', 'khachhang@example.com').strip().lower()
    account = db.query(CustomerAccount).filter_by(email=email).first()
    if account is None and os.getenv('DEMO_CUSTOMER_PASSWORD'):
        customer = Customer(id=str(uuid4()), display_name='Khách hàng Demo', email=email)
        db.add(customer)
        db.flush()
        account = CustomerAccount(id=str(uuid4()), customer_id=customer.id, email=email, email_verified=True,
                                  password_hash=hash_password(os.environ['DEMO_CUSTOMER_PASSWORD']))
        db.add(account)
    db.commit()
    return account.customer_id if account else None


def seed_products(db):
    from app.import_products import load_catalogue, upsert
    created, _, _ = upsert(db, load_catalogue())
    db.commit()
    return created


def seed_orders(db, customer_id):
    """Three orders for the demo customer, so Tra đơn, /orders and the staff list have content."""
    from sqlalchemy import update
    from app.models.support import Order, OrderAccess, Product
    # Seeds before 29/11/2026 used DH-DEMO-000N, which the chat cannot read as an order ID: rename them.
    for old, new in LEGACY_IDS.items():
        # Orders with access codes are left alone (foreign keys); demo orders normally have none.
        if (db.get(Order, old) is not None and db.get(Order, new) is None
                and db.query(OrderAccess).filter_by(order_id=old).first() is None):
            db.execute(update(Order).where(Order.id == old).values(id=new))
    db.commit()
    if customer_id is None or db.query(Order).filter_by(customer_id=customer_id).first():
        return 0
    products = db.query(Product).filter(Product.active.is_(True), Product.price.isnot(None)).order_by(Product.name).limit(3).all()
    now = datetime.now(timezone.utc)
    created = 0
    for (order_id, status, tracking, method, days), product in zip(ORDERS, products):
        if db.get(Order, order_id):
            continue
        db.add(Order(id=order_id, customer_id=customer_id, status=status, tracking_code=tracking, product_id=product.id,
                     quantity=1, unit_price=product.price, amount=product.price,
                     pay_amount=product.price // 1000 if method == 'bank' else None, payment_method=method, source='website',
                     recipient_name='Khách hàng Demo', phone='0912345678', address='12 Lê Lợi, Bến Nghé, Quận 1, TP.HCM',
                     created_at=now - timedelta(days=days)))
        created += 1
    db.commit()
    return created


def wait_for_embeddings(timeout):
    """Ollama pulls models on its first start (minutes); retry until an embedding call works."""
    from app.rag.ollama import ProviderError, embed
    deadline = time.monotonic() + timeout
    while True:
        try:
            embed(['kiểm tra kết nối'])
            return True
        except ProviderError:
            if time.monotonic() > deadline:
                return False
            time.sleep(10)


def seed_knowledge(db):
    """Uploads each policy file once (by content hash) and re-indexes demo files that failed earlier."""
    import hashlib
    from fastapi import HTTPException
    from app.models.support import KnowledgeDocument
    from app.services.document_service import index_document, knowledge_root, save_document
    folder = Path(os.getenv('DEMO_KNOWLEDGE_DIR', ROOT / 'knowledge' / 'fptshop'))
    indexed = 0
    for path in sorted(folder.glob('*.md')):
        content = path.read_bytes()
        record = db.query(KnowledgeDocument).filter_by(file_hash=hashlib.sha256(content).hexdigest()).first()
        try:
            if record is None:
                indexed += save_document(db, path.name, content, knowledge_root())['status'] == 'indexed'
            elif record.status == 'failed':
                indexed += index_document(db, record)['status'] == 'indexed'
        except HTTPException as exc:  # another upload is running: the next start picks it up
            log.warning('Demo document %s skipped: %s', path.name, exc.detail)
    return indexed


def run(wait_seconds=1800):
    from app.db.migrations import migrate
    from app.db.session import SessionLocal, engine
    migrate(engine)
    with SessionLocal() as db:
        customer_id = seed_accounts(db)
        products = seed_products(db)
        orders = seed_orders(db, customer_id)
    print(f'Demo seed: accounts ready, {products} new products, {orders} new orders', flush=True)
    if not wait_for_embeddings(wait_seconds):
        print('Demo seed: Ollama embeddings unavailable; policy documents not indexed yet (restart to retry)', flush=True)
        return
    with SessionLocal() as db:
        print(f'Demo seed: {seed_knowledge(db)} policy documents indexed', flush=True)


def start():
    """Background thread for the API process when DEMO_SEED=true; startup does not wait for Ollama."""
    if not enabled():
        return None

    def work():
        try:
            run()
        except Exception:
            log.exception('Demo seed failed')

    thread = threading.Thread(target=work, name='demo-seed', daemon=True)
    thread.start()
    return thread


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--env-file', type=Path)
    args = parser.parse_args()
    if args.env_file:
        from dotenv import load_dotenv
        load_dotenv(args.env_file, override=False)
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    run(wait_seconds=60)


if __name__ == '__main__':
    main()
