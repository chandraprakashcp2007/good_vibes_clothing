/* GOOD VIBES owner dashboard. Every number and list comes from /api/owner/*; nothing here is stored or faked. */
(() => {
'use strict';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const inr = p => 'â‚¹' + (Number(p || 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: p % 100 ? 2 : 0, maximumFractionDigits: 2 });
const rs = p => String(Math.round(p) / 100);
const money = v => { v = String(v ?? '').trim(); return /^\d{1,8}(\.\d{1,2})?$/.test(v) ? Math.round(parseFloat(v) * 100) : null; };
const wholeNum = v => { v = String(v ?? '').trim(); return /^\d{1,7}$/.test(v) ? parseInt(v, 10) : null; };
const fdt = iso => iso ? new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' }) : '';
const fday = iso => iso ? new Date(iso).toLocaleDateString('en-IN', { dateStyle: 'medium', timeZone: 'Asia/Kolkata' }) : '';
const stars = n => 'â˜…'.repeat(n) + 'â˜†'.repeat(5 - n);
const initial = s => esc((String(s || '?').trim()[0] || '?').toUpperCase());

/* ---------- labels ---------- */
const ST_LABEL = { PAYMENT_PENDING: 'Awaiting payment', PAID: 'Payment verified', PAYMENT_REJECTED: 'Payment rejected', ORDER_PLACED: 'Order placed', ACCEPTED: 'Accepted by GOOD VIBES', CONFIRMED: 'Accepted', PROCESSING: 'Preparing order', PACKED: 'Packed', SHIPPED: 'Shipped', OUT_FOR_DELIVERY: 'Out for delivery', DELIVERED: 'Delivered', CANCELLED: 'Cancelled', REJECTED: 'Rejected' };
const ST_CLS = { PAYMENT_PENDING: 'wn', PAID: 'gd', CONFIRMED: 'gd', PROCESSING: 'gd', PACKED: 'gd', SHIPPED: 'gd', OUT_FOR_DELIVERY: 'gd', DELIVERED: 'ok', CANCELLED: 'er', PAYMENT_REJECTED: 'er' };
const PAY_LABEL = { PENDING: 'Pending', VERIFIED: 'Paid', REJECTED: 'Rejected' };
const PAY_CLS = { PENDING: 'wn', VERIFIED: 'ok', REJECTED: 'er' };
const FUL_LABEL = { ORDER_PLACED: 'Order placed', ACCEPTED: 'Accepted by GOOD VIBES', PROCESSING: 'Preparing order', PACKED: 'Packed', SHIPPED: 'Shipped', OUT_FOR_DELIVERY: 'Out for delivery', DELIVERED: 'Delivered', REJECTED: 'Rejected', CANCELLED: 'Cancelled' };
const FUL_CLS = { ORDER_PLACED: 'wn', ACCEPTED: 'gd', PROCESSING: 'gd', PACKED: 'gd', SHIPPED: 'gd', OUT_FOR_DELIVERY: 'gd', DELIVERED: 'ok', REJECTED: 'er', CANCELLED: 'er' };
const NEXT = { PAYMENT_PENDING: ['PAID', 'PAYMENT_REJECTED'] };
const ACT_LABEL = { PAID: 'Verify payment', PAYMENT_REJECTED: 'Reject payment' };
const FUL_ACT = { ACCEPTED: 'Accept order', PROCESSING: 'Start processing', PACKED: 'Mark packed', SHIPPED: 'Mark shipped', OUT_FOR_DELIVERY: 'Out for delivery', DELIVERED: 'Mark delivered', REJECTED: 'Reject order', CANCELLED: 'Cancel order' };
const RET_LABEL = { REQUESTED: 'Requested', APPROVED: 'Approved', RECEIVED: 'Item received', REFUNDED: 'Refunded', REJECTED: 'Rejected' };
const RET_CLS = { REQUESTED: 'wn', APPROVED: 'gd', RECEIVED: 'gd', REFUNDED: 'ok', REJECTED: 'er' };
const badge = (txt, cls = '') => `<span class="bd ${cls}">${esc(txt)}</span>`;
const stBadge = s => badge(ST_LABEL[s] || s, ST_CLS[s]);
const payBadge = s => badge(PAY_LABEL[s] || s, PAY_CLS[s]);

/* ---------- api ---------- */
async function api(method, url, body) {
  let r;
  try { r = await fetch(url, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'good-vibes' }, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch (e) { throw Object.assign(new Error('Could not reach the server. Check your connection and try again.'), { status: 0 }); }
  let d = {}; try { d = await r.json(); } catch (e) { /* empty body */ }
  if (r.status === 401 || (r.status === 403 && d.must_change)) { location.replace('/owner-login'); throw Object.assign(new Error('Your session has ended. Sign in again.'), { status: 401 }); }
  if (!r.ok) throw Object.assign(new Error(d.error || 'Something went wrong. Try again.'), { status: r.status });
  return d;
}
const qs = o => Object.entries(o).filter(([, v]) => v !== '' && v != null).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&');

/* ---------- toasts, dialogs, drawers ---------- */
function toast(msg, bad) {
  const t = document.createElement('div'); t.className = 'toast' + (bad ? ' bad' : ''); t.textContent = msg; if (bad) t.setAttribute('role', 'alert');
  $('#toasts').appendChild(t); setTimeout(() => t.remove(), bad ? 6500 : 3500);
}
let dlgEl = null, drawerEl = null, lastFocus = null, dirty = false;
const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
function dialog(html) {
  return new Promise(res => {
    const prev = document.activeElement;
    const ov = document.createElement('div'); ov.className = 'ov mid'; ov.style.zIndex = 10;
    ov.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-labelledby="dgt">${html}</div>`;
    const done = v => { ov.remove(); dlgEl = null; if (prev && prev.isConnected) prev.focus(); res(v); };
    ov._done = done; ov.addEventListener('mousedown', e => { if (e.target === ov) done(null); });
    ov.addEventListener('click', e => { const b = e.target.closest('[data-dg]'); if (!b) return; if (b.dataset.dg === 'no') done(null); else { const f = $('form', ov); done(f ? Object.fromEntries(new FormData(f)) : true); } });
    ov.addEventListener('submit', e => { e.preventDefault(); const f = e.target; done(Object.fromEntries(new FormData(f))); });
    $('#layer').appendChild(ov); dlgEl = ov;
    const first = $('input,textarea,select', ov) || $('[data-dg=ok]', ov) || $('[data-dg=no]', ov); if (first) first.focus();
  });
}
async function confirmBox({ title, body, ok = 'Confirm', danger = false, cancel = 'Keep it as is' }) {
  const r = await dialog(`<h2 id="dgt">${esc(title)}</h2><p>${body}</p><div class="df"><button class="btn ghost" type="button" data-dg="no">${esc(cancel)}</button><button class="btn ${danger ? 'danger' : ''}" type="button" data-dg="ok">${esc(ok)}</button></div>`);
  return !!r;
}
async function promptBox({ title, label, value = '', ok = 'Save', max = 60 }) {
  const r = await dialog(`<form><h2 id="dgt">${esc(title)}</h2><div class="f"><label for="pv">${esc(label)}</label><input id="pv" name="v" maxlength="${max}" value="${esc(value)}" required></div><div class="df"><button class="btn ghost" type="button" data-dg="no">Cancel</button><button class="btn" type="submit">${esc(ok)}</button></div></form>`);
  return r && typeof r === 'object' ? String(r.v || '').trim() : null;
}
function openDrawer({ title, body, footer = '', wide = false, guard = false }) {
  forceCloseDrawer();
  lastFocus = document.activeElement; dirty = false;
  const ov = document.createElement('div'); ov.className = 'ov';
  ov.innerHTML = `<section class="dw ${wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="dwt"><div class="dh"><h2 id="dwt"></h2><button class="icon" type="button" data-act="close" aria-label="Close"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div><div class="db"></div><div class="df" ${footer ? '' : 'hidden'}></div></section>`;
  ov.addEventListener('mousedown', e => { if (e.target === ov) closeDrawer(); });
  if (guard) ov.addEventListener('input', () => { dirty = true; });
  $('#layer').appendChild(ov); drawerEl = ov; setDrawer({ title, body, footer });
  const f = $('.db input:not([type=hidden]),.db textarea,.db select', ov); if (f && guard) f.focus(); else $('[data-act=close]', ov).focus();
  return ov;
}
function setDrawer({ title, body, footer }) {
  if (!drawerEl) return;
  if (title !== undefined) $('#dwt', drawerEl).textContent = title;
  if (body !== undefined) $('.db', drawerEl).innerHTML = body;
  if (footer !== undefined) { const f = $('.df', drawerEl); f.innerHTML = footer; f.hidden = !footer; }
}
function forceCloseDrawer() { if (drawerEl) { drawerEl.remove(); drawerEl = null; dirty = false; current = null; if (lastFocus && lastFocus.isConnected) lastFocus.focus(); } }
async function closeDrawer() {
  if (!drawerEl) return;
  if (dirty && !(await confirmBox({ title: 'Discard your changes?', body: 'What you typed has not been saved.', ok: 'Discard changes', danger: true, cancel: 'Keep editing' }))) return;
  forceCloseDrawer();
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { if (dlgEl) dlgEl._done(null); else if (drawerEl) closeDrawer(); else if ($('#app').classList.contains('open')) closeSide(); return; }
  if (e.key === 'Tab') {
    const top = dlgEl ? $('.dlg', dlgEl) : drawerEl ? $('.dw', drawerEl) : null; if (!top) return;
    const f = $$(FOCUSABLE, top).filter(x => x.offsetParent !== null); if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    else if (!top.contains(document.activeElement)) { e.preventDefault(); f[0].focus(); }
  }
});
async function busy(btn, fn) {
  const t = btn && btn.textContent; if (btn) { btn.disabled = true; btn.textContent = 'Workingâ€¦'; }
  try { return await fn(); } finally { if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = t; } }
}

/* ---------- list helpers ---------- */
const LS = {}, RELOAD = {};
const lstate = (k, d) => (LS[k] = LS[k] || { ...d });
async function fill(box, fetcher, renderer) {
  const t = box._t = (box._t || 0) + 1;
  box.innerHTML = '<div class="load" role="status"><span class="sp"></span>Loadingâ€¦</div>';
  try { const d = await fetcher(); if (box._t === t && box.isConnected) { box.innerHTML = renderer(d); box._after && box._after(d); } }
  catch (e) { if (box._t !== t || !box.isConnected) return; box.innerHTML = `<div class="stateerr" role="alert"><p>${esc(e.message)}</p><button class="btn ghost sm" type="button" data-act="retry">Try again</button></div>`; box._retry = () => fill(box, fetcher, renderer); }
}
function filterBar(key, controls) {
  const s = LS[key];
  return `<div class="bar" role="search">${controls.map(c => {
    const id = `f-${key}-${c.f}`, v = s[c.f] ?? '';
    const lab = `<label for="${id}">${esc(c.label)}</label>`;
    if (c.type === 'select') return `<div class="${c.cls || ''}">${lab}<select id="${id}" data-f="${key}:${c.f}">${c.opts.map(o => `<option value="${esc(o[0])}" ${String(o[0]) === String(v) ? 'selected' : ''}>${esc(o[1])}</option>`).join('')}</select></div>`;
    return `<div class="${c.cls || ''}">${lab}<input id="${id}" type="${c.type || 'search'}" data-f="${key}:${c.f}" value="${esc(v)}" placeholder="${esc(c.ph || '')}" ${c.type === 'search' || !c.type ? 'autocomplete="off" maxlength="100"' : ''}></div>`;
  }).join('')}</div>`;
}
function pager(res, key, noun = 'items') {
  if (!res.total) return '';
  const per = res.per_page, a = (res.page - 1) * per + 1, b = Math.min(res.total, res.page * per);
  return `<nav class="pg" aria-label="Pages"><span>Showing ${a}â€“${b} of ${res.total} ${esc(noun)}</span><span class="inl"><button class="btn ghost sm" data-act="page" data-key="${key}" data-p="${res.page - 1}" ${res.page <= 1 ? 'disabled' : ''}>Previous</button><span>Page ${res.page} of ${res.pages}</span><button class="btn ghost sm" data-act="page" data-key="${key}" data-p="${res.page + 1}" ${res.page >= res.pages ? 'disabled' : ''}>Next</button></span></nav>`;
}
function table(cols, rows, { act, idKey = 'id', label } = {}) {
  return `<div class="tw"><table class="t"${label ? ` aria-label="${esc(label)}"` : ''}><thead><tr>${cols.map(c => `<th scope="col" class="${c.cls || ''}">${esc(c.h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr ${act ? `class="clk" data-act="${act}" data-id="${esc(r[idKey])}"` : ''}>${cols.map(c => `<td data-l="${esc(c.h)}" class="${c.cls || ''}">${c.c(r)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
const empty = (title, text) => `<div class="empty"><b>${esc(title)}</b>${text || ''}</div>`;

/* ---------- shell ---------- */
const ICONS = {
  overview: '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>', orders: '<path d="M6 7h12l-1 12H7zM9 7a3 3 0 0 1 6 0"/>',
  payments: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M3 10h18M7 15h3"/>', returns: '<path d="M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3"/>',
  customers: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>', products: '<path d="M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"/>',
  categories: '<path d="M4 6h16M4 12h10M4 18h6"/>', stock: '<path d="M12 3l9 16H3zM12 10v4M12 17v.5"/>', coupons: '<path d="M3 9a2 2 0 0 0 0 6v3h18v-3a2 2 0 0 1 0-6V6H3zM9 6v12"/>',
  offers: '<path d="M20 12l-8 8-9-9V3h8zM7.5 7.5h.01"/>', campaigns: '<path d="M4 13V9l12-5v14L4 13zM6 14l1.5 6h3L9 15"/>', reviews: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
  messages: '<path d="M4 5h16v11H9l-5 4z"/>', settings: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
  activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>'
};
const NAV = [['', [['overview', 'Overview']]], ['Sales', [['orders', 'Orders'], ['payments', 'Payments'], ['returns', 'Returns and refunds'], ['customers', 'Customers']]],
  ['Catalogue', [['products', 'Products'], ['categories', 'Categories'], ['stock', 'Stock alerts'], ['coupons', 'Coupons'], ['offers', 'Offers'], ['campaigns', 'Campaigns']]],
  ['Engagement', [['reviews', 'Reviews'], ['messages', 'Messages']]], ['Store', [['settings', 'Settings and security'], ['activity', 'Activity log']]]];
const BADGE = { payments: 'awaiting_payment', returns: 'open_returns', reviews: 'pending_reviews', messages: 'new_messages', stock: 'low_stock' };
const TITLES = {}; NAV.forEach(g => g[1].forEach(i => { TITLES[i[0]] = i[1]; }));
function buildNav() {
  $('#nav').innerHTML = NAV.map(([g, items]) => `${g ? `<div class="ng">${esc(g)}</div>` : ''}${items.map(([k, l]) => `<a class="nl" href="#${k}" data-nav="${k}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k]}</svg><span class="nm">${esc(l)}</span><span class="cnt" data-badge="${k}" hidden></span></a>`).join('')}`).join('');
}
function setBadges(sum) {
  $$('[data-badge]').forEach(el => { const n = sum[BADGE[el.dataset.badge]] || 0; el.hidden = !n; el.textContent = n > 99 ? '99+' : n; });
  const b = $('#bellc'); b.hidden = !sum.unread_alerts; b.textContent = sum.unread_alerts > 99 ? '99+' : sum.unread_alerts;
  document.title = (sum.unread_alerts ? `(${sum.unread_alerts}) ` : '') + baseTitle;
}
const openSide = () => { $('#app').classList.add('open'); $('#menu').setAttribute('aria-expanded', 'true'); };
const closeSide = () => { $('#app').classList.remove('open'); $('#menu').setAttribute('aria-expanded', 'false'); };

/* ---------- router ---------- */
const VIEWS = {}; let cur = null, current = null;
function route() {
  const name = location.hash.slice(1).split('?')[0] || 'overview', v = VIEWS[name] ? name : 'overview';
  cur = v; baseTitle = TITLES[v] + ' Â· GOOD VIBES Owner'; document.title = baseTitle; $('#ptitle').textContent = TITLES[v];
  $$('.nl').forEach(a => a.dataset.nav === v ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  closeSide(); forceCloseDrawer();
  const m = $('#main'); m.innerHTML = ''; window.scrollTo(0, 0);
  VIEWS[v](m); pollSummary();
}
const go = name => { if (location.hash.slice(1) === name) route(); else location.hash = name; };

/* ---------- new-order alerts: chime + on-screen card ---------- */
const prefGet = () => { try { return localStorage.getItem('good-vibes_sound'); } catch (e) { return null; } };
const prefSet = v => { try { localStorage.setItem('good-vibes_sound', v); } catch (e) { /* preference simply is not remembered */ } };
const SND = { ctx: null, muted: prefGet() === 'muted', wants: prefGet() === 'on' };
const sndRunning = () => !!SND.ctx && SND.ctx.state === 'running';
function chime() {
  if (SND.muted || !sndRunning()) return false;
  const t = SND.ctx.currentTime;
  [[880, 0], [1318.5, 0.17]].forEach(([f, d]) => {
    const o = SND.ctx.createOscillator(), g = SND.ctx.createGain(); o.type = 'sine'; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t + d); g.gain.exponentialRampToValueAtTime(0.22, t + d + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.6);
    o.connect(g); g.connect(SND.ctx.destination); o.start(t + d); o.stop(t + d + 0.65);
  });
  return true;
}
async function unlockSound() {
  try { const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return false; SND.ctx = SND.ctx || new AC(); if (SND.ctx.state !== 'running') await SND.ctx.resume(); } catch (e) { return false; }
  return sndRunning();
}
function renderSoundBtn() {
  const b = $('#snd'); if (!b) return;
  const st = SND.muted ? 'off' : sndRunning() ? 'on' : 'enable';
  b.textContent = { off: 'Sound off', on: 'Sound on', enable: 'Enable sound' }[st]; b.dataset.state = st;
  b.setAttribute('aria-label', { off: 'Sound alerts are muted. Turn them on.', on: 'Sound alerts are on. Mute them.', enable: 'Enable sound alerts for new orders' }[st]);
}
async function onSoundBtn() {
  const st = $('#snd').dataset.state;
  if (st === 'on') { SND.muted = true; prefSet('muted'); toast('Sound alerts muted'); }
  else { SND.muted = false; prefSet('on'); if (await unlockSound()) { chime(); toast('Sound alerts on. You will hear a chime for each new order.'); } else toast('Your browser blocked audio. Allow sound for this site in its settings.', true); }
  renderSoundBtn();
}
const SEEN = new Set();
function showOrderAlert(n) {
  const id = n.ref || (n.text.match(/AVN-\d{4}-\d{6}/) || [''])[0], card = document.createElement('div');
  card.className = 'oa'; card.dataset.nid = n.id; card.setAttribute('role', 'alert');
  const who = n.text.replace(/^New order \S+ from /, '').replace(/\. Payment.*$/, '');
  card.innerHTML = `<div class="oa-t"><b>New order ${esc(id)}</b><button class="icon sm" type="button" data-act="oa-dismiss" aria-label="Dismiss for now">Ã—</button></div><div class="mu">${esc(who)} Â· ${fdt(n.created_at)}</div><div class="acts" style="margin:8px 0 0"><button class="btn sm" type="button" data-act="oa-view" data-nid="${n.id}" data-ref="${esc(id)}">View order</button><button class="btn ghost sm" type="button" data-act="oa-ack" data-nid="${n.id}">Acknowledge</button></div>`;
  $('#oalerts').insertBefore(card, $('#oa-more')); trimAlerts();
}
function trimAlerts() {
  const cards = $$('#oalerts .oa'), extra = Math.max(0, cards.length - 3);
  cards.forEach((c, i) => { c.hidden = i < extra; });
  const m = $('#oa-more'); m.hidden = !extra; m.textContent = `${extra} earlier new order${extra === 1 ? '' : 's'}. See all`;
}
let lastAlert = 0, polling = false, baseTitle = 'Owner dashboard';
async function pollSummary() {  // refreshes the badges only; never touches alert bookkeeping
  try { setBadges(await api('GET', '/api/owner/summary')); } catch (e) { /* next poll retries */ }
}
async function pollAlerts() {
  if (polling) return; polling = true;
  try {
    const sum = await api('GET', '/api/owner/summary'); setBadges(sum);
    const list = await api('GET', '/api/owner/notifications?' + qs({ since: lastAlert }));
    if (list.length) lastAlert = Math.max(lastAlert, ...list.map(n => n.id));
    const fresh = list.filter(n => !SEEN.has(n.id)).reverse(); fresh.forEach(n => SEEN.add(n.id));
    const orders = fresh.filter(n => n.kind === 'new_order');
    orders.forEach(showOrderAlert); if (orders.length) chime();
    fresh.filter(n => n.kind !== 'new_order').forEach(n => toast(n.text));
    if (orders.length || fresh.some(n => n.kind === 'payment_proof')) { const r = RELOAD[cur]; if (r && ['orders', 'payments', 'overview'].includes(cur) && !drawerEl) r(); }
  } catch (e) { /* offline or restarting: lastAlert is unchanged, so the next success picks up anything missed exactly once */ } finally { polling = false; }
}
async function openAlerts() {
  openDrawer({ title: 'Alerts', body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', footer: '<button class="btn ghost" data-act="alerts-read">Mark all as read</button>' });
  try {
    const list = await api('GET', '/api/owner/notifications');
    if (!drawerEl) return;
    setDrawer({ body: list.length ? `<ul class="tl">${list.map(n => `<li><button class="lnk" data-act="alert-go" data-kind="${esc(n.kind)}" data-ref="${esc(n.ref || '')}" data-text="${esc(n.text)}" data-id="${n.id}" style="text-align:left">${esc(n.text)}</button><div class="mu">${fdt(n.created_at)}${n.is_read ? '' : ' Â· unread'}</div></li>`).join('')}</ul>` : empty('No alerts yet', '<p>New orders, payment proofs, low stock, reviews, returns and messages appear here.</p>') });
  } catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}

/* ======================= Overview ======================= */
function chart(series) {
  const W = 640, H = 214, pl = 6, pb = 30, pt = 10, n = series.length, bw = (W - pl * 2) / n, max = Math.max(1, ...series.map(s => s.revenue));
  const bars = series.map((s, i) => {
    const h = s.revenue ? Math.max(3, Math.round((H - pb - pt) * s.revenue / max)) : 0, x = pl + i * bw + bw * .2, w = bw * .6, y = H - pb - h;
    const d = new Date(s.date + 'T00:00:00'), lab = d.getDate() + ' ' + d.toLocaleString('en-IN', { month: 'short' });
    return `<g><title>${esc(lab)}: ${esc(inr(s.revenue))} from ${s.orders} order${s.orders === 1 ? '' : 's'}</title>${h ? `<rect x="${x.toFixed(1)}" y="${y}" width="${w.toFixed(1)}" height="${h}" rx="3" fill="url(#gb)"/>` : `<rect x="${x.toFixed(1)}" y="${H - pb - 1}" width="${w.toFixed(1)}" height="1.5" fill="#3b3832"/>`}<text x="${(x + w / 2).toFixed(1)}" y="${H - 10}" text-anchor="middle">${esc(lab)}</text></g>`;
  }).join('');
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Revenue per day for the last 14 days"><defs><linearGradient id="gb" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#E0C58A"/><stop offset="1" stop-color="#8a6f3d"/></linearGradient></defs><line x1="${pl}" x2="${W - pl}" y1="${H - pb}" y2="${H - pb}" stroke="#3b3832"/>${bars}</svg>`;
}
VIEWS.overview = main => {
  const h = +new Date().toLocaleString('en-GB', { hour: 'numeric', hour12: false, timeZone: 'Asia/Kolkata' }) % 24;
  main.innerHTML = `<div class="hello"><h2>${h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'}</h2><p>${new Date().toLocaleDateString('en-IN', { dateStyle: 'full', timeZone: 'Asia/Kolkata' })}</p></div><div class="box" id="ov"></div>`;
  RELOAD.overview = () => fill($('#ov'), () => api('GET', '/api/owner/dashboard'), d => {
    const att = [[d.awaiting_payment, 'orders awaiting payment verification', 'payments'], [d.low_stock, `colour and size options at ${d.low_stock_threshold} or fewer in stock`, 'stock'], [d.pending_reviews, 'reviews waiting for moderation', 'reviews'], [d.open_returns, 'open returns and refunds', 'returns'], [d.new_messages, 'unread customer messages', 'messages']].filter(x => x[0]);
    return `<section class="ledger" aria-label="Business summary">
      <div class="lg"><div class="l">Total orders</div><div class="n">${d.total_orders}</div><div class="s">${d.orders_today} today</div></div>
      <div class="lg"><div class="l">Pending orders</div><div class="n">${d.pending_orders}</div><div class="s">${d.awaiting_payment} awaiting payment check</div></div>
      <div class="lg"><div class="l">Completed orders</div><div class="n">${d.completed_orders}</div><div class="s">${d.cancelled_orders} cancelled or rejected</div></div>
      <div class="lg"><div class="l">Revenue</div><div class="n">${inr(d.revenue)}</div><div class="s">${inr(d.revenue_today)} today Â· ${inr(d.revenue_month)} this month</div></div></section>
    <dl class="strip" aria-label="Order breakdown"><div><dt>Accepted orders</dt><dd>${d.accepted_orders}</dd></div><div><dt>Awaiting payment check</dt><dd>${d.awaiting_payment}</dd></div><div><dt>Cancelled or rejected</dt><dd>${d.cancelled_orders}</dd></div><div><dt>Low-stock options</dt><dd>${d.low_stock}</dd></div></dl>
    <div class="two"><div>
      <section class="panel"><h3>Last 14 days</h3><p class="mu" style="margin:0 0 8px">Revenue from verified, non-cancelled orders.</p>${chart(d.series)}</section>
      <section class="panel"><div class="ph" style="margin:0 0 6px"><h3>Recent orders</h3><button class="btn ghost sm" data-act="nav" data-to="orders">All orders</button></div>${d.recent_orders.length ? table([
        { h: 'Order', c: r => `<button class="lnk" data-act="order" data-id="${esc(r.id)}">${esc(r.id)}</button><div class="sub">${fdt(r.created_at)}</div>` }, { h: 'Customer', c: r => esc(r.name) },
        { h: 'Total', c: r => inr(r.total), cls: 'r nw' }, { h: 'Status', c: r => stBadge(r.status) }], d.recent_orders, { act: 'order', label: 'Recent orders' }) : empty('No orders yet', '<p>Orders placed on the storefront appear here.</p>')}</section></div>
    <div><section class="panel att"><h3>Needs your attention</h3>${att.length ? att.map(a => `<button class="al" data-act="nav" data-to="${a[2]}"><span><b class="gold">${a[0]}</b> ${esc(a[1])}</span><span class="gold" aria-hidden="true">â€º</span></button>`).join('') : '<p class="mu" style="margin:0">Nothing is waiting on you.</p>'}</section>
      <section class="panel"><h3>Best sellers</h3>${d.top_products.length ? d.top_products.map(p => `<div class="tot"><span>${esc(p.name)}<div class="mu" style="font-size:12px">${esc(p.sku)} Â· ${p.qty} sold</div></span><span>${inr(p.revenue)}</span></div>`).join('') : '<p class="mu" style="margin:0">Sales rankings appear after the first verified order.</p>'}</section>
      <section class="panel"><h3>Store at a glance</h3><dl class="kv"><dt>Gross revenue</dt><dd>${inr(d.gross_revenue)}</dd><dt>Refunded</dt><dd>${inr(d.refunded)}</dd><dt>Customers</dt><dd>${d.customers}</dd><dt>Products</dt><dd>${d.active_products} live of ${d.products}</dd><dt>Out of stock</dt><dd>${d.out_of_stock} options</dd><dt>Active coupons</dt><dd>${d.active_coupons}</dd></dl></section></div></div>`;
  });
  RELOAD.overview();
};

/* ======================= Orders ======================= */
const ORDER_FILTERS = [{ f: 'q', label: 'Search', ph: 'Order number, name or phone', cls: 'grow' },
  { f: 'status', label: 'Order status', type: 'select', opts: [['', 'All statuses'], ...Object.entries(ST_LABEL)] },
  { f: 'payment', label: 'Payment', type: 'select', opts: [['', 'Any payment'], ['PENDING', 'Pending'], ['VERIFIED', 'Paid'], ['REJECTED', 'Rejected']] },
  { f: 'from', label: 'From', type: 'date' }, { f: 'to', label: 'To', type: 'date' },
  { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['old', 'Oldest first'], ['high', 'Highest total'], ['low', 'Lowest total']] }];
VIEWS.orders = main => {
  const s = lstate('orders', { q: '', status: '', payment: '', from: '', to: '', sort: 'new', page: 1, per_page: 20 });
  main.innerHTML = `<div class="ph"><div><h2>Orders</h2><p>Open an order to verify payment, accept it and move it through packing and delivery.</p></div></div>${filterBar('orders', ORDER_FILTERS)}<div class="box" id="olist"></div>`;
  RELOAD.orders = () => fill($('#olist'), () => api('GET', '/api/owner/orders?' + qs(s)), r => !r.total ? empty('No orders match', '<p>Try clearing the filters.</p>') : table([
    { h: 'Order', c: r => `<button class="lnk" data-act="order" data-id="${esc(r.id)}">${esc(r.id)}</button><div class="sub">${fdt(r.created_at)}</div>` },
    { h: 'Customer', c: r => `${esc(r.name)}<div class="sub">${esc(r.phone)}</div>` }, { h: 'Items', c: r => r.items, cls: 'r' }, { h: 'Total', c: r => `${inr(r.total)}${r.coupon_code ? `<div class="sub">${esc(r.coupon_code)}</div>` : ''}`, cls: 'r nw' },
    { h: 'Payment', c: r => payBadge(r.payment_status) }, { h: 'Record status', c: r => stBadge(r.status) },
    { h: 'Fulfilment', c: r => badge(FUL_LABEL[r.fulfillment_status] || r.fulfillment_status, FUL_CLS[r.fulfillment_status]) },
    { h: 'Expected delivery', c: r => r.expected_delivery_date ? fday(r.expected_delivery_date) : 'Not set' }], r.items, { act: 'order', label: 'Orders' }) + pager(r, 'orders', 'orders'));
  RELOAD.orders();
};
async function openOrder(id, showProof) {
  openDrawer({ title: id, body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true });
  current = { kind: 'order', id }; await renderOrder(id, showProof);
}
async function renderOrder(id, showProof) {
  try {
    const o = await api('GET', '/api/owner/orders/' + encodeURIComponent(id));
    if (!drawerEl || !current || current.id !== id) return;
    current.order = o; setDrawer({ title: o.id, body: orderHtml(o) }); if (showProof) loadProof(id);
  } catch (e) { if (drawerEl && current && current.id === id) setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p><button class="btn ghost sm" data-act="order" data-id="${esc(id)}">Try again</button></div>` }); }
}
function orderHtml(o) {
  const a = o.address || {}, nx = NEXT[o.status] || [], fn = o.fulfillment_next || [];
  const addr = [a.line1, a.area, a.city, a.state, a.pin].filter(Boolean).map(esc).join(', ');
  const hasRefund = o.returns.some(r => r.kind === 'CANCELLED_ORDER' && r.status !== 'REJECTED');
  return `<div class="sec"><div class="inl" style="justify-content:space-between"><span>${badge(FUL_LABEL[o.fulfillment_status] || o.fulfillment_status, FUL_CLS[o.fulfillment_status])} ${payBadge(o.payment_status)} <span class="mu">Record: ${esc(ST_LABEL[o.status] || o.status)}</span></span><span class="mu">Placed ${fdt(o.created_at)}</span></div></div>
  <div class="sec fulfillment-box"><div class="inl" style="justify-content:space-between"><h3>Order fulfilment</h3>${o.expected_delivery_date ? badge('Expected ' + fday(o.expected_delivery_date), 'gd') : badge('Delivery date not set', 'wn')}</div>
    <p class="mu">Last updated ${fdt(o.fulfillment_updated_at) || 'â€”'} Â· Payment verification is managed separately.</p>
    ${fn.length ? `<div class="acts">${fn.map((n, i) => `<button class="btn ${['REJECTED','CANCELLED'].includes(n) ? 'danger' : i ? 'ghost' : ''}" data-act="ful-status" data-id="${esc(o.id)}" data-to="${n}">${esc(FUL_ACT[n])}</button>`).join('')}</div>` : `<p class="mu">No further fulfilment steps are available.</p>`}
    <form data-form="fulfillment" data-id="${esc(o.id)}" class="fulfillment-form">
      <div class="fg c2"><div class="f"><label for="ful-date">Expected delivery date</label><input id="ful-date" name="expected_delivery_date" type="date" value="${esc(o.expected_delivery_date || '')}"></div>
      <div class="f"><label for="ful-number">Courier / tracking number (optional)</label><input id="ful-number" name="courier_tracking_number" maxlength="80" value="${esc(o.courier_tracking_number || '')}" placeholder="Courier reference"></div></div>
      <div class="f"><label for="ful-note">Delivery note (optional)</label><textarea id="ful-note" name="delivery_note" maxlength="500" rows="2" placeholder="Customer-facing delivery update">${esc(o.delivery_note || '')}</textarea></div>
      <button class="btn ghost sm" type="submit">Save delivery details</button>
    </form></div>
  <div class="sec"><h3>Payment review</h3>${nx.length ? `<div class="f"><label for="onote">Payment review note (optional)</label><input id="onote" maxlength="200" placeholder="Add a note about the payment review"></div>
    <div class="acts">${nx.map((n, i) => `<button class="btn ${n === 'CANCELLED' || n === 'PAYMENT_REJECTED' ? 'danger' : i === 0 ? '' : 'ghost'}" data-act="ost" data-id="${esc(o.id)}" data-to="${n}">${esc(ACT_LABEL[n])}</button>`).join('')}</div>`
    : `<p class="mu" style="margin:0">${o.status === 'PAYMENT_REJECTED' || o.status === 'CANCELLED' ? 'Payment record is closed.' : 'No payment review is pending. Use Order fulfilment above to manage delivery.'}</p>`}
    ${o.fulfillment_status === 'DELIVERED' ? `<div class="acts"><button class="btn ghost sm" data-act="retform" data-id="${esc(o.id)}">Log a return</button></div>` : ''}
    ${o.status === 'CANCELLED' && o.payment_status === 'VERIFIED' && !hasRefund ? `<div class="note-box">This order was paid before it was cancelled. The customer is owed a refund.<div class="acts"><button class="btn sm" data-act="cxref" data-id="${esc(o.id)}">Record a refund</button></div></div>` : ''}</div>
  <div class="sec"><h3>Customer and delivery</h3><p style="margin:0 0 4px"><b>${esc(o.name)}</b></p><p style="margin:0 0 6px"><a href="tel:${esc(o.phone)}">${esc(o.phone)}</a> Â· <a href="https://wa.me/91${esc(o.phone)}" target="_blank" rel="noopener noreferrer">WhatsApp</a>${o.email ? ` Â· <a href="mailto:${esc(o.email)}">${esc(o.email)}</a>` : ''}</p>
    <p class="mu" style="margin:0">${addr}${a.instructions ? `<br>Delivery note: ${esc(a.instructions)}` : ''}</p><div class="acts"><button class="btn ghost sm" data-act="customer" data-phone="${esc(o.phone)}">Customer history</button></div></div>
  <div class="sec"><h3>Items</h3><table class="items"><tbody>${o.items.map(i => `<tr><td>${esc(i.name)}<div class="mu" style="font-size:12px">${esc(i.sku)} Â· ${esc(i.color)} Â· ${esc(i.size)} Â· ${i.qty} Ã— ${inr(i.unit_price)}</div></td><td>${inr(i.unit_price * i.qty)}</td></tr>`).join('')}</tbody></table>
    <div style="margin-top:10px"><div class="tot"><span>Subtotal</span><span>${inr(o.subtotal)}</span></div>${(o.offers || []).map(f => `<div class="tot"><span>Offer: ${esc(f.offer_name)}${f.times > 1 ? ' Ã— ' + f.times : ''}</span><span>âˆ’${inr(f.discount)}</span></div>`).join('')}<div class="tot"><span>Total discount${o.coupon_code ? ' (incl. coupon ' + esc(o.coupon_code) + ')' : ''}</span><span>âˆ’${inr(o.discount)}</span></div><div class="tot"><span>Shipping</span><span>${o.shipping ? inr(o.shipping) : 'Free'}</span></div><div class="tot b"><span>Total</span><span>${inr(o.total)}</span></div></div></div>
  <div class="sec"><h3>Payment</h3><p style="margin:0 0 6px">Status: ${payBadge(o.payment_status)} Â· UPI reference given: <b>${esc(o.payment_ref || 'none')}</b></p>
    ${o.payment_verified_by ? `<p class="mu" style="margin:0 0 6px">${o.payment_status === 'VERIFIED' ? 'Verified' : 'Rejected'} by <b>${esc(o.payment_verified_by)}</b> on ${fdt(o.payment_verified_at)}</p>` : ''}
    ${o.payment_status === 'PENDING' && o.status === 'PAYMENT_PENDING' ? `<div class="note-box">Open your UPI app and look for exactly <b>${inr(o.total)}</b> with this reference before you verify.</div>` : ''}
    <button class="btn ghost sm" data-act="proof" data-id="${esc(o.id)}">${o.proofs ? `View payment screenshot${o.proofs > 1 ? 's (' + o.proofs + ')' : ''}` : 'Check for screenshots'}</button><div id="proofs" aria-live="polite"></div></div>
  ${o.returns.length ? `<div class="sec"><h3>Returns and refunds</h3>${o.returns.map(r => `<div class="tot"><span><button class="lnk" data-act="ret-open-id" data-id="${r.id}">Return #${r.id}</button> ${badge(RET_LABEL[r.status], RET_CLS[r.status])}</span><span>${r.status === 'REFUNDED' ? inr(r.refund_amount) : ''}</span></div>`).join('')}</div>` : ''}
  <div class="sec"><h3>History</h3><ul class="tl">${o.history.map(h => `<li>${stBadge(h.status)}${h.note ? ' ' + esc(h.note) : ''}<div class="mu">${fdt(h.at)}${h.by_user ? ' Â· by ' + esc(h.by_user) : ''}</div></li>`).join('')}</ul></div>`;
}
async function loadProof(id) {
  const box = $('#proofs'); if (!box) return; box.innerHTML = '<div class="load"><span class="sp"></span>Loadingâ€¦</div>';
  try {
    const L = await api('GET', '/api/owner/orders/' + encodeURIComponent(id) + '/proof');
    box.innerHTML = L.length ? L.map(p => `<img class="proof" src="data:${esc(p.mime)};base64,${p.data}" alt="Payment screenshot uploaded ${esc(fdt(p.at))}">`).join('') : '<p class="mu">The customer has not uploaded a screenshot.</p>';
  } catch (e) { box.innerHTML = `<p class="er">${esc(e.message)}</p>`; }
}
const STATUS_CONFIRM = {
  PAID: o => ({ title: 'Verify this payment?', body: `Only continue if you have seen exactly <b>${inr(o.total)}</b> in your UPI account for ${esc(o.id)}. The customer will see the payment as verified.`, ok: 'Payment received', cancel: 'Not yet' }),
  PAYMENT_REJECTED: o => ({ title: 'Reject this payment?', body: `The order is closed and its stock goes back on sale. A reason is required.`, ok: 'Reject payment', danger: true }),
  CANCELLED: o => ({ title: 'Cancel this order?', body: `The items go back into stock and the order cannot be reopened. A reason is required.${o.payment_status === 'VERIFIED' ? ' The customer already paid, so you will need to refund them. You can record it afterwards.' : ''}`, ok: 'Cancel order', danger: true })
};
async function askReason(cfg) {
  const r = await dialog(`<form><h2 id="dgt">${esc(cfg.title)}</h2><p>${cfg.body}</p><div class="f"><label for="rsn">Reason (saved in the order history)</label><textarea id="rsn" name="reason" rows="3" minlength="3" maxlength="200" required></textarea></div><div class="df"><button class="btn ghost" type="button" data-dg="no">Keep it as is</button><button class="btn danger" type="submit">${esc(cfg.ok)}</button></div></form>`);
  return r && r.reason ? r.reason.trim() : null;
}
async function changeStatus(id, to, note) {
  const o = current && current.order && current.order.id === id ? current.order : null;
  const cfg = STATUS_CONFIRM[to] && o ? STATUS_CONFIRM[to](o) : null;
  if (cfg && (to === 'CANCELLED' || to === 'PAYMENT_REJECTED')) { note = await askReason(cfg); if (!note) return false; }
  else if (cfg && !(await confirmBox(cfg))) return false;
  await api('POST', '/api/owner/orders/' + encodeURIComponent(id) + '/status', { status: to, note: note || '' });
  toast(`${id}: ${ST_LABEL[to]}`); pollSummary(); RELOAD[cur] && RELOAD[cur]();
  if (drawerEl && current && current.id === id) await renderOrder(id); return true;
}
async function changeFulfillment(id, to, btn) {
  let reason = '';
  if (to === 'REJECTED' || to === 'CANCELLED') {
    reason = await askReason({ title: to === 'REJECTED' ? 'Reject this order?' : 'Cancel this order?', body: 'A reason is required and will be included in the customer update.', ok: FUL_ACT[to] });
    if (!reason) return;
  }
  await busy(btn, () => api('POST', `/api/owner/orders/${encodeURIComponent(id)}/fulfillment`, { status: to, reason }));
  toast(`${id}: ${FUL_LABEL[to]}`); pollSummary(); RELOAD[cur] && RELOAD[cur]();
  if (drawerEl && current && current.id === id) await renderOrder(id);
}
async function quickPay(id, to, btn) {
  const total = btn.dataset.total, o = { id, total: +total, payment_status: 'PENDING' };
  const cfg = STATUS_CONFIRM[to](o); let note = '';
  if (to === 'PAYMENT_REJECTED') { note = await askReason(cfg); if (!note) return; } else if (!(await confirmBox(cfg))) return;
  await busy(btn, async () => { await api('POST', `/api/owner/orders/${encodeURIComponent(id)}/status`, { status: to, note }); toast(`${id}: ${ST_LABEL[to]}`); pollSummary(); RELOAD.payments(); });
}

/* ======================= Payments ======================= */
VIEWS.payments = main => {
  const s = lstate('payments', { tab: 'PENDING', q: '', sort: 'new', page: 1, per_page: 20 });
  const tabs = [['PENDING', 'Pending'], ['VERIFIED', 'Paid'], ['REJECTED', 'Rejected']];
  main.innerHTML = `<div class="ph"><div><h2>Payment verification</h2><p>Customers pay by UPI. An order counts as paid only after you confirm the money reached your account.</p></div></div>
    <div class="tabs" role="tablist">${tabs.map(t => `<button class="tab" role="tab" aria-selected="${s.tab === t[0]}" data-act="paytab" data-v="${t[0]}">${t[1]}</button>`).join('')}</div>
    ${filterBar('payments', [{ f: 'q', label: 'Search', ph: 'Order number, name or phone', cls: 'grow' }, { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['old', 'Oldest first'], ['high', 'Highest amount'], ['low', 'Lowest amount']] }])}<div class="box" id="plist"></div>`;
  RELOAD.payments = () => fill($('#plist'), () => api('GET', '/api/owner/orders?' + qs({ q: s.q, sort: s.sort, page: s.page, per_page: s.per_page, payment: s.tab, status: s.tab === 'PENDING' ? 'PAYMENT_PENDING' : '' })), r => !r.total
    ? empty(s.tab === 'PENDING' ? 'No payments waiting' : 'Nothing here yet', s.tab === 'PENDING' ? '<p>New orders with a UPI payment to check will appear here.</p>' : '') : table([
      { h: 'Order', c: r => `<button class="lnk" data-act="order-proof" data-id="${esc(r.id)}">${esc(r.id)}</button><div class="sub">${fdt(r.created_at)}</div>` }, { h: 'Customer', c: r => `${esc(r.name)}<div class="sub">${esc(r.phone)}</div>` },
      { h: 'Amount', c: r => inr(r.total), cls: 'r nw' }, { h: 'UPI reference', c: r => esc(r.payment_ref || 'none') }, { h: 'Screenshots', c: r => r.proofs, cls: 'r' }, { h: 'Order status', c: r => stBadge(r.status) },
      { h: 'Actions', cls: 'act', c: r => `<button class="btn ghost sm" data-act="order-proof" data-id="${esc(r.id)}">Review</button>${s.tab === 'PENDING' ? ` <button class="btn sm" data-act="qpay" data-to="PAID" data-id="${esc(r.id)}" data-total="${r.total}">Verify</button> <button class="btn danger sm" data-act="qpay" data-to="PAYMENT_REJECTED" data-id="${esc(r.id)}" data-total="${r.total}">Reject</button>` : ''}` }], r.items, { label: 'Payments' }) + pager(r, 'payments', 'payments'));
  RELOAD.payments();
};

/* ======================= Returns and refunds ======================= */
VIEWS.returns = main => {
  const s = lstate('returns', { q: '', status: '', sort: 'new', page: 1, per_page: 20 });
  main.innerHTML = `<div class="ph"><div><h2>Returns and refunds</h2><p>Approve returns, record received items and note how each refund was paid. Refunds are paid by you outside this dashboard, then recorded here.</p></div></div>
    ${filterBar('returns', [{ f: 'q', label: 'Search', ph: 'Order number, name or phone', cls: 'grow' }, { f: 'status', label: 'Status', type: 'select', opts: [['', 'All statuses'], ...Object.entries(RET_LABEL)] }, { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['old', 'Oldest first'], ['high', 'Largest refund']] }])}<div class="box" id="rlist"></div>`;
  RELOAD.returns = () => fill($('#rlist'), () => api('GET', '/api/owner/returns?' + qs(s)), r => { RCACHE = Object.fromEntries(r.items.map(x => [x.id, x])); return !r.total ? empty('No returns or refunds', '<p>Customer return requests and refunds you log appear here.</p>') : table([
    { h: 'Return', c: r => `<button class="lnk" data-act="ret-open" data-id="${r.id}">#${r.id}</button><div class="sub">${fdt(r.created_at)}</div>` }, { h: 'Order', c: r => esc(r.order_id) }, { h: 'Customer', c: r => `${esc(r.name)}<div class="sub">${esc(r.phone)}</div>` },
    { h: 'Reason', c: r => esc(r.reason.length > 60 ? r.reason.slice(0, 60) + 'â€¦' : r.reason) }, { h: 'Type', c: r => r.kind === 'RETURN' ? 'Return' : 'Cancelled order' }, { h: 'Refund', c: r => r.status === 'REFUNDED' ? inr(r.refund_amount) : 'â€”', cls: 'r' }, { h: 'Status', c: r => badge(RET_LABEL[r.status], RET_CLS[r.status]) }], r.items, { act: 'ret-open', label: 'Returns' }) + pager(r, 'returns', 'returns'); });
  RELOAD.returns();
};
let RCACHE = {};
function returnHtml(r) {
  const nx = r.next || [];
  return `<div class="sec"><div class="inl" style="justify-content:space-between"><span>${badge(RET_LABEL[r.status], RET_CLS[r.status])} ${badge(r.kind === 'RETURN' ? 'Return' : 'Cancelled order refund')}</span><span class="mu">Opened ${fdt(r.created_at)}</span></div></div>
  <div class="sec"><h3>Order</h3><p style="margin:0 0 4px"><button class="lnk" data-act="order" data-id="${esc(r.order_id)}">${esc(r.order_id)}</button> Â· order total ${inr(r.order_total)}</p><p class="mu" style="margin:0">${esc(r.name || '')} ${r.phone ? 'Â· ' + esc(r.phone) : ''}</p></div>
  <div class="sec"><h3>Items</h3>${r.items.map(i => `<div class="tot"><span>${esc(i.name)}<div class="mu" style="font-size:12px">${esc(i.color)} Â· ${esc(i.size)}</div></span><span>Ã— ${i.qty}</span></div>`).join('')}</div>
  <div class="sec"><h3>Reason</h3><p style="margin:0;white-space:pre-wrap">${esc(r.reason)}</p></div>
  ${r.status === 'REFUNDED' ? `<div class="sec"><h3>Refund</h3><dl class="kv"><dt>Amount</dt><dd>${inr(r.refund_amount)}</dd><dt>Paid by</dt><dd>${esc(r.refund_method)}</dd><dt>Reference</dt><dd>${esc(r.refund_ref || 'none')}</dd></dl></div>` : ''}
  ${nx.length ? `<div class="sec"><h3>Next step</h3>
    <div class="f"><label for="rnote">Note (optional)</label><textarea id="rnote" maxlength="300" rows="2">${esc(r.owner_note || '')}</textarea></div>
    ${nx.includes('RECEIVED') ? `<label class="chk"><input type="checkbox" id="rrestock"> Put the returned items back into stock</label>` : ''}
    ${nx.includes('REFUNDED') ? `<div class="fg c3"><div class="f"><label for="ramt">Refund amount (â‚¹)</label><input id="ramt" inputmode="decimal" placeholder="0.00"></div><div class="f"><label for="rmeth">Paid by</label><select id="rmeth"><option>UPI</option><option>Bank transfer</option><option>Cash</option><option>Store credit</option><option>Other</option></select></div><div class="f"><label for="rref">Reference</label><input id="rref" maxlength="60" placeholder="UPI or bank reference"></div></div>` : ''}
    <p class="err" id="rerr" role="alert"></p>
    <div class="acts">${nx.map(n => `<button class="btn ${n === 'REJECTED' ? 'danger' : n === 'REFUNDED' ? '' : 'ghost'}" data-act="rupd" data-id="${r.id}" data-to="${n}">${n === 'APPROVED' ? 'Approve' : n === 'REJECTED' ? 'Reject' : n === 'RECEIVED' ? 'Mark item received' : 'Record refund'}</button>`).join('')}</div></div>`
    : `<div class="sec"><h3>Note</h3><p class="mu" style="margin:0">${esc(r.owner_note || 'No note.')}</p></div>`}`;
}
function openReturn(r) { openDrawer({ title: 'Return #' + r.id, body: returnHtml(r), wide: true }); current = { kind: 'return', id: r.id, row: r }; }
async function openReturnById(id) {
  if (RCACHE[id]) return openReturn(RCACHE[id]);
  openDrawer({ title: 'Return #' + id, body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true });
  try { const res = await api('GET', '/api/owner/returns?' + qs({ per_page: 100 })); const r = res.items.find(x => x.id === +id); if (!r) throw new Error('Return not found'); RCACHE[id] = r; openReturn(r); }
  catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}
async function openReturnForm(id) {
  openDrawer({ title: 'Log a return', body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', guard: true });
  try {
    const o = await api('GET', '/api/owner/orders/' + encodeURIComponent(id));
    setDrawer({ body: `<form data-form="retnew" data-id="${esc(id)}"><p class="mu">Order ${esc(id)} Â· ${esc(o.name)}. Enter how many of each item are coming back.</p>${o.items.map(i => `<div class="tot"><label for="ri${i.id}" style="margin:0;color:var(--iv)">${esc(i.name)}<span class="mu"> ${esc(i.color)} Â· ${esc(i.size)} Â· bought ${i.qty}</span></label><select id="ri${i.id}" data-item="${i.id}" style="width:80px">${Array.from({ length: i.qty + 1 }, (_, n) => `<option>${n}</option>`).join('')}</select></div>`).join('')}
      <div class="f" style="margin-top:14px"><label for="rreason">Reason</label><textarea id="rreason" maxlength="500" required minlength="5" placeholder="What did the customer say?"></textarea></div><p class="err" id="rnerr" role="alert"></p><div class="acts"><button class="btn" type="submit">Log return</button></div></form>` });
  } catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}

/* ======================= Customers ======================= */
VIEWS.customers = main => {
  const s = lstate('customers', { q: '', sort: 'recent', page: 1, per_page: 20 });
  main.innerHTML = `<div class="ph"><div><h2>Customers</h2><p>Everyone who has ordered. Details are visible only to you.</p></div></div>${filterBar('customers', [{ f: 'q', label: 'Search', ph: 'Name, phone or email', cls: 'grow' }, { f: 'sort', label: 'Sort by', type: 'select', opts: [['recent', 'Newest customers'], ['name', 'Name A to Z'], ['orders', 'Most orders'], ['spent', 'Highest spend']] }])}<div class="box" id="clist"></div>`;
  RELOAD.customers = () => fill($('#clist'), () => api('GET', '/api/owner/customers?' + qs(s)), r => !r.total ? empty('No customers found', '<p>Customers appear here after their first order.</p>') : table([
    { h: 'Customer', c: r => `<button class="lnk" data-act="customer" data-phone="${esc(r.phone)}">${esc(r.name)}</button><div class="sub">${esc(r.phone)}${r.email ? ' Â· ' + esc(r.email) : ''}</div>` }, { h: 'Orders', c: r => r.orders, cls: 'r' },
    { h: 'Spent', c: r => inr(r.spent), cls: 'r nw' }, { h: 'Last order', c: r => r.last_order ? fday(r.last_order) : 'â€”' }, { h: 'Joined', c: r => fday(r.created_at) }], r.items, { act: 'customer', idKey: 'phone', label: 'Customers' }) + pager(r, 'customers', 'customers'));
  RELOAD.customers();
};
async function openCustomer(phone) {
  openDrawer({ title: 'Customer', body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true });
  try {
    const d = await api('GET', '/api/owner/customers/' + encodeURIComponent(phone)), u = d.customer;
    setDrawer({ title: u.name, body: `<div class="sec"><p style="margin:0 0 6px"><a href="tel:${esc(u.phone)}">${esc(u.phone)}</a> Â· <a href="https://wa.me/91${esc(u.phone)}" target="_blank" rel="noopener noreferrer">WhatsApp</a>${u.email ? ` Â· <a href="mailto:${esc(u.email)}">${esc(u.email)}</a>` : ''}</p><p class="mu" style="margin:0">Customer since ${fday(u.created_at)}</p></div>
      <div class="sec"><dl class="kv"><dt>Orders</dt><dd>${d.orders.length}</dd><dt>Order value</dt><dd>${inr(d.total_order_value)} (cancelled orders excluded)</dd><dt>Discounts used</dt><dd>${inr(d.total_discounts)}</dd></dl></div>
      <div class="sec"><h3>Order history</h3>${d.orders.length ? table([{ h: 'Order', c: r => `<button class="lnk" data-act="order" data-id="${esc(r.id)}">${esc(r.id)}</button><div class="sub">${fdt(r.created_at)}</div>` }, { h: 'Total', c: r => inr(r.total), cls: 'r nw' }, { h: 'Coupon', c: r => esc(r.coupon_code || 'â€”') }, { h: 'Status', c: r => stBadge(r.status) }], d.orders, { act: 'order', label: 'Order history' }) : empty('No orders')}</div>` });
  } catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}

/* ======================= Products ======================= */
let CAT = [];
const COLHEX = { Black: '#141414', Ivory: '#EDE6D6', Navy: '#1d2b4a', Olive: '#59603a', Sand: '#c8b48a', Charcoal: '#3b3b3b', Sky: '#8fb3d6', Wine: '#6b1f2e', Stone: '#a9a396', Forest: '#2c4a3a' };
const PRESET = ['S', 'M', 'L', 'XL', 'XXL', 'XXXL'];
const sizeRank = s => { const i = PRESET.indexOf(s.toUpperCase()); return i >= 0 ? [0, i, ''] : /^\d+$/.test(s) ? [1, +s, ''] : [2, 0, s]; };
const sizeCmp = (a, b) => { const x = sizeRank(a), y = sizeRank(b); return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]); };
const catOpts = () => [['', 'All categories'], ...CAT.map(c => [c.name, c.name])];
VIEWS.products = async main => {
  try { CAT = await api('GET', '/api/owner/categories'); } catch (e) { /* filter falls back to empty */ }
  const s = lstate('products', { q: '', category: '', status: '', stock: '', sort: 'new', page: 1, per_page: 20 });
  main.innerHTML = `<div class="ph"><div><h2>Products</h2><p>Add products with photos, sizes, colours, stock and pricing. Changes show on the storefront straight away.</p></div><button class="btn" data-act="prod-new">Add product</button></div>
    ${filterBar('products', [{ f: 'q', label: 'Search', ph: 'Name, SKU or category', cls: 'grow' }, { f: 'category', label: 'Category', type: 'select', opts: catOpts() },
      { f: 'status', label: 'Visibility', type: 'select', opts: [['', 'All'], ['active', 'Live in store'], ['hidden', 'Hidden']] }, { f: 'stock', label: 'Stock', type: 'select', opts: [['', 'Any stock'], ['in', 'In stock'], ['low', 'Low stock'], ['out', 'Sold out']] },
      { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['name', 'Name A to Z'], ['price_lo', 'Price: low to high'], ['price_hi', 'Price: high to low'], ['stock_lo', 'Stock: lowest first'], ['stock_hi', 'Stock: highest first']] }])}<div class="box" id="plist2"></div>`;
  RELOAD.products = () => fill($('#plist2'), () => api('GET', '/api/owner/products?' + qs(s)), r => !r.total ? empty('No products found', `<p>${s.q || s.category || s.status || s.stock ? 'Try clearing the filters.' : 'Add your first product to start selling.'}</p>`) : table([
    { h: 'Product', cls: 'pn-c', c: r => `<div class="pn">${r.image ? `<img class="thumb" src="${esc(r.image)}" alt="" loading="lazy">` : `<span class="thumb" aria-hidden="true">${initial(r.name)}</span>`}<span><button class="lnk" data-act="prod-edit" data-id="${esc(r.id)}">${esc(r.name)}</button><div class="sub">${esc(r.sku)}${r.is_sample ? ' Â· sample' : ''}</div></span></div>` },
    { h: 'Category', c: r => `${esc(r.category)}${r.subcategory ? `<div class="sub">${esc(r.subcategory)}</div>` : ''}` },
    { h: 'Price', cls: 'r nw', c: r => `${inr(r.price)}${r.discount ? `<span class="strike">${inr(r.mrp)}</span><div class="sub">${r.discount}% off</div>` : ''}` },
    { h: 'Stock', cls: 'r nw', c: r => `${r.stock}${r.stock === 0 ? ' ' + badge('Sold out', 'er') : r.low ? ' ' + badge(r.low + ' low', 'wn') : ''}` },
    { h: 'Visibility', c: r => r.is_active ? badge('Live', 'ok') : badge('Hidden') },
    { h: 'Actions', cls: 'act', c: r => `<button class="btn ghost sm" data-act="prod-edit" data-id="${esc(r.id)}">Edit</button> <button class="btn ghost sm" data-act="prod-vis" data-id="${esc(r.id)}" data-on="${r.is_active ? 0 : 1}">${r.is_active ? 'Hide' : 'Show'}</button> <button class="btn danger sm" data-act="prod-del" data-id="${esc(r.id)}" data-name="${esc(r.name)}">Delete</button>` }], r.items, { label: 'Products' }) + pager(r, 'products', 'products'));
  RELOAD.products();
};
let F = null;
const blankProduct = () => ({ id: null, sku: '', name: '', category: CAT[0] ? CAT[0].name : '', subcategory: '', description: '', fabric: '', fit: '', care: '', price: '', mrp: '', is_active: true, is_sample: false, is_new: true, is_featured: false, is_trending: false, images: [], sizes: ['S', 'M', 'L', 'XL'], rows: [{ color: '', hex: '#777777', stocks: {} }] });
function fromProduct(p) {
  const sizes = [...new Set(p.variants.map(v => v.size))].sort(sizeCmp), rows = [];
  p.variants.forEach(v => { let r = rows.find(x => x.color === v.color); if (!r) rows.push(r = { color: v.color, hex: (p.swatches || {})[v.color] || COLHEX[v.color] || '#777777', stocks: {} }); r.stocks[v.size] = String(v.stock); });
  return { id: p.id, sku: p.sku, name: p.name, category: p.category, subcategory: p.subcategory, description: p.description, fabric: p.fabric, fit: p.fit, care: p.care, price: rs(p.price), mrp: rs(p.mrp), is_active: p.is_active, is_sample: p.is_sample, is_new: p.is_new, is_featured: p.is_featured, is_trending: p.is_trending, images: p.images.slice(), sizes, rows: rows.length ? rows : blankProduct().rows };
}
async function openProduct(id) {
  openDrawer({ title: id ? 'Edit product' : 'Add product', body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true, guard: true });
  try {
    const [cats, p] = await Promise.all([api('GET', '/api/owner/categories'), id ? api('GET', '/api/owner/products/' + encodeURIComponent(id)) : null]);
    CAT = cats; if (!cats.length) { setDrawer({ body: empty('Add a category first', '<p>Products need a category. Open Categories, add one, then come back.</p>') }); return; }
    F = p ? fromProduct(p) : blankProduct(); if (!CAT.some(c => c.name === F.category)) F.category = CAT[0].name;
    setDrawer({ body: productForm(), footer: `${id ? '<button class="btn danger" type="button" data-act="prod-del" data-id="' + esc(id) + '" data-name="' + esc(F.name) + '" style="margin-right:auto">Delete product</button>' : ''}<button class="btn ghost" type="button" data-act="close">Cancel</button><button class="btn" type="submit" form="pform">${id ? 'Save changes' : 'Add product'}</button>` });
    renderGal(); renderMx(); priceNote();
  } catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}
function subOpts(cat, sel) { const c = CAT.find(x => x.name === cat); return `<option value="">None</option>${(c ? c.children : []).map(s => `<option ${s.name === sel ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}`; }
function productForm() {
  const f = F;
  return `<form id="pform" data-form="product" novalidate>
  <div class="sec"><h3>Basics</h3><div class="fg c2"><div class="f"><label for="pf-name">Product name</label><input id="pf-name" maxlength="120" value="${esc(f.name)}" required></div><div class="f"><label for="pf-sku">SKU</label><input id="pf-sku" maxlength="40" value="${esc(f.sku)}" placeholder="GV-CS-001" required><div class="hint">Letters, digits, dot, dash. Must be unique.</div></div>
    <div class="f"><label for="pf-cat">Category</label><select id="pf-cat">${CAT.map(c => `<option ${c.name === f.category ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></div><div class="f"><label for="pf-sub">Subcategory</label><select id="pf-sub">${subOpts(f.category, f.subcategory)}</select></div></div>
    <div class="f"><label for="pf-desc">Description</label><textarea id="pf-desc" maxlength="2000" rows="3">${esc(f.description)}</textarea></div>
    <div class="fg c3"><div class="f"><label for="pf-fab">Fabric</label><input id="pf-fab" maxlength="60" value="${esc(f.fabric)}"></div><div class="f"><label for="pf-fit">Fit</label><input id="pf-fit" maxlength="30" value="${esc(f.fit)}" placeholder="Slim, Regularâ€¦"></div><div class="f"><label for="pf-care">Care</label><input id="pf-care" maxlength="300" value="${esc(f.care)}"></div></div></div>
  <div class="sec"><h3>Pricing</h3><div class="fg c3"><div class="f"><label for="pf-mrp">MRP (â‚¹)</label><input id="pf-mrp" inputmode="decimal" value="${esc(f.mrp)}" placeholder="1200"></div><div class="f"><label for="pf-disc">Discount (%)</label><input id="pf-disc" inputmode="decimal" placeholder="20"></div><div class="f"><label for="pf-price">Selling price (â‚¹)</label><input id="pf-price" inputmode="decimal" value="${esc(f.price)}" placeholder="960"></div></div><div class="hint" id="pf-pnote" aria-live="polite"></div></div>
  <div class="sec"><h3>Photos</h3><p class="hint" style="margin:0 0 10px">The first photo is the main one. Up to 8 photos, JPG, PNG or WebP.</p><div class="gal" id="gal"></div><input type="file" id="pf-files" accept="image/jpeg,image/png,image/webp" multiple hidden></div>
  <div class="sec"><h3>Colours, sizes and stock</h3><p class="hint" style="margin:0">Leave a box empty if that size is not offered in that colour. Enter 0 for sold out.</p><div class="szs" id="szs"></div><div class="inl" style="margin-bottom:10px"><input id="pf-newsz" maxlength="12" placeholder="Other size, e.g. 32" style="max-width:190px" aria-label="Add another size"><button class="btn ghost sm" type="button" data-act="szadd">Add size</button></div><div class="mx" id="mx"></div><div class="acts"><button class="btn ghost sm" type="button" data-act="coladd">Add colour</button></div></div>
  <div class="sec"><h3>Visibility</h3><label class="chk"><input type="checkbox" id="pf-active" ${f.is_active ? 'checked' : ''}> Show in the store</label><label class="chk"><input type="checkbox" id="pf-new" ${f.is_new ? 'checked' : ''}> Mark as a new arrival</label><label class="chk"><input type="checkbox" id="pf-feat" ${f.is_featured ? 'checked' : ''}> Featured on the home page</label><label class="chk"><input type="checkbox" id="pf-trend" ${f.is_trending ? 'checked' : ''}> Trending (shown among best sellers)</label>${f.is_sample ? `<label class="chk"><input type="checkbox" id="pf-sample" checked> Label as a sample product on the storefront</label>` : ''}</div>
  <p class="err" id="pf-err" role="alert"></p></form>`;
}
function renderGal() {
  const g = $('#gal'); if (!g) return;
  g.innerHTML = F.images.map((u, i) => `<div class="gi"><img src="${esc(u)}" alt="Product photo ${i + 1}">${i === 0 ? '<span class="bd gd mn">Main</span>' : ''}<div class="gb"><button type="button" data-act="gmove" data-i="${i}" data-d="-1" aria-label="Move photo ${i + 1} earlier" ${i === 0 ? 'disabled' : ''}>â€¹</button><button type="button" data-act="gdel" data-i="${i}" aria-label="Remove photo ${i + 1}">âœ•</button><button type="button" data-act="gmove" data-i="${i}" data-d="1" aria-label="Move photo ${i + 1} later" ${i === F.images.length - 1 ? 'disabled' : ''}>â€º</button></div></div>`).join('') +
    (F.images.length < 8 ? `<button type="button" class="add-img" data-act="gadd"><span>+ Add photos</span></button>` : '');
}
function syncMx() { $$('#mx tr[data-r]').forEach(tr => { const r = F.rows[+tr.dataset.r]; if (!r) return; r.color = $('[data-c=name]', tr).value; r.hex = $('[data-c=hex]', tr).value; $$('input[data-sz]', tr).forEach(i => { r.stocks[i.dataset.sz] = i.value; }); }); }
function renderMx() {
  const all = [...new Set([...PRESET, ...F.sizes])].sort(sizeCmp);
  $('#szs').innerHTML = all.map(s => `<button type="button" class="chip" aria-pressed="${F.sizes.includes(s)}" data-act="szt" data-sz="${esc(s)}">${esc(s)}</button>`).join('');
  const sz = F.sizes.slice().sort(sizeCmp);
  $('#mx').innerHTML = `<table><thead><tr><th scope="col">Colour</th>${sz.map(s => `<th scope="col">${esc(s)}</th>`).join('')}<th><span class="sr-only" style="position:absolute;left:-999px">Remove</span></th></tr></thead><tbody>${F.rows.map((r, i) => `<tr data-r="${i}"><td><div class="cn"><input type="color" data-c="hex" value="${esc(r.hex)}" aria-label="Swatch colour"><input type="text" data-c="name" value="${esc(r.color)}" maxlength="30" placeholder="Colour name" aria-label="Colour name"></div></td>${sz.map(s => `<td><input type="number" min="0" max="100000" data-sz="${esc(s)}" value="${esc(r.stocks[s] ?? '')}" aria-label="Stock for ${esc(r.color || 'colour')} ${esc(s)}"></td>`).join('')}<td><button type="button" class="btn danger sm" data-act="coldel" data-i="${i}" aria-label="Remove colour">âœ•</button></td></tr>`).join('')}</tbody></table>`;
}
function priceNote() {
  const mrp = money($('#pf-mrp').value), price = money($('#pf-price').value), n = $('#pf-pnote'); if (!n) return;
  if (mrp && price && price <= mrp) { if (document.activeElement !== $('#pf-disc')) $('#pf-disc').value = mrp ? String(Math.round((mrp - price) * 1000 / mrp) / 10) : ''; n.textContent = price < mrp ? `Customers save ${inr(mrp - price)} (${Math.round((mrp - price) * 100 / mrp)}% off).` : 'No discount: selling price equals MRP.'; n.className = 'hint'; }
  else if (mrp && price && price > mrp) { n.textContent = 'The selling price cannot be higher than the MRP.'; n.className = 'hint er'; } else n.textContent = '';
}
function onPriceInput(id) {
  const mrp = money($('#pf-mrp').value);
  if (id === 'pf-disc' && mrp) { const d = parseFloat($('#pf-disc').value); if (d >= 0 && d <= 100) $('#pf-price').value = String(Math.round(mrp * (1 - d / 100)) / 100); }
  priceNote();
}
async function prepImage(f) {
  if (!f || !f.size) throw new Error('The selected file is empty.');
  if (f.size > 20_000_000) throw new Error('Choose an image smaller than 20 MB before compression.');

  let bitmap = null;
  let source = null;
  let objectUrl = null;

  try {
    if (typeof createImageBitmap === 'function') {
      try {
        bitmap = await createImageBitmap(f);
        source = bitmap;
      } catch (_) {
        bitmap = null;
      }
    }

    if (!source) {
      objectUrl = URL.createObjectURL(f);
      source = await new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = () => reject(new Error('This image format cannot be decoded by your browser.'));
        img.src = objectUrl;
      });
    }

    const width = source.width;
    const height = source.height;

    if (!width || !height) throw new Error('The selected image has invalid dimensions.');

    const scale = Math.min(1, 1920 / Math.max(width, height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));

    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Image processing is unavailable in this browser.');

    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);

    let blob = null;
    for (const quality of [0.88, 0.82, 0.76, 0.70, 0.64, 0.58]) {
      blob = await new Promise((resolve, reject) => {
        canvas.toBlob(result => {
          if (result) resolve(result);
          else reject(new Error('Image compression failed. Try another image.'));
        }, 'image/jpeg', quality);
      });

      if (blob.size <= 2_800_000) break;
    }

    if (!blob || blob.size > 2_800_000) {
      throw new Error('This image is too large to compress safely. Choose a smaller image.');
    }

    return await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || '');
        const comma = result.indexOf(',');
        if (comma < 0) reject(new Error('Could not prepare the image for upload.'));
        else resolve(result.slice(comma + 1));
      };
      reader.onerror = () => reject(new Error('Could not read the compressed image.'));
      reader.readAsDataURL(blob);
    });
  } finally {
    if (bitmap) bitmap.close();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  }
}

