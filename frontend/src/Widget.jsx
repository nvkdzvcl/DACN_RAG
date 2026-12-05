import { ThemeToggle } from './Theme';
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { RichText } from './RichText';
import { Bot, Send, UserRound, MessageSquare, PackageSearch, BookOpen, ArrowRight, History, Search as SearchIcon, X, Headphones, Headset, ArrowDown, Info, Package, Check, ChevronDown, ShoppingBag } from 'lucide-react';

import './widget.css';
import MessageInput from './MessageInput';
import { WIDGET_EVENTS, liveLoop } from './live';
import './portal.css';
import { CustomerHistory, CustomerProfile } from './CustomerAccount';
import CustomerProducts, { PaymentPanel } from './CustomerProducts';
import AuthLayout, { AuthInput } from './AuthLayout';
import CustomerEmail, { takeEmailLink } from './CustomerEmail';
import { clearDrafts, useDrafts } from './drafts';
import PasswordRules from './PasswordRules';
import { citationLabel, conversationStatuses, formatDateTime, formatDue, formatMinutes, initials, parse } from './shared';
import './redesign.css';
import './redesign-pages.css';

const statuses = conversationStatuses;
const senders = { customer: 'Bạn', ai: 'Trợ lý AI', agent: 'Nhân viên', system: 'Thông báo' };
const orderStatuses = { processing: 'Đang xử lý', paid: 'Đã thanh toán', shipping: 'Đang giao', shipped: 'Đã gửi hàng', delivered: 'Đã giao', cancelled: 'Đã hủy' };
const suggestions = ['Hoàn tiền về thẻ đã thanh toán mất mấy ngày?', 'Khi nhận hàng cần kiểm tra những gì?', 'Bao nhiêu tiền thì được 1 điểm thành viên?', 'Thu cũ đổi mới cần chuẩn bị gì trước khi mang máy đến?'];
const PASSWORD_RULE = String.raw`(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9\s]).{8,128}`;
const PASSWORD_HINT = 'Tối thiểu 8 ký tự, gồm chữ hoa, chữ thường, chữ số và ký tự đặc biệt.';
const policyGroups = [['Đổi & Trả hàng', 'Lỗi nhà sản xuất, đổi ý, phí', 'Điện thoại mới bị lỗi trong 30 ngày đầu có được đổi máy không?'], ['Bảo hành', 'Thời hạn và trường hợp không bảo hành', 'Thời gian bảo hành bắt đầu tính từ khi nào?'], ['Giao nhận', 'Thời gian, phí và kiểm hàng', 'Giao tủ lạnh từ cửa hàng về nhà xa 40 km có mất phí không?'], ['Thanh toán', 'Phương thức và hoàn tiền', 'Cửa hàng nhận những phương thức thanh toán nào?'], ['Trả góp', 'Thẻ tín dụng, công ty tài chính', 'Trả góp qua Home PayLater cần điều kiện gì?'], ['Khiếu nại & Góp ý', 'Kênh tiếp nhận và thời hạn', 'Tổng đài chăm sóc khách hàng hoạt động mấy giờ?']];
async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`/api/v1/widget${path}`, { ...options, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Protection': '1' } });
  } catch (cause) {
    if (cause.name === 'AbortError') throw cause;
    throw Object.assign(new Error('Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại; nội dung đang soạn vẫn được giữ.'), { status: 0 });
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    // Server-side 5xx details are not written for customers; show a stable Vietnamese message instead.
    const detail = response.status < 500 && typeof data.detail === 'string' ? data.detail : null;
    const error = new Error(detail || (response.status >= 500 ? `Hệ thống đang gặp sự cố (HTTP ${response.status}). Vui lòng thử lại sau ít phút.` : `Không gửi được yêu cầu (HTTP ${response.status}).`));
    error.status = response.status; throw error;
  }
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Không kết nối được dịch vụ hỗ trợ.');
  return data;
}

// Order steps are inferred from the current status only; the backend keeps no per-step timestamps.
const orderSteps = ['Đã đặt', 'Đã thanh toán', 'Đang giao', 'Đã giao'];
const orderStep = { processing: 0, paid: 1, shipping: 2, shipped: 2, delivered: 3 };
// " · đã chờ 2 giờ 5 phút · nhân viên phản hồi trước 14:30": a wait of days reads in days, and a passed deadline says so with its date.
function waitingText(handoff) {
  const requested = parse(handoff.requested_at), due = parse(handoff.due_at);
  const waited = requested ? ` · đã chờ ${formatMinutes(Math.max(1, Math.round((Date.now() - requested.getTime()) / 60000)))}` : '';
  if (!due) return waited;
  return waited + (due.getTime() < Date.now() ? ` · đã quá thời gian phản hồi dự kiến (${formatDue(due)}), nhân viên sẽ phản hồi sớm nhất có thể` : ` · nhân viên phản hồi trước ${formatDue(due)}`);
}
function OrderResult({ order, onAsk, onHandoff }) {
  const label = order.awaiting_payment ? 'Chờ thanh toán' : orderStatuses[order.status] || order.status, step = orderStep[order.status];
  const [payment, setPayment] = useState(null), [payError, setPayError] = useState(''), [payBusy, setPayBusy] = useState(false);
  async function showPayment() {
    setPayBusy(true); setPayError('');
    try { setPayment((await request(`/orders/${encodeURIComponent(order.order_id)}/payment`)).payment); }
    catch (error) { setPayError(error.message); }
    finally { setPayBusy(false); }
  }
  return <article className="portalOrderResult" role="status">
    <header><h2>{order.order_id}</h2><span className={`statusPill order-${order.status}`}>{label}</span></header>
    <dl className="orderTiles">{order.product_name && <div><dt>Sản phẩm</dt><dd>{order.product_name} × {order.quantity} · {order.amount?.toLocaleString('vi-VN')}₫</dd></div>}{order.payment_method && <div><dt>Thanh toán</dt><dd>{order.payment_method === 'cod' ? 'Khi nhận hàng' : 'Chuyển khoản VietQR'}</dd></div>}{order.address && <div><dt>Giao đến</dt><dd>{order.recipient_name} · {order.phone}<br />{order.address}</dd></div>}<div><dt>Mã vận đơn</dt><dd>{order.tracking_code || 'Chưa có mã vận đơn'}</dd></div><div><dt>Trạng thái</dt><dd>{label}</dd></div></dl>
    {order.awaiting_payment && (payment ? <PaymentPanel order={order} payment={payment} heading="THANH TOÁN" facts={false} onClose={() => setPayment(null)} />
      : <div className="orderPay"><button type="button" onClick={showPayment} disabled={payBusy}>{payBusy ? 'Đang tải...' : 'Thanh toán bằng VietQR'}</button>{payError && <p className="widgetError" role="alert">{payError}</p>}</div>)}
    {step === undefined ? <p className="orderCancelled">{order.status === 'cancelled' ? 'Đơn hàng đã hủy. Nếu bạn đã thanh toán, hỏi trợ lý về hoàn tiền hoặc gặp nhân viên.' : 'Trạng thái đơn: ' + label + '.'}</p>
      : <ol className="orderSteps" aria-label="Tiến trình đơn hàng">{orderSteps.map((name, i) => <li key={name} className={i < step || order.status === 'delivered' ? 'done' : i === step ? 'current' : ''} aria-current={i === step ? 'step' : undefined}><span aria-hidden="true">{(i < step || order.status === 'delivered') && <Check size={13} strokeWidth={3} />}</span>{name}</li>)}</ol>}
    <footer><span>Có vấn đề với đơn này?</span><button type="button" onClick={onAsk}>Hỏi trợ lý về đổi trả</button>{onHandoff && <button type="button" onClick={onHandoff}>Gặp nhân viên</button>}</footer>
  </article>;
}

