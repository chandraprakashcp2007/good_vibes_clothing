/* GOOD VIBES API layer. Loaded after the storefront script. The server is the source of truth
   for products, stock, coupons, orders, tracking, owner login and owner management. */
const J = async (m, u, b) => {
  let r;
  try { r = await fetch(u, { method: m, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'good-vibes' }, body: b ? JSON.stringify(b) : undefined }); }
  catch (e) { throw Object.assign(new Error('Could not reach the store. Check your connection and try again.'), { status: 0 }); }
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw Object.assign(new Error(d.error || 'Request failed'), { status: r.status });
  return d;
};
let SV = { d: 0, ship: null, err: '' }, CAMPS = [], ANN = '', placing = false, RVA = [], OFFERS = [], OFFSET = 0, Q = null, ofSig = '';
const mapProd = a => {
  const d = a.details || {}, stock = {};
  a.variants.forEach(v => stock[v.color + '|' + v.size] = v.stock);
  return { id: a.id, sku: a.sku, name: a.name, cat: a.category, kind: KS[a.category] || 'acc', price: a.price, mrp: a.mrp,
    disc: d.disc != null ? d.disc : Math.round((a.mrp - a.price) * 100 / a.mrp), sizes: d.sizes || [],
    cols: (d.cols || []).map(n => (d.swatches && d.swatches[n]) ? [n, d.swatches[n]] : COL.find(c => c[0] == n) || [n, '#777777']), stock, fabric: d.fabric || '', fit: d.fit || '',
    care: d.care || '', pop: d.pop || 0, isNew: !!d.isNew, feat: !!d.feat, offer: a.offer || null, combos: a.combos || [], demo: !!a.is_sample, desc: d.description || '', images: d.images || [] };
};
const applySet = s => { ST.ship = +s.shipping_fee || 0; ST.free = +s.free_shipping_threshold || 0; ST.wa = s.whatsapp || ''; ST.ph = s.phone || ''; ST.em = s.email || ''; ST.ad = s.address || ''; ST.ret = s.return_policy || ''; ANN = s.announcement || ''; };
async function refresh() {
  const [p, s, c, rv, of] = await Promise.all([J('GET', '/api/products'), J('GET', '/api/settings'), J('GET', '/api/campaigns'), J('GET', '/api/reviews').catch(() => []), J('GET', '/api/offers').catch(() => ({ now: null, offers: [] }))]);
  OFFERS = of.offers; if (of.now) OFFSET = Date.parse(of.now) - Date.now(); ofSig = JSON.stringify(OFFERS.map(x => [x.id, x.ends_at]));
  P.splice(0, P.length, ...p.map(mapProd)); applySet(s); CAMPS = c; RVA = rv;
  Object.keys(IM).forEach(k => delete IM[k]); P.forEach(x => { if (x.images.length) IM[x.sku] = x.images; });
  const names = [...new Set(P.map(x => x.cat))]; CATS.splice(0, CATS.length, ...names.map(n => [n, KS[n] || 'acc', P.filter(x => x.cat == n).length, 0, []]));
  if (cat != 'All' && !names.includes(cat) && !['Shirts', 'Polos', 'Trousers', 'Occasionwear'].includes(cat)) cat = 'All';
  cart = cart.filter(i => P.some(x => x.id == i.id)); sv(); draw(); home();
}
const cartItems = () => cart.map(i => ({ product_id: i.id, color: i.c, size: i.s, qty: i.q }));