async function addImages(files) {
  const allowedTypes = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp'];
  const allowedExtensions = ['jpg', 'jpeg', 'png', 'webp'];

  for (const f of files) {
    if (F.images.length >= 8) {
      toast('A product can have up to 8 photos.', true);
      break;
    }

    const ext = (f.name.split('.').pop() || '').toLowerCase();
    const mime = (f.type || '').toLowerCase();

    if (!allowedExtensions.includes(ext) ||
        (mime && !allowedTypes.includes(mime))) {
      toast(`${f.name}: choose a JPG, PNG or WebP image.`, true);
      continue;
    }

    try {
      const data = await prepImage(f);
      const result = await api('POST', '/api/owner/uploads', { data });

      if (!result || typeof result.url !== 'string' ||
          !result.url.startsWith('/uploads/products/')) {
        throw new Error('The server did not return a valid image URL.');
      }

      F.images.push(result.url);
      dirty = true;
      renderGal();
      toast(`${f.name}: photo uploaded successfully.`);
    } catch (e) {
      toast(`${f.name}: ${e.message || 'Upload failed. Please try again.'}`, true);
    }
  }
}
async function saveProduct(form) {
  syncMx(); const err = $('#pf-err'), fail = m => { err.textContent = m; toast(m, true); return false; }; err.textContent = '';
  const g = id => $('#' + id).value, price = money(g('pf-price')), mrp = money(g('pf-mrp'));
  if (g('pf-name').trim().length < 2) return fail('Enter the product name.');
  if (g('pf-sku').trim().length < 2) return fail('Enter a SKU.');
  if (!mrp) return fail('Enter the MRP in rupees, for example 1200.');
  if (!price) return fail('Enter the selling price in rupees, for example 960.');
  if (price > mrp) return fail('The selling price cannot be higher than the MRP.');
  const variants = [], swatches = {};
  for (const r of F.rows) {
    const name = r.color.trim(); if (!name) continue; swatches[name] = r.hex;
    for (const sz of F.sizes) { const v = r.stocks[sz]; if (v === '' || v == null) continue; const n = wholeNum(v); if (n == null) return fail(`Stock for ${name} / ${sz} must be a whole number.`); variants.push({ color: name, size: sz, stock: n }); }
  }
  if (!variants.length) return fail('Add at least one colour with stock in at least one size.');
  const body = { sku: g('pf-sku'), name: g('pf-name'), category: g('pf-cat'), subcategory: g('pf-sub'), description: g('pf-desc'), fabric: g('pf-fab'), fit: g('pf-fit'), care: g('pf-care'), price, mrp, is_active: $('#pf-active').checked, is_new: $('#pf-new').checked, is_featured: $('#pf-feat').checked, is_trending: $('#pf-trend').checked, images: F.images, variants, swatches };
  if ($('#pf-sample')) body.is_sample = $('#pf-sample').checked;
  const btn = $('button[form=pform]');
  try {
    await busy(btn, async () => { F.id ? await api('PATCH', '/api/owner/products/' + encodeURIComponent(F.id), body) : await api('POST', '/api/owner/products', body); });
    dirty = false; forceCloseDrawer(); toast(F.id ? 'Product saved' : 'Product added'); RELOAD.products && RELOAD.products(); pollSummary();
  } catch (e) { fail(e.message); }
}