export default function Widget() {
  const [emailAction, setEmailAction] = useState(takeEmailLink);
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [handoffBusy, setHandoffBusy] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [messageCursors, setMessageCursors] = useState([]);
  const [name, setName] = useState('');
  const [savedDrafts, saveDrafts, draftError] = useDrafts('widget');
  const draft = savedDrafts.drafts[session?.conversation_id] || '';
  const setDraft = value => { if (session) saveDrafts(previous => ({ ...previous, drafts: { ...previous.drafts, [session.conversation_id]: value } })); };
  const [error, setError] = useState('');
  const [connectionError, setConnectionError] = useState('');
  const [notice, setNotice] = useState('');
  const [successModal, setSuccessModal] = useState(false);
  const [passwordDraft, setPasswordDraft] = useState('');
  // Ghi nhớ đăng nhập: 30-day session; unticked, the session ends with the browser (24 hours at most).
  const [remember, setRemember] = useState(false);
  const [toast, setToast] = useState('');
  const [retry, setRetry] = useState(0);
  const [view, setView] = useState('messages');
  const [authMode, setAuthMode] = useState('login');
  const [orderId, setOrderId] = useState('');
  const [orderResult, setOrderResult] = useState(null);
  const [orderError, setOrderError] = useState('');
  const [orderLoading, setOrderLoading] = useState(false);
  const [myOrders, setMyOrders] = useState(null);
  const [codeOpen, setCodeOpen] = useState(false);
  const embedded = new URLSearchParams(window.location.search).get('embed') === '1';
  const sequence = useRef(0);
  const pending = savedDrafts.pending[session?.conversation_id];
  const handoffId = useRef(null);
  const log = useRef(null);
  const nearBottom = useRef(true);
  const [atLatest, setAtLatest] = useState(true);
  const [hasNewMessages, setHasNewMessages] = useState(false);
  const closed = session?.status === 'closed';
  const messageBefore = session?.message_page.before || null;
  const pendingBlocksSend = Boolean(pending && pending.content !== draft.trim());

  useEffect(() => {
    function readLink() { const action = takeEmailLink(); if (action) setEmailAction(action); }
    window.addEventListener('hashchange', readLink);
    return () => window.removeEventListener('hashchange', readLink);
  }, []);
  function emailComplete(mode, message) {
    if (mode === 'reset') clearIdentity(message);
    else if (mode === 'register-code') {
      setSuccessModal(true);
      setEmailAction(null); setAuthMode('guest'); setView('messages'); setRetry(n => n + 1);
      return;
    } else setNotice(message);
    setEmailAction(null); setRetry(n => n + 1);
  }
  function apply(data, version) {
    if (typeof data.conversation_id !== 'string' || !Array.isArray(data.messages) || !data.message_page) throw new Error('Dữ liệu hội thoại không hợp lệ.');
    if (version === sequence.current) {
      setSession(data);
      if (!data.message_page.before) setMessageCursors([]);
    }
  }
  function fail(error, version) {
    if (version !== sequence.current) return;
    if (error.status === 401) clearIdentity();
    setError(error.message || 'Mất kết nối. Tin nhắn trong ô soạn vẫn được giữ.');
  }
  useEffect(() => {
    const controller = new AbortController();
    const version = ++sequence.current;
    setLoading(true);
    request('/session', { signal: controller.signal }).then(data => { if (!controller.signal.aborted) { apply(data, version); setAuthMode('guest');
      // An account that has not entered its email code cannot chat; reloading must return to the code screen.
      if (data.account && !data.account.email_verified) setEmailAction(current => current || { mode: 'register-code' }); } })
      .catch(error => { if (!controller.signal.aborted && error.status !== 401) fail(error, version); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [retry]);

  useEffect(() => {
    if (!session || busy || handoffBusy || loading || historyLoading) return;
    const controller = new AbortController();
    async function poll() {
      if (!document.hidden) {
        const version = ++sequence.current;
        try {
          const data = await request(`/session?${new URLSearchParams({ limit: 50, ...(messageBefore && { before: messageBefore }) })}`, { signal: controller.signal });
          if (!controller.signal.aborted && version === sequence.current) { apply(data, version); setConnectionError(''); }
        } catch (error) {
          if (!controller.signal.aborted && version === sequence.current) {
            if (error.status === 401) fail(error, version);
            else setConnectionError('Mất kết nối. Đang thử kết nối lại...');
          }
        }
      }
    }
    const stop = liveLoop({ url: WIDGET_EVENTS, signal: controller.signal, run: poll, delay: 3000 });
    return () => { controller.abort(); stop(); };
  }, [session?.conversation_id, messageBefore, busy, handoffBusy, loading, historyLoading]);

  useLayoutEffect(() => {
    nearBottom.current = !messageBefore;
    setAtLatest(!messageBefore); setHasNewMessages(false);
    if (log.current) log.current.scrollTop = messageBefore ? 0 : log.current.scrollHeight;
  }, [session?.conversation_id, messageBefore, loading, view]);
  useEffect(() => { if (log.current && nearBottom.current && !messageBefore) log.current.scrollTop = log.current.scrollHeight; }, [session?.messages.at(-1)?.id, busy, notice]);
  useEffect(() => {
    if (!messageBefore && !nearBottom.current) setHasNewMessages(true);
  }, [session?.messages.at(-1)?.id]);

  function jumpLatest() {
    if (log.current) { log.current.scrollTop = log.current.scrollHeight; log.current.focus({ preventScroll: true }); }
    nearBottom.current = true; setAtLatest(true); setHasNewMessages(false);
  }

  async function viewHistory(cursors) {
    if (busy || handoffBusy || historyLoading) return;
    const version = ++sequence.current;
    const before = cursors.at(-1) || null;
    setHistoryLoading(true); setError('');
    try {
      const data = await request(`/session?${new URLSearchParams({ limit: 50, ...(before && { before }) })}`);
      if (data.message_page?.before !== before) throw new Error('Dữ liệu trang tin nhắn không hợp lệ.');
      if (version === sequence.current) { apply(data, version); setMessageCursors(cursors); setConnectionError(''); }
    } catch (error) { fail(error, version); }
    finally { setHistoryLoading(false); }
  }

  async function start(event) {
    event.preventDefault(); setBusy(true); setError(''); setConnectionError(''); setNotice('');
    const version = ++sequence.current;
    try { apply(await request('/session', { method: 'POST', body: JSON.stringify({ display_name: name.trim() }) }), version); }
    catch (error) { fail(error, version); }
    finally { setBusy(false); }
  }
  async function send(event, retryPending = false) {
    event.preventDefault();
    const content = retryPending ? pending?.content : draft.trim();
    if (!content || busy || historyLoading || !session || closed || (!retryPending && pendingBlocksSend)) return;
    const targetId = session.conversation_id;
    const submission = pending?.content === content ? pending : { content, client_message_id: crypto.randomUUID() };
    saveDrafts(previous => ({ ...previous, pending: { ...previous.pending, [targetId]: submission } }));
    const submitted = draft.trim() === content ? draft : null;
    if (submitted !== null) setDraft('');
    const version = ++sequence.current;
    setBusy(true); setError(''); setNotice(''); nearBottom.current = true;
    try {
      const data = await request('/messages', { method: 'POST', body: JSON.stringify(submission) });
      apply(data, version);
      saveDrafts(previous => {
        const nextPending = { ...previous.pending }; delete nextPending[targetId];
        return { ...previous, pending: nextPending, drafts: previous.drafts[targetId] === submitted ? { ...previous.drafts, [targetId]: '' } : previous.drafts };
      });
      if (version === sequence.current && data.ai_error) setNotice('Tin nhắn đã được lưu nhưng AI chưa trả lời được. Bạn có thể chọn Gặp nhân viên.');
    } catch (error) {
      if (submitted !== null) saveDrafts(previous => previous.drafts[targetId] === '' ? { ...previous, drafts: { ...previous.drafts, [targetId]: submitted } } : previous);
      fail(error, version);
    } finally { setBusy(false); }
  }
  async function handoff() {
    if (handoffBusy || historyLoading) return;
    handoffId.current ||= crypto.randomUUID();
    const version = ++sequence.current;
    setHandoffBusy(true); setError(''); setNotice('');
    try { apply(await request('/handoff', { method: 'POST', body: JSON.stringify({ client_message_id: handoffId.current }) }), version); handoffId.current = null; }
    catch (error) { fail(error, version); }
    finally { setHandoffBusy(false); }
  }
  async function cancelHandoff() {
    if (handoffBusy || historyLoading) return;
    const version = ++sequence.current;
    setHandoffBusy(true); setError(''); setNotice('');
    try { apply(await request('/handoff/cancel', { method: 'POST' }), version); }
    catch (error) { fail(error, version); }
    finally { setHandoffBusy(false); }
  }
  function clearIdentity(message = '') {
    ++sequence.current; setSession(null); setMessageCursors([]); setView('messages');
    setOrderResult(null); setOrderId(''); setOrderError(''); setMyOrders(null); setConnectionError(''); setNotice(message);
    handoffId.current = null; setAuthMode(embedded ? 'guest' : 'login');
    setEmailAction(current => current?.mode === 'register-code' ? null : current);
  }
  function openAuth(mode) { setAuthMode(mode); setView('messages'); setError(''); setPasswordDraft(''); }
  useEffect(() => { if (!toast) return; const timer = setTimeout(() => setToast(''), 5000); return () => clearTimeout(timer); }, [toast]);
  async function authenticate(event) {
    event.preventDefault(); const fields = new FormData(event.currentTarget); setError('');
    if (authMode === 'register' && fields.get('password') !== fields.get('confirm')) { setError('Mật khẩu nhập lại chưa khớp.'); return; }
    const version = ++sequence.current; setBusy(true); setNotice('');
    try {
      const data = await request('/account/' + authMode, { method: 'POST', body: JSON.stringify({
        email: fields.get('email').trim(), password: fields.get('password'),
        ...(authMode === 'register' && { display_name: fields.get('display_name').trim() }),
        ...(authMode === 'login' && { remember })
      }) });
      // Registration and login of an unverified account both continue to the email code; chat stays locked until then.
      const unverified = Boolean(data.account && !data.account.email_verified);
      apply(data, version); if (!unverified) setAuthMode('guest'); setNotice(''); setMessageCursors([]); setOrderResult(null); setOrderId(''); setConnectionError('');
      if (unverified) {
        try {
          await request('/account/registration-verification-request', { method: 'POST' });
          setEmailAction({ mode: 'register-code', sent: true });
        } catch (mailError) {
          setNotice('Tài khoản đang chờ xác minh. Chưa vào hệ thống cho đến khi nhập mã 6 số.');
          setError(mailError.message);
          setEmailAction({ mode: 'register-code' });
        }
      }
      handoffId.current = null;
    } catch (error) { setError(error.message); }
    finally { setBusy(false); }
  }
  async function logout() {
    if (busy || handoffBusy || historyLoading) return;
    setBusy(true); setError('');
    try {
      await request('/account/logout', { method: 'POST' });
      saveDrafts({ drafts: {}, notes: {}, pending: {} }); clearDrafts('widget');
      clearIdentity('Đã đăng xuất. Lịch sử tài khoản vẫn được lưu.');
    }
    catch (error) { if (error.status === 401) clearIdentity(); else setError(error.message); }
    finally { setBusy(false); }
  }
  async function end() {
    const hasOrderAccess = session?.order_access?.some(access => access.expires_at > Date.now() / 1000);
    const prompt = session?.account ? 'Bắt đầu cuộc trò chuyện mới? Hội thoại hiện tại sẽ kết thúc; lịch sử vẫn lưu trong tài khoản.' + (hasOrderAccess ? ' Quyền tra đơn đã cấp sẽ hết hiệu lực.' : '') : 'Kết thúc hội thoại? Bạn sẽ không xem lại được lịch sử này trong widget. Nhân viên vẫn giữ lịch sử để hỗ trợ.';
    if (!window.confirm(prompt)) return;
    const version = ++sequence.current; setBusy(true); setError('');
    try {
      const data = await request('/session', { method: 'DELETE' });
      saveDrafts(previous => Object.fromEntries(Object.entries(previous).map(([field, entries]) => {
        const next = { ...entries }; delete next[session.conversation_id]; return [field, next];
      })));
      if (data.account) { apply(data, version); setOrderResult(null); setOrderId(''); setNotice('Đã bắt đầu cuộc trò chuyện mới.'); }
      else clearIdentity('Hội thoại đã kết thúc.');
    } catch (error) { fail(error, version); }
    finally { setBusy(false); }
  }

  async function redeem(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const version = ++sequence.current;
    setBusy(true); setError(''); setNotice('');
    try {
      const data = await request('/order-access', { method: 'POST', body: JSON.stringify({
        order_id: fields.get('order_id').trim().toUpperCase(), code: fields.get('code').trim()
      }) });
      apply(data, version); form.reset();
      if (version === sequence.current) setNotice('Đã cấp quyền tra đơn cho phiên này. Gửi mã đơn trong tin nhắn để tra cứu; hội thoại đã chuyển nhân viên vẫn do nhân viên hỗ trợ.');
    } catch (error) { fail(error, version); }
    finally { setBusy(false); }
  }

  async function inspectOrder(id, code) {
    const normalized = id.trim().toUpperCase();
    if (!normalized || !session || busy) return;
    const version = ++sequence.current;
    setBusy(true); setOrderLoading(true); setOrderError(''); setOrderResult(null);
    try {
      const permitted = myOrders?.some(order => order.order_id === normalized) || session.order_access?.some(access => access.order_id === normalized && access.expires_at > Date.now() / 1000);
      if (!permitted) {
        const updated = await request('/order-access', { method: 'POST', body: JSON.stringify({ order_id: normalized, code }) });
        apply(updated, version);
      }
      const result = await request(`/orders/${encodeURIComponent(normalized)}`);
      if (version === sequence.current) { setOrderResult(result); setOrderId(normalized); }
    } catch (error) {
      if (error.status === 401) fail(error, version);
      if (version === sequence.current) setOrderError(error.message);
    } finally { setBusy(false); setOrderLoading(false); }
  }
  function askSuggestion(question) { setDraft(question); setView('messages'); }
  // Orders attached to this customer by staff open without an access code; reload when the page or chat changes.
  useEffect(() => {
    if (view !== 'orders' || !session || authMode !== 'guest') return;
    const controller = new AbortController();
    request('/orders', { signal: controller.signal }).then(data => { if (!controller.signal.aborted) setMyOrders(Array.isArray(data.orders) ? data.orders : []); })
      .catch(error => { if (!controller.signal.aborted) { setMyOrders([]); if (error.status === 401) clearIdentity(); } });
    return () => controller.abort();
  }, [view, session?.conversation_id, authMode]);
  const chat = <section className="customerWidget" role={embedded ? 'main' : undefined}>
    <header className="widgetHeader"><ThemeToggle /><span className="widgetMark"><Bot aria-hidden="true" /></span><div><h1>Hỗ trợ khách hàng</h1><p>{session ? <span className={`statusPill status-${session.status}`}>{statuses[session.status] || session.status}</span> : 'Cùng bạn tìm câu trả lời'}</p></div>
      {session && session.status === 'open' && authMode === 'guest' && <button className="widgetHandoff" onClick={handoff} disabled={handoffBusy || historyLoading} aria-label="Gặp nhân viên" title="Gặp nhân viên"><Headset size={16} aria-hidden="true" /><span className="btnLabel">{handoffBusy ? 'Đang chuyển...' : 'Gặp nhân viên'}</span></button>}
      {session && <button className="widgetEnd" onClick={end} disabled={busy || handoffBusy || historyLoading}>{session.account ? 'Chat mới' : 'Kết thúc'}</button>}
      {embedded && <button type="button" className="widgetClose" aria-label="Đóng trò chuyện" onClick={() => window.parent.postMessage({ type: 'rag-support-close' }, window.location.origin)}><X size={18} aria-hidden="true" /></button>}</header>
    {successModal && <div className="successOverlay" role="dialog" aria-modal="true" aria-labelledby="successTitle"><div className="successModal"><div className="successIcon">✓</div><h2 id="successTitle">Đăng ký tài khoản thành công</h2><p>Email đã được xác minh. Bạn có thể bắt đầu sử dụng tài khoản ngay.</p><button onClick={() => setSuccessModal(false)}>Tiếp tục</button></div></div>}
    {session && !session.account && <div className="widgetAccountBar"><span>Khách vãng lai</span><button onClick={() => openAuth('login')} disabled={busy || handoffBusy || historyLoading}>Đăng nhập tài khoản</button></div>}
    {session?.account && embedded && <div className="widgetAccountBar"><span>{session.account.email}</span><button onClick={logout} disabled={busy || handoffBusy || historyLoading}>Đăng xuất</button></div>}
    {loading ? <p className="widgetState" role="status">Đang kết nối...</p> : !session || authMode !== 'guest' ? <section className="widgetWelcome">
      <span className="widgetEyebrow">RAG SUPPORT · KHÁCH HÀNG</span><h2>{authMode === 'register' ? 'Tạo tài khoản' : authMode === 'login' ? 'Chào mừng trở lại' : 'Bạn cần hỗ trợ điều gì?'}</h2>
      <p>{authMode === 'guest' ? 'Đăng nhập hoặc tạo tài khoản để hỏi chính sách và kết nối với nhân viên.' : authMode === 'register' ? 'Tạo tài khoản để trò chuyện với trợ lý AI và lưu lịch sử trên nhiều thiết bị.' : 'Đăng nhập để giữ lịch sử và tiếp tục trò chuyện trên nhiều thiết bị.'}</p>
      <div className="customerAuthTabs" aria-label="Cách bắt đầu">{[['login', 'Đăng nhập'], ['register', 'Đăng ký']].map(([mode, label]) => <button type="button" key={mode} aria-pressed={authMode === mode} disabled={busy} onClick={() => openAuth(mode)}>{label}</button>)}</div>
      <form key={authMode} onSubmit={authenticate} aria-busy={busy}><fieldset disabled={busy}>
        {authMode === 'register' && <label>Tên hiển thị<input name="display_name" autoComplete="name" required maxLength={80} /></label>}
        <label>Email<input name="email" type="email" required maxLength={254} autoComplete="username" placeholder="ban@example.com" /></label>
        <label>Mật khẩu<input name="password" type="password" required minLength={authMode === 'register' ? 8 : 1} pattern={authMode === 'register' ? PASSWORD_RULE : undefined} title={authMode === 'register' ? PASSWORD_HINT : undefined} maxLength={128} autoComplete={authMode === 'register' ? 'new-password' : 'current-password'} onChange={event => setPasswordDraft(event.target.value)} /></label>
        {authMode === 'register' && <PasswordRules value={passwordDraft} />}
        {authMode === 'register' && <><label>Nhập lại mật khẩu<input name="confirm" type="password" required minLength={8} maxLength={128} pattern={PASSWORD_RULE} title={PASSWORD_HINT} autoComplete="new-password" /></label><small>Sau khi tạo tài khoản, nhập mã 6 số gửi về email để hoàn tất đăng ký.</small></>}
        <button>{busy ? 'Đang xử lý...' : authMode === 'register' ? 'Tạo tài khoản' : 'Đăng nhập'}</button>
      </fieldset></form>
      {authMode === 'login' && <><label className="authRemember"><input type="checkbox" name="remember" checked={remember} onChange={event => setRemember(event.target.checked)} /> Ghi nhớ đăng nhập</label><button type="button" onClick={() => setEmailAction({ mode: 'forgot' })}>Quên mật khẩu?</button></>}{authMode !== 'guest' && <small>Tài khoản lưu lịch sử trò chuyện. Tra cứu đơn hàng vẫn cần mã truy cập do cửa hàng cấp.</small>}
      {notice && <p role="status">{notice}</p>}{error && <div className="widgetError" role="alert"><p>{error}</p>{authMode === 'guest' && <button onClick={() => { setError(''); setRetry(n => n + 1); }} disabled={busy}>Thử kết nối lại</button>}</div>}
    </section> : <>
      {(session.message_page.has_more || messageCursors.length > 0 || historyLoading) && <nav className="widgetHistory" aria-label="Phân trang tin nhắn" aria-busy={historyLoading}>
        <span role="status">{historyLoading ? 'Đang tải tin nhắn...' : `${messageBefore ? 'Đang xem tin cũ' : 'Tin gần nhất'} · ${session.messages.length} tin`}</span>
        <button disabled={busy || handoffBusy || historyLoading || !session.message_page.has_more} onClick={() => viewHistory([...messageCursors, session.message_page.next_before])}>Tin cũ hơn</button>
        <button disabled={busy || handoffBusy || historyLoading || messageCursors.length < 2} onClick={() => viewHistory(messageCursors.slice(0, -1))}>Tin mới hơn</button>
        {messageBefore && <button disabled={busy || handoffBusy || historyLoading} onClick={() => viewHistory([])}>Về tin mới nhất</button>}
      </nav>}
      <div className="widgetLog" ref={log} role="log" tabIndex={0} aria-label="Tin nhắn hỗ trợ" aria-live={messageBefore ? 'off' : 'polite'} aria-relevant="additions" onScroll={e => {
        const el = e.currentTarget; nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        setAtLatest(nearBottom.current); if (nearBottom.current) setHasNewMessages(false);
      }}>
        {!messageBefore && session.messages.length === 0 && <div className="widgetWelcomeCard"><h2>Xin chào, {session.display_name}! 👋</h2><p>Tôi là Trợ lý AI. Bạn cần hỗ trợ gì hôm nay?</p><div className="widgetSuggestions">{suggestions.map(question => <button type="button" key={question} onClick={() => setDraft(question)}>{question}</button>)}</div></div>}
        {(messageBefore || session.messages.length > 0) && <p className="widgetIntro">Chào {session.display_name}. Bạn có thể hỏi về chính sách hoặc chọn Gặp nhân viên.</p>}
        {session.messages.map(message => <article key={message.id} className={`widgetMessage from-${message.sender_type} ${message.sender_type === 'customer' ? 'widgetOwn' : ''}`}>
          <b>{senders[message.sender_type] || 'Hỗ trợ'}</b><p><RichText text={message.content} /></p>
          {message.citations?.map((citation, index) => <details key={index}><summary><span className="srOnly">Nguồn: </span>{citationLabel(citation)}</summary><blockquote><RichText text={citation.quote} /></blockquote></details>)}
        </article>)}
        {busy && pending && !session.messages.some(m => m.client_message_id === pending.client_message_id) && <article className="widgetMessage widgetOwn"><b>Bạn · Đang gửi</b><p>{pending.content}</p></article>}
        {busy && <p className="widgetIntro" role="status">Đang xử lý...</p>}
        {!busy && session.answering && <p className="widgetIntro widgetTyping" role="status"><Bot size={15} aria-hidden="true" />Trợ lý AI đang trả lời… Câu trả lời sẽ tự hiện khi xong, bạn không cần tải lại trang.</p>}
        {!busy && !session.answering && session.answer_error && session.messages.at(-1)?.sender_type === 'customer' && <p className="widgetIntro" role="status">Tin nhắn đã được lưu nhưng AI chưa trả lời được. Bạn có thể chọn Gặp nhân viên.</p>}
      </div>
      {!messageBefore && !atLatest && <div className="widgetLatest"><div className="widgetLatestInner">{hasNewMessages ? <span className="widgetLatestBadge" role="status">Có tin mới</span> : <span className="srOnly" role="status">Đang xem tin phía trên</span>}<button type="button" onClick={jumpLatest} aria-label="Về tin mới nhất" title="Về tin mới nhất"><ArrowDown size={20} aria-hidden="true" /></button></div></div>}
      <footer className="widgetFooter">
        <div className="widgetFooterTools" tabIndex={0} role="region" aria-label="Thao tác hội thoại">
        {!closed && embedded && <details className="widgetOrderAccess"><summary>Quyền tra cứu đơn</summary>
          <p>Nhập mã truy cập do cửa hàng cấp riêng. Không gửi mã truy cập trong tin nhắn.</p>
          {session.order_access?.map(access => <p key={access.order_id}>Đã cấp quyền: <strong>{access.order_id}</strong> đến {formatDateTime(new Date(access.expires_at * 1000)).slice(-5)}.</p>)}
          <form onSubmit={redeem}><fieldset disabled={busy || handoffBusy || historyLoading}><label>Mã đơn<input name="order_id" required maxLength={64} autoComplete="off" /></label>
            <label>Mã truy cập<input name="code" type="password" required minLength={43} maxLength={43} autoComplete="off" spellCheck={false} /></label>
            <button type="submit">Xác nhận quyền tra đơn</button></fieldset></form>
        </details>}
        {session.status === 'handoff_requested' && session.handoff ? <div className="widgetStatus widgetWaiting" role="status"><p><b>Đang chờ nhân viên</b>{waitingText(session.handoff)}. Bạn có thể để lại thêm thông tin; AI tạm dừng trả lời.</p>
          {session.handoff.can_cancel && <button type="button" onClick={cancelHandoff} disabled={handoffBusy || historyLoading}>{handoffBusy ? 'Đang hủy...' : 'Hủy yêu cầu, hỏi trợ lý AI'}</button>}</div>
        : session.status !== 'open' && <p className="widgetStatus" role="status">{closed ? 'Hội thoại đã đóng. Chọn Kết thúc để bắt đầu phiên mới.' : session.status === 'resolved' ? 'Yêu cầu đã giải quyết. Nhắn tiếp nếu cần hỗ trợ thêm; yêu cầu mới sẽ chuyển vào hàng chờ nhân viên.' : session.status === 'assigned' ? 'Nhân viên đã nhận hội thoại. Bạn có thể nhắn tiếp.' : 'Đã chuyển yêu cầu. Bạn có thể để lại thêm thông tin.'} AI đã dừng trả lời.</p>}
        {notice && <p className="widgetStatus" role="status">{notice}</p>}{error && <p className="widgetError" role="alert">{error}</p>}
        {connectionError && <p className="widgetError" role="status">{connectionError}</p>}
        {!busy && pending && <div className="pendingNotice"><p className="widgetIntro" role="status">Tin trước chưa xác nhận. Gửi lại tin trước để xác nhận rồi gửi tin mới; nháp mới vẫn giữ.</p><details><summary>Xem tin chưa xác nhận</summary><p>{pending.content}</p></details><button type="button" onClick={event => send(event, true)} disabled={closed || historyLoading}>Gửi lại tin chưa xác nhận</button></div>}
        </div>
        {draftError && <p className="widgetError" role="alert">Không lưu hoặc khôi phục được nháp. Sao chép trước khi tải lại.</p>}
        <form onSubmit={send}><div className="widgetComposer"><MessageInput id="widgetDraft" aria-label="Tin nhắn của bạn" maxLength={4000} value={draft} onChange={e => setDraft(e.target.value)} disabled={closed} placeholder={closed ? 'Hội thoại đã đóng' : busy ? 'Soạn tin tiếp; chờ xử lý xong để gửi' : 'Nhập tin nhắn...'} /><button type="submit" aria-label="Gửi tin nhắn" disabled={busy || closed || historyLoading || pendingBlocksSend || !draft.trim()}><Send size={20} aria-hidden="true" /></button></div></form>
        <p className="composerNote">Không gửi mật khẩu, mã OTP hoặc thông tin thẻ ngân hàng trong ô chat.</p>
      </footer>
    </>}
  </section>;
  if (emailAction) return <CustomerEmail key={emailAction.mode + (emailAction.token || '')} action={emailAction} request={request} onBack={() => setEmailAction(null)} onComplete={emailComplete} onLogout={logout} />;
  if (embedded) return chat;
  if (!loading && (!session || authMode !== 'guest')) return <AuthLayout>
    <h1>{authMode === 'register' ? 'Tạo tài khoản của bạn' : authMode === 'login' ? 'Chào mừng trở lại!' : 'Bạn cần hỗ trợ điều gì?'}</h1>
    <p className="authLead">{authMode === 'guest' ? 'Bắt đầu trò chuyện với AI hoặc kết nối với nhân viên.' : authMode === 'register' ? 'Tạo tài khoản để trò chuyện với trợ lý AI và lưu lịch sử trên mọi thiết bị.' : 'Đăng nhập để lưu lịch sử và tiếp tục trò chuyện trên mọi thiết bị.'}</p>
    <div className="authTabs" aria-label="Cách bắt đầu">{[['login', 'Đăng nhập'], ['register', 'Đăng ký']].map(([mode, label]) => <button type="button" key={mode} aria-pressed={authMode === mode} disabled={busy} onClick={() => openAuth(mode)}>{label}</button>)}</div>
    <form key={authMode} onSubmit={authenticate} aria-busy={busy}><fieldset disabled={busy}>
      {authMode === 'register' && <AuthInput label="Tên hiển thị" name="display_name" autoComplete="name" required maxLength={80} placeholder="Nhập tên của bạn" />}
      <AuthInput label="Email" name="email" type="email" required maxLength={254} autoComplete="username" placeholder="Nhập địa chỉ email của bạn" />
      <AuthInput label="Mật khẩu" name="password" type="password" required minLength={authMode === 'register' ? 8 : 1} pattern={authMode === 'register' ? PASSWORD_RULE : undefined} title={authMode === 'register' ? PASSWORD_HINT : undefined} maxLength={128} autoComplete={authMode === 'register' ? 'new-password' : 'current-password'} placeholder={authMode === 'register' ? 'Tối thiểu 8 ký tự' : 'Nhập mật khẩu'} onChange={event => setPasswordDraft(event.target.value)} />
      {authMode === 'register' && <PasswordRules value={passwordDraft} />}
      {authMode === 'register' && <><AuthInput label="Nhập lại mật khẩu" name="confirm" type="password" required minLength={8} maxLength={128} pattern={PASSWORD_RULE} title={PASSWORD_HINT} autoComplete="new-password" placeholder="Nhập lại mật khẩu của bạn" /><small>Email dùng để xác minh tài khoản và khôi phục mật khẩu; email không tự cấp quyền xem đơn hàng.</small></>}
      <button className="authSubmit"><ArrowRight size={18} />{busy ? 'Đang xử lý...' : authMode === 'register' ? 'Tạo tài khoản' : 'Đăng nhập'}</button>
    </fieldset></form>
    {notice && <p className="authFeedback" role="status">{notice}</p>}{error && <p className="authFeedback" role="alert">{error}</p>}
    {authMode === 'login' && <div className="authRow"><label className="authRemember"><input type="checkbox" name="remember" checked={remember} onChange={event => setRemember(event.target.checked)} /> Ghi nhớ đăng nhập</label><button className="authBack" type="button" onClick={() => setEmailAction({ mode: 'forgot' })}>Quên mật khẩu?</button></div>}
    {authMode === 'register' && <p className="authHelp">Sau khi tạo tài khoản, nhập mã 6 số gửi về email để hoàn tất đăng ký.</p>}
    {toast && <div className="successToast" role="status"><span aria-hidden="true">✓</span>{toast}</div>}
  </AuthLayout>;
  const pages = [[MessageSquare, 'Tin nhắn', 'messages'], [PackageSearch, 'Tra đơn', 'orders'], [ShoppingBag, 'Sản phẩm', 'products'], [BookOpen, 'Hỏi đáp', 'faq'], ...(session?.account ? [[History, 'Lịch sử', 'history'], [UserRound, 'Tài khoản', 'account']] : [])];
  const activeAccess = session?.order_access?.filter(access => access.expires_at > Date.now() / 1000) || [];
  return <div className={`customerPortal ${view === 'account' ? 'accountLayout' : ''}`}>
    <div className="portalSide"><div className="portalBrand"><span><Headphones size={19} aria-hidden="true" /></span><div><b>RAG Support</b><small>Hỗ trợ khách hàng</small></div></div>
      <nav aria-label="Dịch vụ khách hàng">{pages.map(([Icon, label, key]) => <button key={key} className={view === key ? 'current' : ''} aria-current={view === key ? 'page' : undefined} onClick={() => setView(key)}><Icon size={17} />{label}</button>)}</nav>
      {session?.account && <div className="portalSideFoot"><button type="button" className="portalSideAccount" onClick={() => setView('account')} aria-label={`Tài khoản: ${session.display_name || session.account.email}`}><span className="portalAvatar" aria-hidden="true">{initials(session.display_name || session.account.email)}</span><span><b>{session.display_name || session.account.email}</b><small>{session.account.email}</small></span></button><button className="portalLogout" onClick={logout} disabled={busy || handoffBusy || historyLoading}>Đăng xuất</button></div>}
    </div>
    <div className="portalMain" role="main"><nav className="portalMobileNav" aria-label="Dịch vụ khách hàng">{pages.map(([Icon, label, key]) => <button key={key} aria-current={view === key ? 'page' : undefined} onClick={() => setView(key)}><Icon size={16} />{label}</button>)}</nav>
      {view === 'messages' ? chat : view === 'history' && session?.account ? <CustomerHistory key={session.account.email} request={request} currentId={session.conversation_id} onOpenChat={() => setView('messages')} onExpired={() => clearIdentity('Phiên đăng nhập đã hết hạn.')} /> : view === 'account' && session?.account ? <CustomerProfile account={session.account} displayName={session.display_name} request={request} onExpired={() => clearIdentity('Phiên đăng nhập đã hết hạn.')} onPasswordChanged={() => { clearIdentity(''); setToast('Đổi mật khẩu thành công. Vui lòng đăng nhập lại bằng mật khẩu mới.'); }} onLogout={logout} logoutDisabled={busy || handoffBusy || historyLoading} /> : view === 'products' ? <CustomerProducts request={request} onAsk={askSuggestion} signedIn={Boolean(session?.account?.email_verified)} onLogin={() => openAuth('login')} onExpired={() => clearIdentity('Phiên đăng nhập đã hết hạn.')} onOrders={(id, order) => { setOrderId(id); setOrderError(''); setOrderResult(order); setView('orders'); }} /> : view === 'orders' ? <section className="portalPage ordersPage" aria-label="Tra cứu đơn hàng"><div className="portalPageHead"><div><h1>Tra cứu đơn hàng</h1><p>{session?.account ? 'Đơn gắn với tài khoản của bạn hiện sẵn bên dưới. Đơn khác cần mã truy cập cửa hàng cấp.' : 'Xem trạng thái và mã vận đơn bằng mã truy cập cửa hàng cấp cho bạn.'}</p></div></div>
        {!session ? <div className="portalEmpty"><p>Bắt đầu phiên trò chuyện để tra cứu đơn.</p><button onClick={() => setView('messages')}>Bắt đầu trò chuyện <ArrowRight size={16} /></button></div> : <div className="orderLayout"><div className="orderSide">
          {myOrders?.length > 0 && <div className="portalAccess myOrders"><h2>Đơn của bạn</h2>{myOrders.map(order => <button key={order.order_id} aria-pressed={orderResult?.order_id === order.order_id} onClick={() => { setOrderId(order.order_id); inspectOrder(order.order_id, ''); }}><Package size={16} aria-hidden="true" /><b>{order.order_id}</b>{order.product_name && <small>{order.product_name} × {order.quantity}</small>}<span className={`statusPill order-${order.status}`}>{order.awaiting_payment ? 'Chờ thanh toán' : orderStatuses[order.status] || order.status}</span></button>)}</div>}
          {myOrders?.length > 0 && <button type="button" className="codeToggle" aria-expanded={codeOpen} aria-controls="orderCodeForm" onClick={() => setCodeOpen(open => !open)}>{codeOpen ? 'Thu gọn tra đơn bằng mã' : 'Đơn không có trong danh sách? Tra bằng mã truy cập'}<ChevronDown size={16} aria-hidden="true" /></button>}
          {(!myOrders?.length || codeOpen) && <form id="orderCodeForm" className="portalOrderForm" onSubmit={event => { event.preventDefault(); inspectOrder(orderId, new FormData(event.currentTarget).get('code')); }}><label>Mã đơn<input value={orderId} onChange={event => { setOrderId(event.target.value); setOrderResult(null); }} placeholder="Ví dụ: DH2611187KQ4" required minLength={6} maxLength={64} autoComplete="off" /></label>
            {!activeAccess.some(access => access.order_id === orderId.trim().toUpperCase()) && !myOrders?.some(order => order.order_id === orderId.trim().toUpperCase()) && <label>Mã truy cập<input name="code" type="password" required minLength={43} maxLength={43} autoComplete="off" spellCheck={false} placeholder="Mã do cửa hàng cấp" /><small>Nhân viên gửi mã này sau khi xác minh bạn là chủ đơn.</small></label>}
            <button disabled={busy || orderLoading}>{orderLoading ? 'Đang tra cứu...' : 'Xem đơn hàng'}</button>
            <p className="orderNote"><Info size={16} aria-hidden="true" /><span>Mã truy cập dùng cho cuộc trò chuyện này, hết hạn sau 15 phút; khi bấm Chat mới bạn cần mã mới. Không gửi mã trong tin nhắn.</span></p></form>}
          {activeAccess.length > 0 && <div className="portalAccess"><h2>Đơn đã mở trong phiên này</h2>{activeAccess.map(access => <button key={access.order_id} onClick={() => { setOrderId(access.order_id); inspectOrder(access.order_id, ''); }}><Package size={16} aria-hidden="true" /><b>{access.order_id}</b><small>còn {Math.max(1, Math.ceil((access.expires_at - Date.now() / 1000) / 60))} phút</small></button>)}</div>}
        </div><div className="orderMain">
          {orderError && <p className="widgetError" role="alert">{orderError}</p>}
          {orderResult && (myOrders?.some(order => order.order_id === orderResult.order_id) || activeAccess.some(access => access.order_id === orderResult.order_id)) ? <OrderResult key={orderResult.order_id} order={orderResult} onAsk={() => askSuggestion('Chính sách đổi trả hàng như thế nào?')} onHandoff={session.status === 'open' ? () => { setView('messages'); handoff(); } : null} /> : <div className="portalOrderHelp">{myOrders?.length > 0 && !codeOpen ? <><h2>Chọn một đơn để xem</h2><p>Bấm vào đơn trong mục Đơn của bạn. Kết quả hiện ở khung này.</p></>
            : <><h2>Lấy mã truy cập ở đâu?</h2><ol>{myOrders?.length > 0 && <li>Đơn của bạn nhưng không có trong danh sách: nhờ cửa hàng gắn đơn vào tài khoản, khi đó không cần mã nữa.</li>}<li>Liên hệ cửa hàng qua kênh đã xác minh (điện thoại hoặc email đặt hàng).</li><li>Nhân viên kiểm tra chủ đơn rồi cấp mã riêng cho từng đơn.</li></ol></>}</div>}
        </div></div>}
      </section> : <section className="portalPage" aria-label="Hỏi đáp chính sách"><div className="portalPageHead"><span className="portalPageIcon"><BookOpen size={22} /></span><div><h1>Hỏi đáp chính sách</h1><p>Đặt câu hỏi cho trợ lý AI. Câu trả lời sẽ kèm trích nguồn khi tìm được tài liệu.</p></div></div><form className="portalSearch" role="search" onSubmit={event => { event.preventDefault(); const question = new FormData(event.currentTarget).get('question').trim(); if (question) askSuggestion(question); }}><SearchIcon aria-hidden="true" /><input name="question" aria-label="Câu hỏi về chính sách" maxLength={400} placeholder="Nhập câu hỏi về chính sách rồi nhấn Enter..." /><button type="submit">Hỏi trợ lý</button></form><div className="portalPolicyGrid">{policyGroups.map(([title, description, question]) => <button type="button" key={title} onClick={() => askSuggestion(question)}><strong>{title}</strong><small>{description}</small></button>)}</div><div className="portalQuestions"><h2>Câu hỏi thường gặp</h2>{suggestions.map(question => <button key={question} onClick={() => askSuggestion(question)}>{question}<ArrowRight size={17} /></button>)}</div><div className="portalEmpty"><p>Không tìm thấy chính sách bạn cần?</p><button onClick={() => setView('messages')}>Mở trò chuyện <ArrowRight size={16} /></button></div></section>}
    </div>
    <div className="portalContext"><h2>Phiên hỗ trợ</h2><div className="portalPerson"><span><UserRound size={20} /></span><div><b>{session?.display_name || 'Khách hàng'}</b><small>{session?.account ? 'Đã đăng nhập tài khoản' : session ? 'Khách vãng lai · ' + statuses[session.status] : 'Chưa bắt đầu phiên'}</small></div></div><div className="portalContextBlock"><h3>Kênh hỗ trợ</h3><p>Website Chat</p></div>{session && <div className="portalContextBlock"><h3>Trạng thái</h3><p>{statuses[session.status] || session.status}</p></div>}<div className="portalContextBlock"><h3>Đơn được tra cứu</h3>{activeAccess.length ? activeAccess.map(access => <button key={access.order_id} onClick={() => { setOrderId(access.order_id); setView('orders'); inspectOrder(access.order_id, ''); }}>{access.order_id}<ArrowRight size={15} /></button>) : <p>Chưa có đơn được cấp quyền.</p>}</div>{view !== 'messages' && <div className="portalContextBlock"><h3>Cần thêm hỗ trợ?</h3><p>Trò chuyện cùng AI hoặc yêu cầu gặp nhân viên.</p><button onClick={() => setView('messages')}>Vào Tin nhắn <ArrowRight size={15} /></button></div>}</div>
  </div>;
}