calc = function () {
  const sub = cart.reduce((x, i) => { const p = P.find(y => y.id == i.id); return x + (p ? p.price * i.q : 0); }, 0);
  const mrp = cart.reduce((x, i) => { const p = P.find(y => y.id == i.id); return x + (p ? p.mrp * i.q : 0); }, 0);
  if (Q && cart.length) { const dis = Q.offer_discount + Q.discount; return { sub: Q.subtotal, mrp, dis, ship: Q.shipping, err: coupon ? (Q.coupon_error || '') : '', total: Q.total, save: mrp - Q.subtotal + dis, odis: Q.offer_discount, offers: Q.offers, hints: Q.hints }; }
  const ok = coupon && !SV.err, d = ok ? SV.d : 0, ship = ok && SV.ship != null ? SV.ship : (sub && sub < ST.free ? ST.ship : 0);
  return { sub, mrp, dis: d, ship, err: coupon ? SV.err : '', total: Math.max(0, sub - d + ship), save: mrp - sub + d, odis: 0, offers: [], hints: [] };
};
async function syncCoupon() {  // the server prices the bag: offers, combos, coupon, shipping. The browser never decides a total.
  SV = { d: 0, ship: null, err: '' }; Q = null; if (!cart.length) return;
  try { Q = await J('POST', '/api/quote', { items: cartItems(), coupon: coupon || null, phone: (co.A && co.A.mo) || '' }); SV = { d: Q.discount, ship: Q.shipping, err: Q.coupon_error || '' }; }
  catch (e) { SV = { d: 0, ship: null, err: coupon ? e.message : '' }; }
}
const _bag = bagUI;
bagUI = async function () { await syncCoupon(); _bag(); bagOffers(); };
function bagOffers() {
  const c = Q, cp = $('#cp'); if (!c || !cp) return;
  const rows = (c.offers || []).map(o => `<div class='row' style='color:var(--g2)'><span>Offer: ${esc(o.name)}${o.times > 1 ? ' × ' + o.times : ''}</span><b>−${inr(o.discount)}</b></div>`).join('');
  const hints = (c.hints || []).map(x => `<p class='mu' style='margin:4px 0'>💡 ${esc(x.message)}</p>`).join('');
  if (rows || hints) cp.closest('div').insertAdjacentHTML('beforebegin', `<div id='x-boffers' style='margin:10px 0;padding:10px 12px;border:1px solid #c6a56a55;border-radius:12px'>${rows}${hints}</div>`);
}
revH = p => { const a = RVA.filter(r => r.sku == p.sku); return `<h3 style='margin-top:18px'>Reviews</h3>${a.length ? a.map(r => `<div class='tbl'><span class='pr'>${stars(r.rating)}</span> <b>${esc(r.name)}</b><br>${esc(r.body)}</div>`).join('') : `<p class='mu'>No reviews yet. Customers can review an item once their order is delivered.</p>`}`; };
const _home = home;
home = function () {
  _home();
  const el = $('#home'); if (!el) return;
  const camps = CAMPS.map(c => `<section class='iv in' style='padding:5vh 6vw;margin:3vh 2vw'>${c.banner_image ? `<img src='${esc(c.banner_image)}' alt='' style='width:100%;border-radius:24px;margin-bottom:14px'>` : ''}<h2 style='font-size:clamp(26px,4vw,48px);margin:0 0 8px'>${esc(c.title)}</h2><p>${esc(c.description || '')}</p>${c.discount_text ? `<b>${esc(c.discount_text)}</b>` : ''}</section>`).join('');
  el.insertAdjacentHTML('afterbegin', offersSection() + (ANN ? `<div style='text-align:center;padding:10px;background:#c6a56a22;color:var(--g2)'>${esc(ANN)}</div>` : '') + camps);
};