/* ======================= Categories ======================= */
VIEWS.categories = main => {
  main.innerHTML = `<div class="ph"><div><h2>Categories</h2><p>Organise the catalogue. Customers browse by category; subcategories refine it.</p></div></div>
    <form class="bar" data-form="catnew" style="max-width:520px"><div class="grow"><label for="cn-name">New category</label><input id="cn-name" maxlength="60" placeholder="For example: Blazers" required></div><div class="fit"><button class="btn" type="submit">Add category</button></div></form><div class="box" id="catbox"></div>`;
  RELOAD.categories = () => fill($('#catbox'), () => api('GET', '/api/owner/categories'), t => { CAT = t; return !t.length ? empty('No categories yet', '<p>Add your first category above.</p>') : t.map(c => `<section class="panel"><div class="ph" style="margin:0 0 8px"><div><h3>${esc(c.name)}</h3><span class="mu">${c.products} product${c.products === 1 ? '' : 's'}</span></div><div class="acts" style="margin:0"><button class="btn ghost sm" data-act="sub-add" data-id="${c.id}" data-name="${esc(c.name)}">Add subcategory</button><button class="btn ghost sm" data-act="cat-ren" data-id="${c.id}" data-name="${esc(c.name)}">Rename</button><button class="btn danger sm" data-act="cat-del" data-id="${c.id}" data-name="${esc(c.name)}">Delete</button></div></div>
      ${c.children.length ? c.children.map(s => `<div class="tot" style="border-top:1px solid #24211c"><span>${esc(s.name)} <span class="mu">Â· ${s.products} product${s.products === 1 ? '' : 's'}</span></span><span class="acts" style="margin:0"><button class="btn ghost sm" data-act="cat-ren" data-id="${s.id}" data-name="${esc(s.name)}">Rename</button><button class="btn danger sm" data-act="cat-del" data-id="${s.id}" data-name="${esc(s.name)}">Delete</button></span></div>`).join('') : '<p class="mu" style="margin:0">No subcategories.</p>'}</section>`).join(''); });
  RELOAD.categories();
};

