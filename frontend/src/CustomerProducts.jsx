import React, { useEffect, useRef, useState } from 'react';
import { ExternalLink, MessageSquare, ShoppingCart, X } from 'lucide-react';

const vnd = price => price == null ? 'Liên hệ' : `${price.toLocaleString('vi-VN')}₫`;

// Result of an order: VietQR transfer details, or what to prepare for cash on delivery.
export function PaymentPanel({ order, payment, onOrders, onClose, heading = 'ĐÃ TẠO ĐƠN HÀNG', facts = true }) {
  const cod = order.payment_method === 'cod';
  return <section className="paymentPanel" aria-label={`Thanh toán đơn ${order.order_id}`}>
    <header><div><small>{heading}</small><h2>{facts ? order.order_id : `Chuyển khoản cho đơn ${order.order_id}`}</h2></div>
      {onClose && <button type="button" className="iconButton" onClick={onClose} aria-label="Đóng"><X size={16} aria-hidden="true" /></button>}</header>
    {facts && <dl className="paymentFacts">
      {order.product_name && <div><dt>Sản phẩm</dt><dd>{order.product_name} × {order.quantity}</dd></div>}
      <div><dt>Thành tiền</dt><dd>{vnd(payment.amount)}</dd></div>
      {order.address && <div><dt>Giao đến</dt><dd>{order.recipient_name} · {order.phone}<br />{order.address}</dd></div>}
    </dl>}
    {cod ? <p className="paymentDemo paymentCod">Thanh toán khi nhận hàng: chuẩn bị <b>{vnd(payment.amount)}</b> khi nhận. Nhân viên sẽ gọi xác nhận trước khi giao.</p> : <>
      {payment.pay_amount !== payment.amount && <p className="paymentDemo">Bản demo: chỉ chuyển {vnd(payment.pay_amount)} (giá ÷ {payment.divisor}).</p>}
      {payment.ready ? <div className="paymentQr">
        <img src={payment.qr_url} alt={`Mã VietQR chuyển ${vnd(payment.pay_amount)} cho đơn ${order.order_id}`} width="220" height="220" />
        <dl className="paymentFacts">
          <div><dt>Ngân hàng</dt><dd>{payment.bank_name}</dd></div>
          <div><dt>Số tài khoản</dt><dd>{payment.account_no}</dd></div>
          <div><dt>Chủ tài khoản</dt><dd>{payment.account_name}</dd></div>
          <div><dt>Số tiền chuyển</dt><dd><b>{vnd(payment.pay_amount)}</b></dd></div>
          <div><dt>Nội dung</dt><dd><b>{payment.content}</b></dd></div>
        </dl>
        <p>Quét mã bằng ứng dụng ngân hàng. Nhân viên xác nhận khi nhận được tiền; trạng thái đơn chuyển sang Đã thanh toán.</p>
      </div> : <p className="paymentDemo">Cửa hàng chưa cấu hình tài khoản nhận tiền. Nhân viên sẽ liên hệ hướng dẫn thanh toán.</p>}
    </>}
    {onOrders && <button type="button" className="paymentOrders" onClick={onOrders}>Xem đơn hàng của tôi</button>}
  </section>;
}

const PHONE = /^(?:\+?84|0)[35789]\d{8}$/;
const cleanPhone = value => value.replace(/[\s.\-()]/g, '');