/* ---------- offers on the storefront: values come from the server; this code only presents them ---------- */
const REDUCED = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
const fmtCount = (v, fmt, label) => fmt === 'pct' ? Math.round(v) + '% OFF' : fmt === 'inr' ? inr(Math.round(v)) + (label ? ' ' + label : '') : label;
function animateOffers() {
  document.querySelectorAll('[data-count]:not([data-done])').forEach(el => {
    el.dataset.done = 1; const t = +el.dataset.count, fmt = el.dataset.fmt, label = el.dataset.label !== undefined ? el.dataset.label : (fmt === 'inr' ? 'OFF' : '');
    if (REDUCED.matches || !isFinite(t) || fmt === 'text') { el.textContent = fmtCount(t, fmt, label); return; }
    const t0 = performance.now(), dur = 900;
    const step = now => { const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = fmtCount(t * e, fmt, label); if (k < 1 && el.isConnected) requestAnimationFrame(step); else el.textContent = fmtCount(t, fmt, label); };
    requestAnimationFrame(step);
  });
}
let ofExpiring = false;
function tickOffers() {
  const nowMs = Date.now() + OFFSET;
  document.querySelectorAll('.ofc[data-ends]').forEach(el => {
    const ms = Date.parse(el.dataset.ends) - nowMs;
    if (ms <= 0) { el.textContent = 'Offer ended'; el.classList.add('done'); if (!ofExpiring) { ofExpiring = true; refresh().finally(() => { ofExpiring = false; }); } return; }
    const s = Math.floor(ms / 1000), d = Math.floor(s / 86400), p2 = n => String(n).padStart(2, '0');
    el.textContent = 'Ends in ' + (d ? d + 'd ' : '') + p2(Math.floor(s % 86400 / 3600)) + ':' + p2(Math.floor(s % 3600 / 60)) + ':' + p2(s % 60);
  });
}
async function syncOffers() {  // pick up owner changes (pause, end, new offers) without a reload
  try { const of = await J('GET', '/api/offers'); if (of.now) OFFSET = Date.parse(of.now) - Date.now(); const sig = JSON.stringify(of.offers.map(x => [x.id, x.ends_at])); if (sig !== ofSig) await refresh(); } catch (e) { /* try again next time */ }
}
function offersSection() {
  if (!OFFERS.length) return '';
  const nm = id => { const p = P.find(x => x.id == id); return p ? `<button class='ghost ofchip' onclick="pdp('${esc(p.id)}')">${esc(p.name)}</button>` : ''; };
  return `<section class='ofsec' aria-label='Current offers'>${OFFERS.map(o => {
    const b = o.badge, badge = `<span class='ofb big' data-count='${b.n === null ? '' : b.n}' data-fmt='${b.fmt}' data-label='${esc(b.label)}' aria-label='${esc(b.fmt === 'pct' ? b.n + '% OFF' : b.fmt === 'inr' ? inr(b.n) + ' ' + b.label : b.label)}'>${esc(b.fmt === 'pct' ? b.n + '% OFF' : b.fmt === 'inr' ? inr(b.n) + ' ' + b.label : b.label)}</span>`;
    const who = o.kind === 'COMBO' ? o.groups.map(g => `<div class='ofg'><b>${g.qty} × ${esc(g.label)}</b> ${g.eligible.map(nm).join('')}${g.eligible_total > g.eligible.length ? `<span class='mu'> +${g.eligible_total - g.eligible.length} more</span>` : ''}</div>`).join('')
      : `<div class='ofg'>${o.storewide ? '<b>Every product</b>' : o.eligible.map(nm).join('')}${o.eligible_total > o.eligible.length && !o.storewide ? `<span class='mu'> +${o.eligible_total - o.eligible.length} more</span>` : ''}</div>`;
    return `<article class='ofcard'><div class='ofhead'>${badge}<div class='ofc' data-ends='${esc(o.ends_at)}' data-name='${esc(o.name)}'></div></div><h3>${esc(o.name)}</h3>${o.description ? `<p>${esc(o.description)}</p>` : ''}<p class='mu'>${esc(o.explain)}${o.allow_coupon ? '' : ' Cannot be combined with coupons.'}</p>${who}</article>`;
  }).join('')}</section>`;
}
document.head.insertAdjacentHTML('beforeend', `<style>
.ofsec{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));padding:3vh 4vw}
.ofcard{border:1px solid #c6a56a66;border-radius:22px;padding:22px;background:linear-gradient(160deg,#1a160d,#0c0b09)}
.ofcard h3{margin:10px 0 6px;font-size:26px}.ofhead{display:flex;gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.ofb{display:inline-block;padding:3px 10px;border-radius:99px;background:linear-gradient(135deg,#e0c58a,#b8914f);color:#0b0b0b;font-weight:700;font-size:12px;letter-spacing:.03em;margin-left:8px;font-variant-numeric:tabular-nums;animation:ofglow 2.8s ease-in-out infinite}
.ofb.big{font-size:clamp(22px,4vw,34px);padding:6px 18px;margin:0}
@keyframes ofglow{0%,100%{box-shadow:0 0 0 0 #c6a56a00}50%{box-shadow:0 0 18px 2px #c6a56a66}}
.ofc{font-size:12px;color:var(--g2);font-variant-numeric:tabular-nums;margin-top:3px}.ofc.done{color:#9a968c}
.ofp{display:flex;align-items:center;flex-wrap:wrap;gap:4px}.ofchip{padding:6px 12px;margin:3px 4px 3px 0;font-size:13px}.ofg{margin-top:10px}
.ofcombo{color:var(--g2);font-size:13px}
@media (prefers-reduced-motion:reduce){.ofb{animation:none}}
</style>`);
const _draw2 = draw; draw = function () { _draw2(); animateOffers(); tickOffers(); };
const _pdp2 = pdp; pdp = function (...x) { _pdp2(...x); animateOffers(); tickOffers(); };
const _home2 = home; home = function () { _home2(); animateOffers(); tickOffers(); };
setInterval(tickOffers, 1000); setInterval(syncOffers, 30000);