/* ======================= Stock alerts ======================= */
VIEWS.stock = main => {
  main.innerHTML = `<div class="ph"><div><h2>Stock alerts</h2><p id="stsub">Colour and size options that are low or sold out.</p></div><button class="btn ghost" data-act="nav" data-to="settings">Change alert level</button></div><div class="box" id="stbox"></div>`;
  RELOAD.stock = () => fill($('#stbox'), () => api('GET', '/api/owner/low-stock'), d => { $('#stsub').textContent = `Options with ${d.threshold} or fewer in stock. Update the count after you restock.`; return !d.items.length ? empty('Everything is stocked', `<p>No option is at ${d.threshold} or below.</p>`) : table([
    { h: 'Product', c: r => `<button class="lnk" data-act="prod-edit" data-id="${esc(r.product_id)}">${esc(r.name)}</button><div class="sub">${esc(r.sku)}</div>` }, { h: 'Colour', c: r => esc(r.color) }, { h: 'Size', c: r => esc(r.size) },
    { h: 'In stock', c: r => r.stock === 0 ? badge('Sold out', 'er') : badge(r.stock + ' left', 'wn'), cls: 'r' },
    { h: 'New count', cls: 'act lowrow', c: r => `<input type="number" min="0" max="100000" id="sv${r.variant_id}" value="${r.stock}" aria-label="New stock for ${esc(r.name)} ${esc(r.color)} ${esc(r.size)}"> <button class="btn sm" data-act="stsave" data-id="${r.variant_id}">Update</button>` }], d.items, { idKey: 'variant_id', label: 'Low stock' }); });
  RELOAD.stock();
};

