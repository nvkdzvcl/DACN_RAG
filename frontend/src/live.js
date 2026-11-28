// Realtime updates: one EventSource per URL shared by every listener. The server only says
// "conversation X changed"; pages reload through their normal APIs. When the stream is down, the
// loops below fall back to polling every 3 s, so realtime is an optimisation, never a dependency.
export const INBOX_EVENTS = '/api/v1/events/inbox';
export const WIDGET_EVENTS = '/api/v1/widget/events';
const channels = new Map();

export function isLive(url) { return channels.get(url)?.live === true; }

function emit(channel, data) { channel.listeners.forEach(listener => listener(data)); }

function open(url, channel) {
  const source = new EventSource(url);
  channel.source = source;
  // Every (re)connect may have missed changes, so listeners reload once.
  source.addEventListener('ready', () => { channel.live = true; emit(channel, { all: true }); });
  source.addEventListener('change', event => {
    let data;
    try { data = JSON.parse(event.data); } catch { return; }
    if (data && typeof data === 'object') emit(channel, data);
  });
  source.onerror = () => {
    channel.live = false;
    // CLOSED means the browser gave up (401, server down): try again later; loops poll meanwhile.
    if (source.readyState === EventSource.CLOSED) {
      emit(channel, { all: true });
      channel.retry = setTimeout(() => { if (channels.get(url) === channel) open(url, channel); }, 30000);
    }
  };
}

export function subscribe(url, listener) {
  if (typeof EventSource === 'undefined') return () => {};
  let channel = channels.get(url);
  if (!channel) {
    channel = { listeners: new Set(), live: false, source: null, retry: null };
    channels.set(url, channel);
    open(url, channel);
  }
  channel.listeners.add(listener);
  return () => {
    channel.listeners.delete(listener);
    if (!channel.listeners.size) { channel.source?.close(); clearTimeout(channel.retry); channels.delete(url); }
  };
}

// Runs `run` now (after `delay`), again on every matching change, and every 3 s (30 s while live).
// Never runs twice at once: a change during a run schedules one more run right after it.
export function liveLoop({ url, run, signal, match = () => true, delay = 0, interval = 3000, liveInterval = 30000 }) {
  let timer, running = false, again = false;
  async function tick() {
    if (running) { again = true; return; }
    running = true;
    try { await run(); } catch { /* run reports its own errors */ } finally { running = false; }
    if (signal.aborted) return;
    clearTimeout(timer);
    timer = setTimeout(tick, again ? 100 : isLive(url) ? liveInterval : interval);
    again = false;
  }
  const off = subscribe(url, data => {
    if (data.all || match(data)) { clearTimeout(timer); timer = setTimeout(tick, 150); }
  });
  timer = setTimeout(tick, delay);
  return () => { off(); clearTimeout(timer); };
}