const b64 = f => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1]); r.onerror = rej; r.readAsDataURL(f); });
const MY_ORDERS_KEY = 'good-vibes_my_order_tokens_v1';
function saveMyOrderToken(trackingUrl) {
  const url = new URL(trackingUrl, location.origin);
  if (url.origin !== location.origin || url.pathname !== '/track') throw new Error('Invalid tracking link.');
  const token = url.searchParams.get('token') || '';
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) throw new Error('Invalid tracking token.');
  const raw = localStorage.getItem(MY_ORDERS_KEY);
  const saved = raw === null ? [] : JSON.parse(raw);
  if (!Array.isArray(saved)) throw new Error('Saved order history is unreadable.');
  const tokens = [token, ...saved.filter(value => typeof value === 'string' && /^[A-Za-z0-9_-]{43}$/.test(value) && value !== token)];
  localStorage.setItem(MY_ORDERS_KEY, JSON.stringify(tokens));
}
place = async function () {
  if (placing) return;
  const f = $('#sc').files[0], ut = $('#ut').value.trim(), er = m => { $('#er').textContent = m; };
  if (!$('#ak').checked) return er('Confirm that you checked the payee details.');
  if (!ut && !f) return er('Add the UPI reference or a screenshot.');
  if (f && (!/^image\/(jpeg|png|webp)$/.test(f.type) || f.size > 3e6)) return er('Screenshot must be a JPG, PNG or WebP under 3 MB.');
  if (ut && !/^[A-Za-z0-9]{8,24}$/.test(ut)) return er('UPI reference should be 8 to 24 letters or digits.');
  const A = co.A, btn = $('button[onclick="place()"]');
  placing = true; if (btn) btn.disabled = true; er('Placing your order…');
  co.key = co.key || 'k' + Date.now() + Math.random().toString(36).slice(2);
  try {
    const o = await J('POST', '/api/orders', { items: cartItems(), customer: { name: A.nm, phone: A.mo, email: A.em },
      address: { line1: A.l1, area: A.ar, city: A.city, state: A.state, pin: A.pin, instructions: A.ins, type: A.type }, coupon: coupon || null, payment_ref: ut, idempotency_key: co.key, expected_total: Q ? Q.total : undefined });
    let historySaved = true;
    try { saveMyOrderToken(o.tracking_url); }
    catch (e) { historySaved = false; console.error('Could not save this order to browser history.', e); }
    let proof = '';
    if (f) { try { await J('POST', '/api/orders/' + o.id + '/proof', { phone: A.mo, filename: f.name, data: await b64(f) }); proof = 'Your screenshot was received.'; } catch (e) { proof = 'Your screenshot could not be saved (' + e.message + '). Send it to the store.'; } }
    cart = []; coupon = null; SV = { d: 0, ship: null, err: '' }; co = {}; sv();
    modal(`<h2>Order received</h2><p>Your order number is <b class='pr'>${esc(o.id)}</b>. Total ${inr(o.total)}.</p><div class='note'>Payment is <b>pending</b>. It is marked paid only after the owner checks it against their UPI account. ${esc(proof)}</div>${historySaved ? `<p>Saved to <a href='/my-orders'>My Orders</a> on this browser.</p>` : `<p class='er'>This order was placed, but this browser could not save its history. Keep the private tracking link below.</p>`}<p>Use your private tracking link to follow GOOD VIBES updates:</p><a class='btn' href='${esc(o.tracking_url)}' target='_blank' rel='noopener noreferrer'>Track your order</a> <button class='ghost' onclick='closeLayer()'>Done</button>`);
    refresh().catch(() => {});
  } catch (e) { er(e.message); if (e.status == 409 || e.status == 400) refresh().catch(() => {}); }
  finally { placing = false; if (btn) btn.disabled = false; }
};
doTrack = async function () {
  try {
    const raw = $('#ti').value.trim();
    let token = raw;
    try { token = new URL(raw, location.origin).searchParams.get('token') || raw; } catch (e) {}
    if (!/^[A-Za-z0-9_-]{43}$/.test(token)) throw new Error('Paste the private tracking link from your order confirmation.');
    location.href = '/track?token=' + encodeURIComponent(token);
  } catch (e) { $('#tr').innerHTML = `<p class='er'>${esc(e.message)}</p>`; }
};

/* ---------- Owner entry: the owner area is its own protected dashboard ---------- */
ownerUI = function () { location.href = '/owner/dashboard'; };