/* ======================= Coupons ======================= */
let COUPONS = [];
function couponStatus(c) {
  const now = Date.now();
  if (!c.is_active) return ['Inactive', '']; if (c.expires_at && new Date(c.expires_at) < now) return ['Expired', 'er'];
  if (c.starts_at && new Date(c.starts_at) > now) return ['Scheduled', 'wn']; if (c.global_usage_limit && c.usage_count >= c.global_usage_limit) return ['Used up', 'er'];
  return ['Active', 'ok'];
}
const couponText = c => c.discount_type === 'percent' ? `${c.discount_value}% off${c.maximum_discount ? ` (up to ${inr(c.maximum_discount)})` : ''}` : c.discount_type === 'fixed' ? `${inr(c.discount_value)} off` : 'Free shipping';
VIEWS.coupons = main => {
  const s = lstate('coupons', { q: '', status: '', sort: 'new', page: 1 });
  main.innerHTML = `<div class="ph"><div><h2>Coupons</h2><p>Create discount codes with expiry dates and usage limits. Customers enter them at checkout.</p></div><button class="btn" data-act="cp-new">New coupon</button></div>
    ${filterBar('coupons', [{ f: 'q', label: 'Search', ph: 'Code or name', cls: 'grow' }, { f: 'status', label: 'Status', type: 'select', opts: [['', 'All'], ['Active', 'Active'], ['Inactive', 'Inactive'], ['Scheduled', 'Scheduled'], ['Expired', 'Expired'], ['Used up', 'Used up']] },
      { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['used', 'Most used'], ['code', 'Code A to Z'], ['expiry', 'Expiring soonest']] }])}<div class="box" id="cplist"></div>`;
  RELOAD.coupons = () => fill($('#cplist'), async () => { COUPONS = await api('GET', '/api/owner/coupons'); return COUPONS; }, () => drawCoupons(true));
  RELOAD.coupons();
};
function drawCoupons(asHtml) {
  const s = LS.coupons, q = s.q.trim().toLowerCase(), per = 10;
  let L = COUPONS.filter(c => (!q || (c.code + ' ' + c.name).toLowerCase().includes(q)) && (!s.status || couponStatus(c)[0] === s.status));
  const cmp = { new: (a, b) => b.id - a.id, used: (a, b) => b.usage_count - a.usage_count, code: (a, b) => a.code.localeCompare(b.code), expiry: (a, b) => (a.expires_at || '9') < (b.expires_at || '9') ? -1 : 1 }[s.sort];
  L = L.slice().sort(cmp); const pages = Math.max(1, Math.ceil(L.length / per)); s.page = Math.min(s.page, pages);
  const html = !L.length ? empty(COUPONS.length ? 'No coupons match' : 'No coupons yet', COUPONS.length ? '<p>Try clearing the filters.</p>' : '<p>Create a coupon to offer a discount.</p>') : table([
    { h: 'Coupon', c: c => `<button class="lnk" data-act="cp-edit" data-id="${c.id}">${esc(c.code)}</button><div class="sub">${esc(c.name)}</div>` },
    { h: 'Discount', c: c => `${esc(couponText(c))}${c.minimum_order_amount ? `<div class="sub">Min order ${inr(c.minimum_order_amount)}</div>` : ''}` },
    { h: 'Used', cls: 'r nw', c: c => `${c.usage_count}${c.global_usage_limit ? ' of ' + c.global_usage_limit : ''}${c.per_customer_limit ? `<div class="sub">${c.per_customer_limit} per customer</div>` : ''}` },
    { h: 'Valid', c: c => `${c.starts_at ? fday(c.starts_at) : 'Now'} to ${c.expires_at ? fday(c.expires_at) : 'no expiry'}` }, { h: 'Status', c: c => badge(...couponStatus(c)) },
    { h: 'Actions', cls: 'act', c: c => `<button class="btn ghost sm" data-act="cp-edit" data-id="${c.id}">Edit</button> <button class="btn ghost sm" data-act="cp-hist" data-code="${esc(c.code)}">History</button> <button class="btn ghost sm" data-act="cp-tog" data-id="${c.id}" data-on="${c.is_active ? 0 : 1}">${c.is_active ? 'Disable' : 'Enable'}</button> <button class="btn danger sm" data-act="cp-del" data-id="${c.id}" data-code="${esc(c.code)}">Archive</button>` }],
    L.slice((s.page - 1) * per, s.page * per), { label: 'Coupons' }) + pager({ total: L.length, page: s.page, pages, per_page: per }, 'coupons', 'coupons');
  if (asHtml) return html; const box = $('#cplist'); if (box) box.innerHTML = html;
}
function openCoupon(id) {
  const c = id ? COUPONS.find(x => x.id === +id) : null; if (id && !c) return toast('That coupon no longer exists. Refresh the list.', true);
  const ty = c ? c.discount_type : 'percent', day = v => v ? v.slice(0, 10) : '';
  openDrawer({ title: c ? 'Edit ' + c.code : 'New coupon', guard: true, footer: '<button class="btn ghost" type="button" data-act="close">Cancel</button><button class="btn" type="submit" form="cpform">' + (c ? 'Save changes' : 'Create coupon') + '</button>', body: `<form id="cpform" data-form="coupon" data-id="${c ? c.id : ''}" novalidate>
    <div class="fg c2"><div class="f"><label for="cp-name">Name</label><input id="cp-name" maxlength="80" value="${esc(c ? c.name : '')}" placeholder="Festive 10% off" required></div>
    <div class="f"><label for="cp-code">Code</label><input id="cp-code" maxlength="20" value="${esc(c ? c.code : '')}" placeholder="FESTIVE10" ${c ? 'disabled' : ''} style="text-transform:uppercase"><div class="hint">${c ? 'The code cannot be changed. Archive it and create a new one.' : '3 to 20 letters or digits.'}</div></div>
    <div class="f"><label for="cp-type">Type</label><select id="cp-type" ${c ? 'disabled' : ''}><option value="percent" ${ty === 'percent' ? 'selected' : ''}>Percentage off</option><option value="fixed" ${ty === 'fixed' ? 'selected' : ''}>Fixed amount off</option><option value="free_shipping" ${ty === 'free_shipping' ? 'selected' : ''}>Free shipping</option></select></div>
    <div class="f" id="cp-vw"><label for="cp-val" id="cp-vl">Value</label><input id="cp-val" inputmode="decimal" value="${c ? esc(ty === 'percent' ? c.discount_value : rs(c.discount_value)) : ''}"></div>
    <div class="f"><label for="cp-min">Minimum order (â‚¹)</label><input id="cp-min" inputmode="decimal" value="${c && c.minimum_order_amount ? rs(c.minimum_order_amount) : ''}" placeholder="0 for none"></div>
    <div class="f" id="cp-mw"><label for="cp-max">Maximum discount (â‚¹)</label><input id="cp-max" inputmode="decimal" value="${c && c.maximum_discount ? rs(c.maximum_discount) : ''}" placeholder="0 for no cap"></div>
    <div class="f"><label for="cp-lim">Total uses allowed</label><input id="cp-lim" inputmode="numeric" value="${c && c.global_usage_limit ? c.global_usage_limit : ''}" placeholder="0 for unlimited">${c ? `<div class="hint">Used so far: ${c.usage_count}</div>` : ''}</div>
    <div class="f"><label for="cp-per">Uses per customer</label><input id="cp-per" inputmode="numeric" value="${c && c.per_customer_limit ? c.per_customer_limit : ''}" placeholder="0 for unlimited"></div>
    <div class="f"><label for="cp-st">Starts on</label><input id="cp-st" type="date" value="${day(c && c.starts_at)}"></div><div class="f"><label for="cp-en">Expires on</label><input id="cp-en" type="date" value="${day(c && c.expires_at)}"><div class="hint">Valid until the end of this day.</div></div></div>
    <label class="chk"><input type="checkbox" id="cp-act" ${!c || c.is_active ? 'checked' : ''}> Coupon is active</label><p class="err" id="cp-err" role="alert"></p></form>` });
  syncCouponType();
}
function syncCouponType() {
  const t = $('#cp-type'); if (!t) return;
  $('#cp-vw').hidden = t.value === 'free_shipping'; $('#cp-mw').hidden = t.value !== 'percent'; $('#cp-vl').textContent = t.value === 'percent' ? 'Percentage (1 to 100)' : 'Amount off (â‚¹)';
}
async function saveCoupon(form) {
  const id = form.dataset.id, err = $('#cp-err'), fail = m => { err.textContent = m; toast(m, true); }, g = x => $('#' + x).value.trim(); err.textContent = '';
  const ty = $('#cp-type').value, opt = (v, lbl, fn) => { if (v === '') return 0; const n = fn(v); if (n == null) throw new Error(lbl + ' is not a valid number.'); return n; };
  try {
    if (!g('cp-name')) throw new Error('Enter a coupon name.');
    let val = 0;
    if (ty === 'percent') { val = wholeNum(g('cp-val')); if (!val || val > 100) throw new Error('Enter a percentage from 1 to 100.'); }
    else if (ty === 'fixed') { val = money(g('cp-val')); if (!val) throw new Error('Enter the amount off in rupees.'); }
    const body = { name: g('cp-name'), discount_value: val, minimum_order_amount: opt(g('cp-min'), 'Minimum order', money), maximum_discount: ty === 'percent' ? opt(g('cp-max'), 'Maximum discount', money) : 0,
      global_usage_limit: opt(g('cp-lim'), 'Total uses', wholeNum), per_customer_limit: opt(g('cp-per'), 'Uses per customer', wholeNum), starts_at: $('#cp-st').value || null, expires_at: $('#cp-en').value || null, is_active: $('#cp-act').checked };
    if (body.starts_at && body.expires_at && body.expires_at < body.starts_at) throw new Error('The expiry date cannot be before the start date.');
    if (id && ty === 'free_shipping') delete body.discount_value;
    if (!id) { body.code = g('cp-code'); body.discount_type = ty; if (!/^[A-Za-z0-9]{3,20}$/.test(body.code)) throw new Error('The code needs 3 to 20 letters or digits.'); }
    await busy($('button[form=cpform]'), () => id ? api('PATCH', '/api/owner/coupons/' + id, body) : api('POST', '/api/owner/coupons', body));
    dirty = false; forceCloseDrawer(); toast(id ? 'Coupon saved' : 'Coupon created'); RELOAD.coupons && RELOAD.coupons();
  } catch (e) { fail(e.message); }
}
async function couponHistory(code) {
  openDrawer({ title: 'Uses of ' + code, body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true });
  try {
    const L = await api('GET', '/api/owner/redemptions?' + qs({ coupon: code }));
    setDrawer({ body: L.length ? table([{ h: 'Customer', c: r => `${esc(r.customer_name_snapshot)}<div class="sub">${esc(r.customer_phone_snapshot)}</div>` }, { h: 'Order', c: r => `<button class="lnk" data-act="order" data-id="${esc(r.order_id)}">${esc(r.order_id)}</button>` },
      { h: 'Discount', c: r => inr(r.discount_amount), cls: 'r nw' }, { h: 'Status', c: r => badge(r.redemption_status === 'ACTIVE' ? 'Counted' : 'Released', r.redemption_status === 'ACTIVE' ? 'ok' : ''), cls: '' }, { h: 'Date', c: r => fdt(r.redeemed_at) }], L, { label: 'Coupon uses' }) : empty('Not used yet', '<p>Orders that use this coupon are listed here.</p>') });
  } catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}