function Checkout({ product, request, onClose, onOrders, onExpired }) {
  const [quantity, setQuantity] = useState('1'), [busy, setBusy] = useState(false), [error, setError] = useState(''), [result, setResult] = useState(null);
  const [form, setForm] = useState({ recipient_name: '', phone: '', address: '', note: '', payment_method: '' }), [bankReady, setBankReady] = useState(null);
  const input = useRef(null);
  useEffect(() => { input.current?.focus(); }, []);
  // Prefill with the last delivery details of this account; bank transfer only when the shop has set its account.
  useEffect(() => {
    const controller = new AbortController();
    request('/checkout', { signal: controller.signal }).then(data => {
      if (controller.signal.aborted) return;
      setBankReady(Boolean(data.bank_ready));
      setForm(current => ({ ...current, recipient_name: current.recipient_name || data.recipient_name || '', phone: current.phone || data.phone || '',
        address: current.address || data.address || '', payment_method: current.payment_method || (data.bank_ready ? 'bank' : 'cod') }));
    }).catch(e => { if (!controller.signal.aborted) { setBankReady(false); setForm(current => ({ ...current, payment_method: current.payment_method || 'cod' })); if (e.status === 401) onExpired?.(); } });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const close = event => { if (event.key === 'Escape' && !busy) onClose(result); };
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [busy, result]);
  const count = Number(quantity), validCount = Number.isInteger(count) && count >= 1 && count <= product.stock;
  const phoneOk = PHONE.test(cleanPhone(form.phone)), addressOk = form.address.trim().length >= 10, nameOk = form.recipient_name.trim().length >= 2;
  const valid = validCount && phoneOk && addressOk && nameOk && form.payment_method;
  const field = name => event => { setForm(current => ({ ...current, [name]: event.target.value })); setError(''); };
  async function submit(event) {
    event.preventDefault();
    if (!valid) { setError(!validCount ? `Nhập số lượng từ 1 đến ${product.stock}.` : !nameOk ? 'Nhập họ tên người nhận.' : !phoneOk ? 'Số điện thoại di động Việt Nam gồm 10 số, ví dụ 0912345678.' : 'Nhập địa chỉ nhận hàng đầy đủ.'); return; }
    setBusy(true); setError('');
    try {
      setResult(await request(`/products/${encodeURIComponent(product.id)}/buy`, { method: 'POST', body: JSON.stringify({
        quantity: count, recipient_name: form.recipient_name.trim(), phone: cleanPhone(form.phone), address: form.address.trim(),
        note: form.note.trim() || null, payment_method: form.payment_method }) }));
    } catch (e) {
      setError(e.message);
      if (e.status === 401) onExpired?.();
    } finally { setBusy(false); }
  }
  return <div className="checkoutOverlay" onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose(result); }}>
    <div className="checkoutDialog" role="dialog" aria-modal="true" aria-labelledby="checkoutTitle">
      {result ? <PaymentPanel order={result.order} payment={result.payment} onOrders={() => onOrders(result)} onClose={() => onClose(result)} />
        : <form onSubmit={submit} noValidate>
          <header><div><small>TẠO ĐƠN HÀNG</small><h2 id="checkoutTitle">{product.name}</h2></div>
            <button type="button" className="iconButton" onClick={() => onClose(null)} aria-label="Đóng" disabled={busy}><X size={16} aria-hidden="true" /></button></header>
          <dl className="paymentFacts"><div><dt>Đơn giá</dt><dd>{vnd(product.price)}</dd></div><div><dt>Tồn kho</dt><dd>Còn {product.stock}</dd></div></dl>
          <label>Số lượng<input ref={input} type="number" inputMode="numeric" min="1" max={product.stock} step="1" value={quantity}
            onChange={event => { setQuantity(event.target.value); setError(''); }} required aria-describedby="checkoutTotal" /></label>
          <p id="checkoutTotal" className="checkoutTotal">{validCount ? <>Thành tiền: <b>{vnd(product.price * count)}</b></> : `Nhập số lượng từ 1 đến ${product.stock}.`}</p>
          <fieldset className="checkoutGroup"><legend>Giao hàng</legend>
            <label>Họ tên người nhận<input value={form.recipient_name} onChange={field('recipient_name')} maxLength={80} autoComplete="name" required /></label>
            <label>Số điện thoại<input value={form.phone} onChange={field('phone')} type="tel" inputMode="tel" maxLength={20} autoComplete="tel" placeholder="0912345678" required aria-invalid={form.phone !== '' && !phoneOk} /></label>
            <label>Địa chỉ nhận hàng<textarea value={form.address} onChange={field('address')} rows={2} maxLength={300} autoComplete="street-address" placeholder="Số nhà, đường, phường/xã, quận/huyện, tỉnh/thành" required /></label>
            <label>Ghi chú (không bắt buộc)<input value={form.note} onChange={field('note')} maxLength={300} placeholder="Ví dụ: giao giờ hành chính" /></label>
          </fieldset>
          <fieldset className="checkoutGroup checkoutMethods"><legend>Thanh toán</legend>
            <label className={bankReady === false ? 'disabled' : ''}><input type="radio" name="payment_method" value="bank" checked={form.payment_method === 'bank'} onChange={field('payment_method')} disabled={bankReady === false} />
              <span><b>Chuyển khoản (VietQR)</b><small>{bankReady === false ? 'Cửa hàng chưa bật chuyển khoản' : 'Nhận mã QR ngay sau khi đặt'}</small></span></label>
            <label><input type="radio" name="payment_method" value="cod" checked={form.payment_method === 'cod'} onChange={field('payment_method')} />
              <span><b>Thanh toán khi nhận hàng</b><small>Trả tiền mặt cho nhân viên giao hàng</small></span></label>
          </fieldset>
          <div className="checkoutActions">{error && <p className="widgetError" role="alert">{error}</p>}
            <button type="submit" className="checkoutSubmit" disabled={busy || !form.payment_method}>{busy ? 'Đang tạo đơn...' : form.payment_method === 'cod' ? 'Đặt hàng' : 'Đặt hàng và lấy mã QR'}</button></div>
        </form>}
    </div>
  </div>;
}