/* ---------- Customer actions on a delivered order: review, return, message ---------- */
const selH = (id, opts) => `<select id='${id}'>${opts}</select>`;
function reviewForm(o, mo) {
  $('#x-tx').innerHTML = `<h3 style='margin-top:18px'>Review an item</h3>${selH('x-rvp', o.items.map(i => `<option value='${esc(i.product_id)}'>${esc(i.name)} (${esc(i.size)}, ${esc(i.color)})</option>`).join(''))}<div style='height:8px'></div>${selH('x-rvr', [5, 4, 3, 2, 1].map(n => `<option value='${n}'>${n} star${n > 1 ? 's' : ''}</option>`).join(''))}<div style='height:8px'></div><textarea id='x-rvt' rows='3' maxlength='1000' placeholder='What did you think? (at least 5 characters)'></textarea><p class='er' id='x-rve'></p><button class='btn' id='x-rvs'>Send review</button>`;
  $('#x-rvs').onclick = async () => { try { const r = await J('POST', '/api/reviews', { order_id: o.id, phone: mo, product_id: $('#x-rvp').value, rating: +$('#x-rvr').value, body: $('#x-rvt').value }); $('#x-tx').innerHTML = `<p class='ok'>${esc(r.note)}</p>`; } catch (e) { $('#x-rve').textContent = e.message; } };
}
function returnForm(o, mo) {
  $('#x-tx').innerHTML = `<h3 style='margin-top:18px'>Request a return</h3><p class='mu'>Choose how many of each item you want to return.</p>${o.items.map(i => `<div class='row'><span>${esc(i.name)} <span class='mu'>(${esc(i.size)}, ${esc(i.color)})</span></span><select data-ri='${i.id}' style='width:80px'>${Array.from({ length: i.qty + 1 }, (_, n) => `<option>${n}</option>`).join('')}</select></div>`).join('')}<textarea id='x-rtr' rows='3' maxlength='500' placeholder='Tell us why (at least 5 characters)'></textarea><p class='er' id='x-rte'></p><button class='btn' id='x-rts'>Send request</button>`;
  $('#x-rts').onclick = async () => {
    const items = [...document.querySelectorAll('[data-ri]')].map(s => ({ item_id: +s.dataset.ri, qty: +s.value })).filter(x => x.qty > 0);
    if (!items.length) { $('#x-rte').textContent = 'Choose at least one item.'; return; }
    try { await J('POST', '/api/returns', { order_id: o.id, phone: mo, items, reason: $('#x-rtr').value }); $('#x-tx').innerHTML = `<p class='ok'>Your return request was sent. The store will contact you.</p>`; } catch (e) { $('#x-rte').textContent = e.message; }
  };
}
function messageUI() {
  modal(`<div class='row'><h2 style='margin:0'>Message the store</h2><button class='ghost' onclick='closeLayer()'>Close</button></div><input id='x-mn' placeholder='Your name' maxlength='60' autocomplete='name'><div style='height:8px'></div><input id='x-mp' placeholder='Mobile number' inputmode='numeric' maxlength='10' autocomplete='tel'><div style='height:8px'></div><input id='x-me' placeholder='Email (optional)' maxlength='120' autocomplete='email'><div style='height:8px'></div><input id='x-ms' placeholder='Subject' maxlength='100'><div style='height:8px'></div><textarea id='x-mb' rows='4' maxlength='2000' placeholder='Your message'></textarea><p class='er' id='x-mer'></p><button class='btn' id='x-msd'>Send message</button>`);
  $('#x-msd').onclick = async () => { try { await J('POST', '/api/messages', { name: $('#x-mn').value, phone: $('#x-mp').value.trim(), email: $('#x-me').value.trim(), subject: $('#x-ms').value, body: $('#x-mb').value }); modal(`<h2>Message sent</h2><p>Thank you. The store will reply on the number or email you gave.</p><button class='btn' onclick='closeLayer()'>Done</button>`); } catch (e) { $('#x-mer').textContent = e.message; } };
}
(() => { const f = document.querySelector('#finale .iv'); if (f) f.insertAdjacentHTML('beforeend', ` <button class='ghost' id='x-msgb'>Message us</button>`); const b = document.getElementById('x-msgb'); if (b) b.onclick = messageUI; })();

if ($('#grid')) $('#grid').innerHTML = `<p class='mu'>Loading the collection…</p>`;
(() => {
  const ownerLink = document.querySelector('nav [onclick="ownerUI()"]');
  if (ownerLink && !document.querySelector('[data-my-orders-nav]'))
    ownerLink.insertAdjacentHTML('beforebegin', `<button class="l" data-my-orders-nav type="button" onclick="location.href='/my-orders'">My Orders</button>`);
  document.head.insertAdjacentHTML('beforeend', `<style>
    @media(max-width:620px){nav{gap:6px;padding:8px 10px}nav img{height:32px}nav button.l{font-size:11px;padding:5px 1px;white-space:nowrap}}
  </style>`);
})();
refresh().catch(e => { if ($('#grid')) $('#grid').innerHTML = `<p class='er'>${esc(e.message)}</p>`; });