/* ======================= Offers (time-limited and combo) ======================= */
const OFF_LABEL = { ACTIVE: 'Active', SCHEDULED: 'Scheduled', PAUSED: 'Paused', EXPIRED: 'Expired' }, OFF_CLS = { ACTIVE: 'ok', SCHEDULED: 'wn', PAUSED: '', EXPIRED: 'er' };
const istInput = iso => { const p = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date(iso)).reduce((a, x) => (a[x.type] = x.value, a), {}); return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`; };
const fromIst = v => v ? v + ':00+05:30' : '';
const addDays = (v, n) => { const d = new Date(v + ':00+05:30'); d.setUTCDate(d.getUTCDate() + n); return istInput(d.toISOString()); };
const offerText = o => ({ percent: `${o.discount_value}% off`, fixed: `${inr(o.discount_value)} off`, bundle_price: `Bundle price ${inr(o.discount_value)}`, cheapest_free: `Cheapest ${o.discount_value} free` }[o.discount_type]);
const groupText = o => o.kind === 'COMBO' ? o.groups.map(g => `${g.qty} Ã— ${g.label || 'items'}`).join(' + ') : (o.scope.all ? 'Every product' : [...(o.scope.categories || []), ...((o.scope.products || []).length ? [`${o.scope.products.length} product(s)`] : [])].join(', '));
let OFFERS = [], PICK = null, OF = null;
VIEWS.offers = main => {
  const s = lstate('offers', { status: '' });
  main.innerHTML = `<div class="ph"><div><h2>Offers</h2><p>Time-limited discounts and combo deals. The server decides whether an offer is live, so an offer stops on its own the moment it ends.</p></div><button class="btn" data-act="of-new">New offer</button></div>
    ${filterBar('offers', [{ f: 'status', label: 'Status', type: 'select', opts: [['', 'All'], ...Object.entries(OFF_LABEL)] }])}<div class="box" id="oflist"></div>`;
  RELOAD.offers = () => fill($('#oflist'), async () => (OFFERS = await api('GET', '/api/owner/offers')), L => { L = L.filter(o => !s.status || o.status === s.status); return !L.length ? empty('No offers here', '<p>Create an offer such as a 3-day festival or a shirt and pant combo.</p>') : table([
    { h: 'Offer', c: o => `<button class="lnk" data-act="of-edit" data-id="${o.id}">${esc(o.name)}</button><div class="sub">${o.kind === 'COMBO' ? 'Combo' : 'Product offer'} Â· ${esc(groupText(o))}</div>` },
    { h: 'Discount', c: o => esc(offerText(o)) }, { h: 'Runs (India time)', c: o => `${fdt(o.starts_at)}<div class="sub">to ${fdt(o.ends_at)}</div>` }, { h: 'Status', c: o => badge(OFF_LABEL[o.status], OFF_CLS[o.status]) },
    { h: 'Used', cls: 'r nw', c: o => `${o.orders} order${o.orders === 1 ? '' : 's'}${o.max_uses ? `<div class="sub">${o.used_count} of ${o.max_uses} uses</div>` : ''}<div class="sub">${inr(o.discount_given)} given</div>` },
    { h: 'Actions', cls: 'act', c: o => `<button class="btn ghost sm" data-act="of-edit" data-id="${o.id}">Edit</button> ${o.status === 'PAUSED' ? `<button class="btn ghost sm" data-act="of-do" data-do="resume" data-id="${o.id}">Resume</button>` : o.status === 'ACTIVE' || o.status === 'SCHEDULED' ? `<button class="btn ghost sm" data-act="of-do" data-do="pause" data-id="${o.id}">Pause</button>` : ''} ${o.status !== 'EXPIRED' ? `<button class="btn ghost sm" data-act="of-end" data-id="${o.id}" data-name="${esc(o.name)}">End now</button>` : ''} <button class="btn ghost sm" data-act="of-usage" data-id="${o.id}" data-name="${esc(o.name)}">Usage</button> <button class="btn danger sm" data-act="of-del" data-id="${o.id}" data-name="${esc(o.name)}">Delete</button>` }], L, { label: 'Offers' }); });
  RELOAD.offers();
};
async function loadPick() {
  if (PICK) return PICK;
  const cats = await api('GET', '/api/owner/categories'); let prods = [], page = 1, r;
  do { r = await api('GET', `/api/owner/products?per_page=100&page=${page++}&sort=name`); prods = prods.concat(r.items); } while (page <= r.pages);
  return (PICK = { cats: cats.map(c => c.name), prods: prods.map(p => ({ id: p.id, name: p.name, sku: p.sku, category: p.category })) });
}
function pickerHtml(key, sel) {
  return `<div class="f"><label>Categories</label><div class="szs">${PICK.cats.map(c => `<label class="chk" style="margin:0"><input type="checkbox" data-pk="${key}" data-k="cat" value="${esc(c)}" ${sel.cats.has(c) ? 'checked' : ''}> ${esc(c)}</label>`).join('')}</div></div>
  <details class="f"><summary>Specific products <span class="mu" data-pcount="${key}">(${sel.prods.size} selected)</span></summary><input type="search" data-psearch="${key}" placeholder="Search products" style="margin:8px 0" aria-label="Search products">
  <div class="pklist" data-plist="${key}">${PICK.prods.map(p => `<label class="chk pk-item" data-t="${esc((p.name + ' ' + p.sku + ' ' + p.category).toLowerCase())}"><input type="checkbox" data-pk="${key}" data-k="prod" value="${esc(p.id)}" ${sel.prods.has(p.id) ? 'checked' : ''}> ${esc(p.name)} <span class="mu">${esc(p.sku)}</span></label>`).join('')}</div></details>`;
}
function groupHtml(g, i) {
  return `<div class="panel" data-g="${i}"><div class="inl" style="justify-content:space-between"><b>Group ${i + 1}</b>${OF.groups.length > 1 ? `<button class="btn danger sm" type="button" data-act="of-delgrp" data-i="${i}">Remove group</button>` : ''}</div>
    <div class="fg c2"><div class="f"><label for="g${i}-l">Name (shown to customers)</label><input id="g${i}-l" data-gl="${i}" maxlength="30" value="${esc(g.label)}" placeholder="Shirts"></div><div class="f"><label for="g${i}-q">How many are needed</label><input id="g${i}-q" data-gq="${i}" type="number" min="1" max="10" value="${g.qty}"></div></div>${pickerHtml('g' + i, g)}</div>`;
}
function offerForm() {
  const f = OF, combo = f.kind === 'COMBO';
  const types = combo ? [['percent', 'Percentage off the combo'], ['fixed', 'Fixed amount off the combo'], ['bundle_price', 'Special bundle price'], ['cheapest_free', 'Cheapest items free']] : [['percent', 'Percentage off'], ['fixed', 'Fixed amount off each item']];
  return `<form id="offform" data-form="offer" novalidate>
  <div class="sec"><div class="fg c2"><div class="f"><label for="of-name">Offer name</label><input id="of-name" maxlength="80" value="${esc(f.name)}" placeholder="3-Day Shirt Festival"></div>
    <div class="f"><label for="of-kind">Offer type</label><select id="of-kind" ${f.id ? 'disabled' : ''}><option value="PRODUCT" ${!combo ? 'selected' : ''}>Product offer (discount on selected items)</option><option value="COMBO" ${combo ? 'selected' : ''}>Combo offer (buy items together)</option></select></div></div>
    <div class="f"><label for="of-desc">Description shown to customers (optional)</label><input id="of-desc" maxlength="300" value="${esc(f.description)}"></div></div>
  <div class="sec"><h3>Discount</h3><div class="fg c2"><div class="f"><label for="of-type">How is the discount given?</label><select id="of-type">${types.map(t => `<option value="${t[0]}" ${t[0] === f.discount_type ? 'selected' : ''}>${t[1]}</option>`).join('')}</select></div>
    <div class="f"><label for="of-val" id="of-vl">Value</label><input id="of-val" inputmode="decimal" value="${esc(f.value)}"></div></div><div class="hint" id="of-hint"></div></div>
  <div class="sec"><h3>When it runs</h3><p class="hint" style="margin:0 0 8px">Times are India Standard Time. The server stops the offer automatically at the end time.</p><div class="fg c2"><div class="f"><label for="of-start">Starts</label><input id="of-start" type="datetime-local" value="${esc(f.starts)}"></div><div class="f"><label for="of-end">Ends</label><input id="of-end" type="datetime-local" value="${esc(f.ends)}"></div></div>
    <div class="inl"><span class="mu">Quick set end:</span><button class="btn ghost sm" type="button" data-act="of-days" data-n="1">+1 day</button><button class="btn ghost sm" type="button" data-act="of-days" data-n="3">+3 days</button><button class="btn ghost sm" type="button" data-act="of-days" data-n="7">+7 days</button></div></div>
  <div class="sec"><h3>${combo ? 'What the customer must buy' : 'Which products'}</h3>${combo ? `<p class="hint" style="margin:0 0 8px">The customer adds these items together and the discount applies automatically. When several eligible items are in the bag, the lowest-priced ones are matched first, so a bundle never discounts more than you intended.</p><div id="of-groups">${f.groups.map(groupHtml).join('')}</div><button class="btn ghost sm" type="button" data-act="of-addgrp" ${f.groups.length >= 4 ? 'disabled' : ''}>Add another group</button>`
    : `<label class="chk"><input type="checkbox" id="of-all" ${f.scope.all ? 'checked' : ''}> Every product in the store</label><div id="of-scope">${pickerHtml('scope', f.scope)}</div>`}</div>
  <div class="sec"><div class="fg c2"><div class="f"><label for="of-max">Maximum uses</label><input id="of-max" inputmode="numeric" value="${f.max_uses || ''}" placeholder="0 for unlimited"><div class="hint">${combo ? 'Each time the combo is applied counts as one use.' : 'Each order that uses the offer counts once.'}</div></div></div>
    <label class="chk"><input type="checkbox" id="of-coupon" ${f.allow_coupon ? 'checked' : ''}> Customers can also use a coupon on top of this offer</label></div>
  <p class="err" id="of-err" role="alert"></p></form>`;
}
function ofHint() {
  const t = $('#of-type').value, h = { percent: 'Whole number from 1 to 95.', fixed: 'Rupees. An item never goes below â‚¹1.', bundle_price: 'Rupees. The total price for one complete set.', cheapest_free: 'How many of the cheapest items in each set are free.' }[t];
  $('#of-vl').textContent = { percent: 'Percentage (%)', fixed: 'Amount off (â‚¹)', bundle_price: 'Bundle price (â‚¹)', cheapest_free: 'Free items per set' }[t]; $('#of-hint').textContent = h;
}
function syncOF() {  // pull the text fields into OF before any re-render
  if (!$('#offform')) return;
  OF.name = $('#of-name').value; OF.description = $('#of-desc').value; OF.discount_type = $('#of-type').value; OF.value = $('#of-val').value; OF.starts = $('#of-start').value; OF.ends = $('#of-end').value;
  OF.max_uses = $('#of-max').value; OF.allow_coupon = $('#of-coupon').checked; if ($('#of-all')) OF.scope.all = $('#of-all').checked;
  OF.groups.forEach((g, i) => { if ($('#g' + i + '-l')) { g.label = $('#g' + i + '-l').value; g.qty = +$('#g' + i + '-q').value || 1; } });
}
const blankOffer = () => { const st = istInput(new Date().toISOString()); return { id: null, name: '', description: '', kind: 'PRODUCT', discount_type: 'percent', value: '', starts: st, ends: addDays(st, 3), max_uses: 0, allow_coupon: true, scope: { all: false, cats: new Set(), prods: new Set() }, groups: [{ label: '', qty: 2, cats: new Set(), prods: new Set() }] }; };
async function openOffer(id) {
  openDrawer({ title: id ? 'Edit offer' : 'New offer', body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true, guard: true });
  try {
    await loadPick(); let f = blankOffer();
    if (id) {
      const o = await api('GET', '/api/owner/offers/' + id), mk = s => ({ cats: new Set(s.categories || []), prods: new Set(s.products || []) });
      f = { id: o.id, name: o.name, description: o.description || '', kind: o.kind, discount_type: o.discount_type, value: o.discount_type === 'percent' || o.discount_type === 'cheapest_free' ? String(o.discount_value) : rs(o.discount_value), starts: istInput(o.starts_at), ends: istInput(o.ends_at),
        max_uses: o.max_uses, allow_coupon: !!o.allow_coupon, scope: { all: !!o.scope.all, ...mk(o.scope) }, groups: o.groups.length ? o.groups.map(g => ({ label: g.label || '', qty: g.qty, ...mk(g) })) : blankOffer().groups };
    }
    OF = f; setDrawer({ body: offerForm(), footer: '<button class="btn ghost" type="button" data-act="close">Cancel</button><button class="btn" type="submit" form="offform">' + (id ? 'Save changes' : 'Create offer') + '</button>' }); ofHint();
  } catch (e) { setDrawer({ body: `<div class="stateerr"><p>${esc(e.message)}</p></div>` }); }
}
function rerenderOF() { syncOF(); setDrawer({ body: offerForm() }); ofHint(); }
async function saveOffer() {
  syncOF(); const err = $('#of-err'), fail = m => { err.textContent = m; toast(m, true); }, f = OF; err.textContent = '';
  if (f.name.trim().length < 3) return fail('Enter an offer name (at least 3 characters).');
  let v; if (f.discount_type === 'percent' || f.discount_type === 'cheapest_free') { v = wholeNum(f.value); if (!v) return fail('Enter the discount as a whole number.'); } else { v = money(f.value); if (!v) return fail('Enter the amount in rupees.'); }
  if (!f.starts || !f.ends) return fail('Choose the start and end date and time.'); if (f.ends <= f.starts) return fail('The end time must be after the start time.');
  const mx = f.max_uses === '' || f.max_uses == null ? 0 : wholeNum(f.max_uses); if (mx == null) return fail('Maximum uses must be a whole number, or empty for unlimited.');
  const spec = s => ({ products: [...s.prods], categories: [...s.cats] }), body = { name: f.name, description: f.description, kind: f.kind, discount_type: f.discount_type, discount_value: v, starts_at: fromIst(f.starts), ends_at: fromIst(f.ends), max_uses: mx, allow_coupon: f.allow_coupon };
  if (f.kind === 'PRODUCT') { body.scope = { ...spec(f.scope), all: !!f.scope.all }; if (!body.scope.all && !body.scope.products.length && !body.scope.categories.length) return fail('Choose at least one category or product, or tick every product.'); }
  else { body.groups = f.groups.map(g => ({ label: g.label, qty: g.qty, ...spec(g) })); if (body.groups.some(g => !g.products.length && !g.categories.length)) return fail('Every group needs at least one category or product.'); }
  try { await busy($('button[form=offform]'), () => f.id ? api('PATCH', '/api/owner/offers/' + f.id, body) : api('POST', '/api/owner/offers', body)); dirty = false; forceCloseDrawer(); toast(f.id ? 'Offer saved' : 'Offer created'); RELOAD.offers && RELOAD.offers(); }
  catch (e) { fail(e.message); }
}

/* ======================= Campaigns ======================= */
let CAMPS = [];
VIEWS.campaigns = main => {
  main.innerHTML = `<div class="ph"><div><h2>Campaigns</h2><p>Banners shown at the top of the storefront home page between two dates.</p></div><button class="btn" data-act="cm-new">New campaign</button></div><div class="box" id="cmlist"></div>`;
  RELOAD.campaigns = () => fill($('#cmlist'), async () => (CAMPS = await api('GET', '/api/owner/campaigns')), L => {
    const now = new Date().toISOString();
    return !L.length ? empty('No campaigns yet', '<p>Create a campaign to feature a sale or announcement on the home page.</p>') : table([
      { h: 'Campaign', c: c => `<button class="lnk" data-act="cm-edit" data-id="${c.id}">${esc(c.title)}</button>${c.discount_text ? `<div class="sub">${esc(c.discount_text)}</div>` : ''}` }, { h: 'Runs', c: c => `${fday(c.starts_at)} to ${fday(c.ends_at)}` },
      { h: 'Status', c: c => !c.is_active ? badge('Off') : c.ends_at < now ? badge('Ended', 'er') : c.starts_at > now ? badge('Scheduled', 'wn') : badge('Live', 'ok') },
      { h: 'Actions', cls: 'act', c: c => `<button class="btn ghost sm" data-act="cm-edit" data-id="${c.id}">Edit</button> <button class="btn ghost sm" data-act="cm-tog" data-id="${c.id}" data-on="${c.is_active ? 0 : 1}">${c.is_active ? 'Turn off' : 'Turn on'}</button> <button class="btn danger sm" data-act="cm-del" data-id="${c.id}" data-name="${esc(c.title)}">Delete</button>` }], L, { label: 'Campaigns' });
  });
  RELOAD.campaigns();
};
function openCampaign(id) {
  const c = id ? CAMPS.find(x => x.id === +id) : null, day = v => v ? v.slice(0, 10) : '';
  openDrawer({ title: c ? 'Edit campaign' : 'New campaign', guard: true, footer: '<button class="btn ghost" type="button" data-act="close">Cancel</button><button class="btn" type="submit" form="cmform">' + (c ? 'Save changes' : 'Create campaign') + '</button>', body: `<form id="cmform" data-form="campaign" data-id="${c ? c.id : ''}" novalidate>
    <div class="f"><label for="cm-t">Title</label><input id="cm-t" maxlength="100" value="${esc(c ? c.title : '')}" required></div><div class="f"><label for="cm-d">Text</label><textarea id="cm-d" maxlength="500" rows="3">${esc(c ? c.description : '')}</textarea></div>
    <div class="fg c2"><div class="f"><label for="cm-x">Offer text</label><input id="cm-x" maxlength="100" value="${esc(c ? c.discount_text : '')}" placeholder="Use FESTIVE10 for 10% off"></div><div class="f"><label for="cm-b">Banner image link</label><input id="cm-b" maxlength="500" value="${esc(c ? c.banner_image : '')}" placeholder="/uploads/products/â€¦ or https://â€¦"><div class="hint">Optional. Must start with / or https://</div></div>
    <div class="f"><label for="cm-s">Starts on</label><input id="cm-s" type="date" value="${day(c && c.starts_at)}" required></div><div class="f"><label for="cm-e">Ends on</label><input id="cm-e" type="date" value="${day(c && c.ends_at)}" required></div></div>
    <label class="chk"><input type="checkbox" id="cm-a" ${!c || c.is_active ? 'checked' : ''}> Show on the storefront</label><p class="err" id="cm-err" role="alert"></p></form>` });
}
async function saveCampaign(form) {
  const id = form.dataset.id, err = $('#cm-err'), g = x => $('#' + x).value.trim(); err.textContent = '';
  if (!g('cm-t')) { err.textContent = 'Enter a title.'; return; } if (!$('#cm-s').value || !$('#cm-e').value) { err.textContent = 'Choose a start and an end date.'; return; }
  if ($('#cm-e').value < $('#cm-s').value) { err.textContent = 'The end date cannot be before the start date.'; return; }
  const body = { title: g('cm-t'), description: g('cm-d'), discount_text: g('cm-x'), banner_image: g('cm-b'), starts_at: $('#cm-s').value, ends_at: $('#cm-e').value, is_active: $('#cm-a').checked };
  try { await busy($('button[form=cmform]'), () => id ? api('PATCH', '/api/owner/campaigns/' + id, body) : api('POST', '/api/owner/campaigns', body)); dirty = false; forceCloseDrawer(); toast(id ? 'Campaign saved' : 'Campaign created'); RELOAD.campaigns(); }
  catch (e) { err.textContent = e.message; toast(e.message, true); }
}

/* ======================= Reviews ======================= */
VIEWS.reviews = main => {
  const s = lstate('reviews', { q: '', status: 'PENDING', rating: '', sort: 'new', page: 1, per_page: 20 });
  main.innerHTML = `<div class="ph"><div><h2>Reviews</h2><p>Only customers with a delivered order can review. A review appears on the storefront once you approve it.</p></div></div>
    ${filterBar('reviews', [{ f: 'q', label: 'Search', ph: 'Customer, product or text', cls: 'grow' }, { f: 'status', label: 'Status', type: 'select', opts: [['', 'All'], ['PENDING', 'Waiting for you'], ['APPROVED', 'Approved'], ['REJECTED', 'Rejected']] },
      { f: 'rating', label: 'Rating', type: 'select', opts: [['', 'Any rating'], ...[5, 4, 3, 2, 1].map(n => [n, n + ' stars'])] }, { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['old', 'Oldest first'], ['high', 'Highest rating'], ['low', 'Lowest rating']] }])}<div class="box" id="rvlist"></div>`;
  RELOAD.reviews = () => fill($('#rvlist'), () => api('GET', '/api/owner/reviews?' + qs(s)), r => !r.total ? empty('No reviews here', '<p>Reviews from verified buyers show up for moderation.</p>') : r.items.map(v => `<article class="panel"><div class="ph" style="margin:0 0 6px"><div><span class="gold" aria-label="${v.rating} out of 5">${stars(v.rating)}</span> <b>${esc(v.product_name)}</b><div class="mu">${esc(v.customer_name)} Â· order ${esc(v.order_id || '')} Â· ${fdt(v.created_at)}</div></div>${badge(v.status === 'PENDING' ? 'Waiting' : v.status === 'APPROVED' ? 'Approved' : 'Rejected', v.status === 'APPROVED' ? 'ok' : v.status === 'REJECTED' ? 'er' : 'wn')}</div>
      <p style="white-space:pre-wrap;margin:0 0 10px">${esc(v.body)}</p><div class="acts" style="margin:0">${v.status !== 'APPROVED' ? `<button class="btn sm" data-act="rv-set" data-id="${v.id}" data-s="APPROVED">Approve</button>` : ''}${v.status !== 'REJECTED' ? `<button class="btn ghost sm" data-act="rv-set" data-id="${v.id}" data-s="REJECTED">Reject</button>` : ''}<button class="btn danger sm" data-act="rv-del" data-id="${v.id}">Delete</button></div></article>`).join('') + pager(r, 'reviews', 'reviews'));
  RELOAD.reviews();
};

/* ======================= Messages ======================= */
const MSG_LABEL = { NEW: 'New', READ: 'Read', REPLIED: 'Replied', CLOSED: 'Closed' }, MSG_CLS = { NEW: 'wn', READ: '', REPLIED: 'ok', CLOSED: '' };
let MCACHE = {};
VIEWS.messages = main => {
  const s = lstate('messages', { q: '', status: '', sort: 'new', page: 1, per_page: 20 });
  main.innerHTML = `<div class="ph"><div><h2>Messages</h2><p>Enquiries sent from the storefront. Reply by phone or WhatsApp, then mark them replied.</p></div></div>${filterBar('messages', [{ f: 'q', label: 'Search', ph: 'Name, contact or text', cls: 'grow' }, { f: 'status', label: 'Status', type: 'select', opts: [['', 'All'], ...Object.entries(MSG_LABEL)] }, { f: 'sort', label: 'Sort by', type: 'select', opts: [['new', 'Newest first'], ['old', 'Oldest first']] }])}<div class="box" id="mglist"></div>`;
  RELOAD.messages = () => fill($('#mglist'), () => api('GET', '/api/owner/messages?' + qs(s)), r => { MCACHE = Object.fromEntries(r.items.map(m => [m.id, m])); return !r.total ? empty('No messages', '<p>Customer enquiries appear here.</p>') : table([
    { h: 'Message', c: m => `<button class="lnk" data-act="msg-open" data-id="${m.id}">${esc(m.subject)}</button><div class="sub">${esc(m.body.length > 70 ? m.body.slice(0, 70) + 'â€¦' : m.body)}</div>` }, { h: 'From', c: m => `${esc(m.name)}<div class="sub">${esc(m.phone || m.email || '')}</div>` },
    { h: 'Received', c: m => fdt(m.created_at) }, { h: 'Status', c: m => badge(MSG_LABEL[m.status], MSG_CLS[m.status]) }], r.items, { act: 'msg-open', label: 'Messages' }) + pager(r, 'messages', 'messages'); });
  RELOAD.messages();
};
function msgHtml(m) {
  return `<div class="sec"><div class="inl" style="justify-content:space-between">${badge(MSG_LABEL[m.status], MSG_CLS[m.status])}<span class="mu">${fdt(m.created_at)}</span></div></div>
  <div class="sec"><h3>${esc(m.subject)}</h3><p style="white-space:pre-wrap;margin:0 0 12px">${esc(m.body)}</p><p style="margin:0"><b>${esc(m.name)}</b>${m.phone ? ` Â· <a href="tel:${esc(m.phone)}">${esc(m.phone)}</a> Â· <a href="https://wa.me/91${esc(m.phone)}" target="_blank" rel="noopener noreferrer">WhatsApp</a>` : ''}${m.email ? ` Â· <a href="mailto:${esc(m.email)}">${esc(m.email)}</a>` : ''}</p></div>
  <div class="sec"><h3>Your reply</h3><div class="f"><label for="mreply">Note of what you told the customer</label><textarea id="mreply" maxlength="2000" rows="3">${esc(m.owner_reply || '')}</textarea><div class="hint">Saved for your records. Send the reply by phone, WhatsApp or email.</div></div>
  <div class="acts"><button class="btn" data-act="msg-save" data-id="${m.id}" data-s="REPLIED">Save and mark replied</button><button class="btn ghost" data-act="msg-save" data-id="${m.id}" data-s="CLOSED">Close</button>${m.status !== 'NEW' ? `<button class="btn ghost" data-act="msg-save" data-id="${m.id}" data-s="NEW">Mark unread</button>` : ''}<button class="btn danger" data-act="msg-del" data-id="${m.id}">Delete</button></div></div>`;
}
async function openMessage(id) {
  const m = MCACHE[id]; if (!m) return; openDrawer({ title: 'Message from ' + m.name, body: msgHtml(m) });
  if (m.status === 'NEW') { try { Object.assign(m, await api('PATCH', '/api/owner/messages/' + id, { status: 'READ' })); setDrawer({ body: msgHtml(m) }); RELOAD.messages(); pollSummary(); } catch (e) { /* stays unread */ } }
}

/* ======================= Settings and security ======================= */
VIEWS.settings = main => {
  main.innerHTML = `<div class="ph"><div><h2>Settings and security</h2><p>Store details, shipping and business rules used across the storefront.</p></div></div><div class="box" id="setbox"></div>`;
  RELOAD.settings = () => fill($('#setbox'), () => api('GET', '/api/settings'), s => `<form data-form="settings" novalidate>
    <section class="panel"><h3>Store contact details</h3><div class="fg c2"><div class="f"><label for="s-store_name">Store name</label><input id="s-store_name" maxlength="80" placeholder="GOOD VIBES" value="${esc(s.store_name || '')}"></div><div class="f"><label for="s-phone">Phone</label><input id="s-phone" maxlength="20" value="${esc(s.phone || '')}"></div>
      <div class="f"><label for="s-whatsapp">WhatsApp number</label><input id="s-whatsapp" maxlength="15" inputmode="numeric" value="${esc(s.whatsapp || '')}" placeholder="919876543210"><div class="hint">Digits with country code, no spaces or +.</div></div><div class="f"><label for="s-email">Email</label><input id="s-email" type="email" maxlength="120" value="${esc(s.email || '')}"></div>
      <div class="f"><label for="s-address">Address</label><input id="s-address" maxlength="300" value="${esc(s.address || '')}"></div><div class="f"><label for="s-opening_hours">Opening hours</label><input id="s-opening_hours" maxlength="120" value="${esc(s.opening_hours || '')}"></div><div class="f"><label for="s-map_url">Map link</label><input id="s-map_url" maxlength="500" value="${esc(s.map_url || '')}" placeholder="https://maps.google.com/â€¦"></div></div></section>
    <section class="panel"><h3>Shipping</h3><div class="fg c2"><div class="f"><label for="s-shipping_fee">Shipping charge (â‚¹)</label><input id="s-shipping_fee" inputmode="decimal" value="${esc(rs(+s.shipping_fee || 0))}"></div><div class="f"><label for="s-free_shipping_threshold">Free shipping on orders from (â‚¹)</label><input id="s-free_shipping_threshold" inputmode="decimal" value="${esc(rs(+s.free_shipping_threshold || 0))}"><div class="hint">Orders at or above this subtotal ship free. Enter 0 to make all shipping free.</div></div></div></section>
    <section class="panel"><h3>Business rules</h3><div class="f"><label for="s-announcement">Storefront announcement</label><input id="s-announcement" maxlength="200" value="${esc(s.announcement || '')}" placeholder="Shown at the top of the home page"></div><div class="f"><label for="s-return_policy">Return policy</label><textarea id="s-return_policy" maxlength="2000" rows="3">${esc(s.return_policy || '')}</textarea></div>
      <div class="f" style="max-width:260px"><label for="s-low_stock_threshold">Low-stock alert level</label><input id="s-low_stock_threshold" inputmode="numeric" value="${esc(s.low_stock_threshold || '5')}"><div class="hint">Alert when an option has this many or fewer left.</div></div></section>
    <p class="err" id="set-err" role="alert"></p><div class="acts"><button class="btn" type="submit">Save settings</button></div></form>
    <section class="panel"><h3>Change password</h3><form data-form="pw" novalidate style="max-width:420px"><div class="f"><label for="pw-cur">Current password</label><input id="pw-cur" type="password" autocomplete="current-password"></div><div class="f"><label for="pw-new">New password</label><input id="pw-new" type="password" autocomplete="new-password"><div class="hint">At least 12 characters, mixing two kinds of characters. Do not use your login ID or the brand name. Other signed-in devices are signed out.</div></div><div class="f"><label for="pw-rep">Repeat new password</label><input id="pw-rep" type="password" autocomplete="new-password"></div><p class="err" id="pw-err" role="alert"></p><button class="btn" type="submit">Change password</button></form></section>`);
  RELOAD.settings();
};
async function saveSettings(form) {
  const err = $('#set-err'), g = x => $('#s-' + x).value.trim(); err.textContent = '';
  const fee = money(g('shipping_fee')), fr = money(g('free_shipping_threshold')), low = wholeNum(g('low_stock_threshold'));
  if (fee == null) return err.textContent = 'Enter the shipping charge in rupees, for example 99.';
  if (fr == null) return err.textContent = 'Enter the free-shipping amount in rupees, for example 1499.';
  if (low == null || low > 9999) return err.textContent = 'Low-stock level must be a whole number.';
  const body = { shipping_fee: String(fee), free_shipping_threshold: String(fr), low_stock_threshold: String(low) };
  ['store_name', 'phone', 'whatsapp', 'email', 'address', 'opening_hours', 'map_url', 'announcement', 'return_policy'].forEach(k => { body[k] = g(k); });
  try { await busy($('button[type=submit]', form), () => api('PATCH', '/api/owner/settings', body)); toast('Settings saved'); pollSummary(); } catch (e) { err.textContent = e.message; toast(e.message, true); }
}
async function savePassword(form) {
  const err = $('#pw-err'); err.textContent = ''; const cur = $('#pw-cur').value, nw = $('#pw-new').value;
  if (!cur || !nw) return err.textContent = 'Enter your current and new password.'; if (nw !== $('#pw-rep').value) return err.textContent = 'The new passwords do not match.';
  try { await busy($('button[type=submit]', form), () => api('POST', '/api/owner/change-password', { current: cur, new: nw })); form.reset(); toast('Password changed. Other devices were signed out.'); } catch (e) { err.textContent = e.message; toast(e.message, true); }
}

/* ======================= Activity log ======================= */
VIEWS.activity = main => {
  const s = lstate('activity', { page: 1, per_page: 25 });
  main.innerHTML = `<div class="ph"><div><h2>Activity log</h2><p>A record of sign-ins and changes made to orders, products, coupons and settings.</p></div></div><div class="box" id="aclist"></div>`;
  RELOAD.activity = () => fill($('#aclist'), () => api('GET', '/api/owner/audit?' + qs(s)), r => !r.total ? empty('No activity yet') : table([{ h: 'When', c: a => fdt(a.at), cls: 'nw' }, { h: 'Who', c: a => esc(a.username || 'System') }, { h: 'Action', c: a => esc(a.action.replace(/_/g, ' ')) }, { h: 'Detail', c: a => esc(a.detail || '') }], r.items, { label: 'Activity' }) + pager(r, 'activity', 'entries'));
  RELOAD.activity();
};

/* ======================= Actions ======================= */
const A = {};
const safe = fn => async (d, el, e) => { try { await fn(d, el, e); } catch (err) { if (err.status !== 401) toast(err.message, true); } };
const after = (...keys) => { keys.forEach(k => RELOAD[k] && cur === k && RELOAD[k]()); pollSummary(); };
Object.assign(A, {
  close: () => closeDrawer(), nav: d => go(d.to),
  retry: (d, el) => { const b = el.closest('.box'); b && b._retry && b._retry(); },
  page: d => { LS[d.key].page = +d.p; d.key === 'coupons' ? drawCoupons() : RELOAD[d.key](); },
  order: d => openOrder(d.id), 'order-proof': d => openOrder(d.id, true), proof: d => loadProof(d.id), customer: d => openCustomer(d.phone || d.id),
  ost: safe((d, el) => busy(el, () => changeStatus(d.id, d.to, ($('#onote') || {}).value))), qpay: safe((d, el) => quickPay(d.id, d.to, el)),
  'ful-status': safe((d, el) => changeFulfillment(d.id, d.to, el)),
  paytab: d => { LS.payments.tab = d.v; LS.payments.page = 1; route(); },
  'ret-open': d => RCACHE[d.id] && openReturn(RCACHE[d.id]), 'ret-open-id': d => openReturnById(d.id), retform: d => openReturnForm(d.id),
  cxref: safe(async d => {
    const o = current.order, r = await dialog(`<form><h2 id="dgt">Record a refund</h2><p>${esc(o.id)} was paid (${inr(o.total)}) and then cancelled. Say why it is being refunded.</p><div class="f"><label for="cxr">Reason</label><textarea id="cxr" name="reason" rows="3" minlength="5" maxlength="500" required>Order cancelled after payment was verified.</textarea></div><div class="df"><button class="btn ghost" type="button" data-dg="no">Cancel</button><button class="btn" type="submit">Continue</button></div></form>`);
    if (!r) return; const row = await api('POST', '/api/owner/returns', { order_id: o.id, kind: 'CANCELLED_ORDER', reason: r.reason });
    openReturn({ ...row, name: o.name, phone: o.phone, order_total: o.total }); toast('Refund opened. Record the payment when you have sent it.'); after('returns');
  }),
  rupd: safe(async (d, el) => {
    const to = d.to, err = $('#rerr'); err.textContent = ''; const body = { status: to, note: $('#rnote') ? $('#rnote').value : '' };
    if (to === 'RECEIVED') body.restock = !!($('#rrestock') || {}).checked;
    if (to === 'REFUNDED') {
      const amt = money($('#ramt').value); if (!amt) { err.textContent = 'Enter the refund amount in rupees.'; return; }
      Object.assign(body, { refund_amount: amt, refund_method: $('#rmeth').value, refund_ref: $('#rref').value.trim() });
      if (!(await confirmBox({ title: 'Record this refund?', body: `You are recording that <b>${inr(amt)}</b> was paid back by ${esc(body.refund_method)}. This cannot be undone.`, ok: 'Record refund', cancel: 'Not yet' }))) return;
    }
    if (to === 'REJECTED' && !(await confirmBox({ title: 'Reject this request?', body: 'The customer will not get a refund for it.', ok: 'Reject', danger: true }))) return;
    try {
      const r = await busy(el, () => api('POST', `/api/owner/returns/${d.id}/status`, body)); const row = Object.assign(current.row, r); RCACHE[row.id] = row;
      setDrawer({ body: returnHtml(row) }); toast('Return updated'); after('returns');
    } catch (e) { err.textContent = e.message; toast(e.message, true); }
  }),
  'alert-go': safe(async d => {
    await api('POST', '/api/owner/notifications/read', { id: +d.id }).catch(() => {}); pollSummary(); forceCloseDrawer();
    const m = d.ref ? [d.ref] : d.text.match(/AVN-\d{4}-\d{6}/);
    if (d.kind === 'new_order' || d.kind === 'payment_proof') m ? openOrder(m[0], d.kind === 'payment_proof') : go('orders'); else go({ low_stock: 'stock', review: 'reviews', return: 'returns', message: 'messages' }[d.kind] || 'overview');
  }),
  'oa-dismiss': (d, el) => { el.closest('.oa').remove(); trimAlerts(); }, 'alerts-open': () => openAlerts(),
  'oa-ack': safe(async (d, el) => { await api('POST', '/api/owner/notifications/read', { id: +d.nid }); el.closest('.oa').remove(); trimAlerts(); pollSummary(); }),
  'oa-view': safe(async (d, el) => { await api('POST', '/api/owner/notifications/read', { id: +d.nid }); el.closest('.oa').remove(); trimAlerts(); pollSummary(); openOrder(d.ref); }),
  'alerts-read': safe(async () => { await api('POST', '/api/owner/notifications/read', {}); await pollSummary(); openAlerts(); }),
  /* products */
  'prod-new': () => openProduct(null), 'prod-edit': d => openProduct(d.id),
  'prod-vis': safe(async d => { await api('PATCH', '/api/owner/products/' + encodeURIComponent(d.id), { is_active: d.on === '1' }); toast(d.on === '1' ? 'Product is live in the store' : 'Product hidden from the store'); RELOAD.products(); }),
  'prod-del': safe(async d => {
    if (!(await confirmBox({ title: `Delete â€œ${d.name}â€?`, body: 'It disappears from the store and from this list. If customers have already ordered it, it is archived instead so their order history stays correct. Its photos are removed.', ok: 'Delete product', danger: true }))) return;
    const r = await api('DELETE', '/api/owner/products/' + encodeURIComponent(d.id)); toast(r.archived ? 'Product archived because it has orders' : 'Product deleted'); if (current && current.kind === 'product') forceCloseDrawer(); drawerEl && forceCloseDrawer(); after('products', 'stock');
  }),
  gadd: () => $('#pf-files').click(), gdel: d => { syncMx(); F.images.splice(+d.i, 1); dirty = true; renderGal(); },
  gmove: d => { const i = +d.i, j = i + +d.d; if (j < 0 || j >= F.images.length) return; [F.images[i], F.images[j]] = [F.images[j], F.images[i]]; dirty = true; renderGal(); },
  szt: d => { syncMx(); F.sizes = F.sizes.includes(d.sz) ? F.sizes.filter(s => s !== d.sz) : [...F.sizes, d.sz]; dirty = true; renderMx(); },
  szadd: () => { const v = $('#pf-newsz').value.trim(); if (!v) return; syncMx(); const s = /^[A-Za-z]{1,4}$/.test(v) ? v.toUpperCase() : v; if (!F.sizes.includes(s)) F.sizes.push(s); $('#pf-newsz').value = ''; dirty = true; renderMx(); },
  coladd: () => { syncMx(); F.rows.push({ color: '', hex: '#777777', stocks: {} }); dirty = true; renderMx(); const n = $$('#mx [data-c=name]'); n[n.length - 1].focus(); },
  coldel: d => { syncMx(); F.rows.splice(+d.i, 1); if (!F.rows.length) F.rows.push({ color: '', hex: '#777777', stocks: {} }); dirty = true; renderMx(); },
  /* categories */
  'sub-add': safe(async d => { const n = await promptBox({ title: `Add a subcategory to ${d.name}`, label: 'Subcategory name', ok: 'Add' }); if (!n) return; await api('POST', '/api/owner/categories', { name: n, parent_id: +d.id }); toast('Subcategory added'); RELOAD.categories(); }),
  'cat-ren': safe(async d => { const n = await promptBox({ title: 'Rename', label: 'New name', value: d.name, ok: 'Rename' }); if (!n || n === d.name) return; await api('PATCH', '/api/owner/categories/' + d.id, { name: n }); toast('Renamed. Products were updated too.'); RELOAD.categories(); }),
  'cat-del': safe(async d => { if (!(await confirmBox({ title: `Delete â€œ${d.name}â€?`, body: 'Only empty categories can be deleted. Move its products first if any remain.', ok: 'Delete', danger: true }))) return; await api('DELETE', '/api/owner/categories/' + d.id); toast('Deleted'); RELOAD.categories(); }),
  stsave: safe(async (d, el) => { const v = wholeNum($('#sv' + d.id).value); if (v == null) return toast('Enter a whole number.', true); await busy(el, () => api('PATCH', '/api/owner/variants/' + d.id, { stock: v })); toast('Stock updated'); RELOAD.stock(); pollSummary(); }),
  /* coupons */
  'cp-new': () => openCoupon(null), 'cp-edit': d => openCoupon(d.id), 'cp-hist': d => couponHistory(d.code),
  'cp-tog': safe(async d => { await api('PATCH', '/api/owner/coupons/' + d.id, { is_active: d.on === '1' }); toast(d.on === '1' ? 'Coupon enabled' : 'Coupon disabled'); RELOAD.coupons(); }),
  'cp-del': safe(async d => { if (!(await confirmBox({ title: `Archive ${d.code}?`, body: 'Customers can no longer use it. Its usage history is kept.', ok: 'Archive coupon', danger: true }))) return; await api('DELETE', '/api/owner/coupons/' + d.id); toast('Coupon archived'); RELOAD.coupons(); }),
  /* offers */
  'of-new': () => openOffer(null), 'of-edit': d => openOffer(d.id),
  'of-do': safe(async d => { await api('POST', `/api/owner/offers/${d.id}/${d.do}`, {}); toast(d.do === 'pause' ? 'Offer paused. It stops applying now.' : 'Offer resumed'); RELOAD.offers(); }),
  'of-end': safe(async d => { if (!(await confirmBox({ title: `End â€œ${d.name}â€ now?`, body: 'It stops applying to every bag immediately and cannot be restarted. You can create a new offer instead.', ok: 'End offer', danger: true }))) return; await api('POST', `/api/owner/offers/${d.id}/end`, {}); toast('Offer ended'); RELOAD.offers(); }),
  'of-del': safe(async d => { if (!(await confirmBox({ title: `Delete â€œ${d.name}â€?`, body: 'If customers have already used it, it is archived so their order history stays correct. Otherwise it is removed.', ok: 'Delete offer', danger: true }))) return; const r = await api('DELETE', '/api/owner/offers/' + d.id); toast(r.archived ? 'Offer archived because it has orders' : 'Offer deleted'); RELOAD.offers(); }),
  'of-usage': safe(async d => { openDrawer({ title: 'Uses of ' + d.name, body: '<div class="load"><span class="sp"></span>Loadingâ€¦</div>', wide: true }); const L = await api('GET', `/api/owner/offers/${d.id}/usage`); setDrawer({ body: L.length ? table([{ h: 'Order', c: r => `<button class="lnk" data-act="order" data-id="${esc(r.order_id)}">${esc(r.order_id)}</button>` }, { h: 'Customer', c: r => esc(r.name) }, { h: 'Times', c: r => r.times, cls: 'r' }, { h: 'Discount', c: r => inr(r.discount), cls: 'r nw' }, { h: 'Date', c: r => fdt(r.created_at) }], L, { label: 'Offer uses' }) : empty('Not used yet', '<p>Orders that received this offer are listed here.</p>') }); }),
  'of-days': d => { syncOF(); OF.ends = addDays(OF.starts, +d.n); $('#of-end').value = OF.ends; dirty = true; },
  'of-addgrp': () => { syncOF(); if (OF.groups.length < 4) OF.groups.push({ label: '', qty: 1, cats: new Set(), prods: new Set() }); dirty = true; rerenderOF(); },
  'of-delgrp': d => { syncOF(); OF.groups.splice(+d.i, 1); dirty = true; rerenderOF(); },
  /* campaigns */
  'cm-new': () => openCampaign(null), 'cm-edit': d => openCampaign(d.id),
  'cm-tog': safe(async d => { await api('PATCH', '/api/owner/campaigns/' + d.id, { is_active: d.on === '1' }); toast(d.on === '1' ? 'Campaign is on' : 'Campaign is off'); RELOAD.campaigns(); }),
  'cm-del': safe(async d => { if (!(await confirmBox({ title: `Delete â€œ${d.name}â€?`, body: 'It disappears from the storefront and cannot be restored.', ok: 'Delete campaign', danger: true }))) return; await api('DELETE', '/api/owner/campaigns/' + d.id); toast('Campaign deleted'); RELOAD.campaigns(); }),
  /* reviews, messages */
  'rv-set': safe(async d => { await api('PATCH', '/api/owner/reviews/' + d.id, { status: d.s }); toast(d.s === 'APPROVED' ? 'Review approved and public' : 'Review rejected'); after('reviews'); }),
  'rv-del': safe(async d => { if (!(await confirmBox({ title: 'Delete this review?', body: 'It is removed permanently.', ok: 'Delete review', danger: true }))) return; await api('DELETE', '/api/owner/reviews/' + d.id); toast('Review deleted'); after('reviews'); }),
  'msg-open': d => openMessage(d.id),
  'msg-save': safe(async (d, el) => { const body = { status: d.s }; if ($('#mreply')) body.owner_reply = $('#mreply').value; const m = await busy(el, () => api('PATCH', '/api/owner/messages/' + d.id, body)); MCACHE[d.id] = m; setDrawer({ body: msgHtml(m) }); toast('Message marked ' + MSG_LABEL[d.s].toLowerCase()); after('messages'); }),
  'msg-del': safe(async d => { if (!(await confirmBox({ title: 'Delete this message?', body: 'It is removed permanently.', ok: 'Delete message', danger: true }))) return; await api('DELETE', '/api/owner/messages/' + d.id); forceCloseDrawer(); toast('Message deleted'); after('messages'); })
});
document.addEventListener('click', e => {
  const el = e.target.closest('[data-act]'); if (!el || !A[el.dataset.act]) return;
  if (el.tagName === 'TR' && e.target.closest('a,button,input,select,textarea')) return;
  A[el.dataset.act](el.dataset, el, e);
});
document.addEventListener('submit', async e => {
  const f = e.target.closest('[data-form]'); if (!f) return; e.preventDefault();
  const k = f.dataset.form;
  try {
    if (k === 'product') await saveProduct(f); else if (k === 'coupon') await saveCoupon(f); else if (k === 'campaign') await saveCampaign(f); else if (k === 'settings') await saveSettings(f); else if (k === 'pw') await savePassword(f);
    else if (k === 'offer') await saveOffer(); else if (k === 'fulfillment') {
      const body = {
        expected_delivery_date: $('#ful-date').value || null,
        delivery_note: $('#ful-note').value,
        courier_tracking_number: $('#ful-number').value
      };
      await busy($('button[type=submit]', f), () => api('POST', `/api/owner/orders/${encodeURIComponent(f.dataset.id)}/fulfillment`, body));
      toast('Delivery details saved'); pollSummary(); RELOAD[cur] && RELOAD[cur]();
      if (drawerEl && current && current.id === f.dataset.id) await renderOrder(f.dataset.id);
    }
    else if (k === 'catnew') { const n = $('#cn-name').value.trim(); await busy($('button', f), () => api('POST', '/api/owner/categories', { name: n })); f.reset(); toast('Category added'); RELOAD.categories(); }
    else if (k === 'retnew') {
      const items = $$('select[data-item]', f).map(s => ({ item_id: +s.dataset.item, qty: +s.value })).filter(x => x.qty > 0), err = $('#rnerr'); err.textContent = '';
      if (!items.length) { err.textContent = 'Choose how many of at least one item are being returned.'; return; }
      await busy($('button[type=submit]', f), () => api('POST', '/api/owner/returns', { order_id: f.dataset.id, kind: 'RETURN', items, reason: $('#rreason').value }));
      dirty = false; toast('Return logged. Find it under Returns and refunds.'); after('returns'); openOrder(f.dataset.id);
    }
  } catch (err) { if (err.status !== 401) { const x = $('#rnerr'); if (k === 'retnew' && x) x.textContent = err.message; toast(err.message, true); } }
});
let deb;
const isText = t => t.tagName === 'INPUT' && (t.type === 'search' || t.type === 'text');
function onFilter(el) { const [k, f] = el.dataset.f.split(':'); LS[k][f] = el.value; LS[k].page = 1; k === 'coupons' ? drawCoupons() : RELOAD[k](); }
document.addEventListener('input', e => {
  const t = e.target;
  if (t.dataset.f && isText(t)) { clearTimeout(deb); deb = setTimeout(() => onFilter(t), 300); }
  else if (t.id === 'pf-mrp' || t.id === 'pf-disc' || t.id === 'pf-price') onPriceInput(t.id);
  else if (t.dataset.psearch) { const q = t.value.trim().toLowerCase(); $$(`[data-plist="${t.dataset.psearch}"] .pk-item`).forEach(el => { el.hidden = !!q && !el.dataset.t.includes(q); }); }
  else if (t.dataset.c === 'name') { const h = COLHEX[t.value.trim()]; if (h) $('[data-c=hex]', t.closest('tr')).value = h; }
});
document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.f && !isText(t)) onFilter(t);
  else if (t.id === 'pf-cat') { F.category = t.value; $('#pf-sub').innerHTML = subOpts(t.value, ''); }
  else if (t.id === 'cp-type') syncCouponType();
  else if (t.dataset.pk) { const key = t.dataset.pk, sel = key === 'scope' ? OF.scope : OF.groups[+key.slice(1)], set = t.dataset.k === 'cat' ? sel.cats : sel.prods; t.checked ? set.add(t.value) : set.delete(t.value); dirty = true; const c = $(`[data-pcount="${key}"]`); if (c) c.textContent = `(${sel.prods.size} selected)`; }
  else if (t.id === 'of-type') ofHint(); else if (t.id === 'of-kind') { syncOF(); OF.kind = t.value; OF.discount_type = 'percent'; rerenderOF(); }
  else if (t.id === 'of-all') { OF.scope.all = t.checked; }
  else if (t.id === 'pf-files') { addImages([...t.files]); t.value = ''; }
});

/* ======================= Start ======================= */
async function init() {
  let me; try { me = await api('GET', '/api/owner/me'); } catch (e) { $('#main').innerHTML = `<div class="stateerr"><p>${esc(e.message)}</p></div>`; return; }
  if (me.must_change) { location.replace('/owner-login'); return; }
  $('#who').textContent = me.username; buildNav();
  $('#menu').addEventListener('click', () => $('#app').classList.contains('open') ? closeSide() : openSide());
  $('#scrim').addEventListener('click', closeSide); $('#bell').addEventListener('click', openAlerts);
  $('#logout').addEventListener('click', async () => { try { await api('POST', '/api/owner/logout'); } catch (e) { /* leave anyway */ } location.replace('/owner-login'); });
  window.addEventListener('hashchange', route);
  window.addEventListener('pageshow', ev => { if (ev.persisted) api('GET', '/api/owner/me').catch(() => {}); });
  try { const l = await api('GET', '/api/owner/notifications'); l.forEach(n => SEEN.add(n.id)); lastAlert = l.length ? Math.max(...l.map(n => n.id)) : 0; } catch (e) { /* badges still work */ }
  renderSoundBtn(); $('#snd').addEventListener('click', onSoundBtn);
  document.addEventListener('pointerdown', async () => { if (SND.wants && !SND.muted && !SND.ctx) { await unlockSound(); renderSoundBtn(); } }, { once: true });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) pollAlerts(); });
  await pollSummary(); route(); setInterval(pollAlerts, 8000);
}
init();
})();