// Same catalogue as the Telegram /products command; staff manage it on the Sản phẩm page.
export default function CustomerProducts({ request, onAsk, signedIn = false, onLogin, onOrders, onExpired }) {
  const [data, setData] = useState(null), [error, setError] = useState(''), [category, setCategory] = useState(''), [buying, setBuying] = useState(null), [version, setVersion] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    request('/products', { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [version]);
  const items = data ? data.products.filter(product => !category || product.category === category) : [];
  // Reload stock after an order so the card shows what is left.
  function closeCheckout(result) { setBuying(null); if (result) setVersion(v => v + 1); }
  return <section className="portalPage productsPage" aria-label="Sản phẩm">
    <div className="portalPageHead"><div><h1>Sản phẩm</h1><p>Giá minh họa cho bản demo đồ án, có thể thay đổi. Bấm Mua ngay để tạo đơn và nhận mã VietQR; hỏi trợ lý về bảo hành, trả góp.</p></div></div>
    {error && <p className="widgetError" role="alert">{error}</p>}
    {!data && !error && <p className="historyState" role="status">Đang tải sản phẩm...</p>}
    {data && !data.products.length && <div className="portalEmpty"><p>Cửa hàng chưa đăng sản phẩm nào.</p></div>}
    {data && data.products.length > 0 && <>
      <div className="historyChips productChips" role="group" aria-label="Nhóm sản phẩm">
        {[{ id: '', label: 'Tất cả', count: data.products.length }, ...data.categories].map(group =>
          <button type="button" key={group.id} aria-pressed={category === group.id} onClick={() => setCategory(group.id)}>{group.label} ({group.count})</button>)}
      </div>
      <div className="productGrid">{items.map(product => <article key={product.id} className="productCard">
        <h2>{product.name}</h2>
        <p className="productPrice">{vnd(product.price)}</p>
        <span className={`statusPill ${product.stock > 0 ? 'order-delivered' : 'order-cancelled'}`}>{product.stock > 0 ? `Còn ${product.stock}` : 'Hết hàng'}</span>
        {product.description && <p className="productDescription">{product.description}</p>}
        <div className="productActions">
          {product.price != null && product.stock > 0 && (signedIn
            ? <button type="button" className="productBuy" onClick={() => setBuying(product)}><ShoppingCart size={15} aria-hidden="true" />Mua ngay</button>
            : onLogin && <button type="button" className="productBuy" onClick={onLogin} title="Đơn hàng được lưu vào tài khoản của bạn"><ShoppingCart size={15} aria-hidden="true" />Đăng nhập để mua</button>)}
          <button type="button" onClick={() => onAsk(`Mua ${product.name} thì được bảo hành và trả góp thế nào?`)}><MessageSquare size={15} aria-hidden="true" />Hỏi trợ lý</button>
          {product.url && <a href={product.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={15} aria-hidden="true" />Xem trên website</a>}
        </div>
      </article>)}</div>
    </>}
    {buying && <Checkout product={buying} request={request} onClose={closeCheckout} onExpired={onExpired}
      onOrders={result => { closeCheckout(result); onOrders?.(result.order.order_id, result.order); }} />}
  </section>;
}
