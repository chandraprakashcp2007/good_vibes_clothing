'use strict';
(() => {
  const $ = s => document.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const STATUS = {
    ORDER_PLACED: 'Order placed', ACCEPTED: 'Accepted by GOOD VIBES', PROCESSING: 'Preparing your order',
    PACKED: 'Packed', SHIPPED: 'Shipped', OUT_FOR_DELIVERY: 'Out for delivery',
    DELIVERED: 'Delivered', REJECTED: 'Order rejected', CANCELLED: 'Order cancelled'
  };
  const STEPS = ['ORDER_PLACED','ACCEPTED','PROCESSING','PACKED','SHIPPED','OUT_FOR_DELIVERY','DELIVERED'];
  const token = new URLSearchParams(location.search).get('token') || '';
  let latestId = 0, data = null, busy = false, firstLoad = true;
  const fmtDate = value => value ? new Date(value).toLocaleDateString('en-IN', {dateStyle:'long', timeZone:'Asia/Kolkata'}) : '';
  const fmtDateTime = value => value ? new Date(value).toLocaleString('en-IN', {dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'}) : '';
  const dayCount = iso => {
    if (!iso) return null;
    const parts = new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
    const today = Object.fromEntries(parts.map(x => [x.type,x.value]));
    const a = Date.UTC(+today.year,+today.month-1,+today.day);
    const [y,m,d] = iso.split('-').map(Number);
    return Math.round((Date.UTC(y,m-1,d)-a)/86400000);
  };
  const setLive = (text, offline = false) => {
    const el = $('#live');
    el.classList.toggle('offline', offline);
    el.lastChild.textContent = ' ' + text;
  };
  const showError = text => {
    $('#error').hidden = false;
    $('#error').textContent = text;
  };
  function timeline(o) {
    const rank = STEPS.indexOf(o.fulfillment_status);
    const recorded = new Set((o.history || []).map(x => x.status));
    return STEPS.map((s, i) => {
      const active = s === o.fulfillment_status;
      const done = rank >= 0 ? i < rank || active && s === 'DELIVERED' : recorded.has(s);
      const cls = active && s !== 'DELIVERED' ? 'active' : done ? 'done' : '';
      const h = (o.history || []).find(x => x.status === s);
      return `<li class="step ${cls}"><span class="dot" aria-hidden="true">${done ? '✓' : i + 1}</span><div class="step-title">${STATUS[s]}</div>${h ? `<div class="step-time">${fmtDateTime(h.at)}</div>` : ''}</li>`;
    }).join('');
  }
  function etaHtml(o) {
    if (!o.expected_delivery_date) return `<div class="eta"><div><div class="eta-label">Estimated delivery</div><div class="eta-date">Being estimated</div></div><div class="eta-days">GOOD VIBES will update this as soon as a date is available.</div></div>`;
    const days = dayCount(o.expected_delivery_date);
    let remaining = 'Delivery date updated by GOOD VIBES';
    if (days === 0) remaining = '<strong>Due today</strong>';
    else if (days > 0) remaining = `<strong>${days} day${days === 1 ? '' : 's'} remaining</strong>`;
    else remaining = `<strong>${Math.abs(days)} day${days === -1 ? '' : 's'} overdue</strong>`;
    return `<div class="eta"><div><div class="eta-label">Expected delivery</div><div class="eta-date">${fmtDate(o.expected_delivery_date)}</div></div><div class="eta-days">${remaining}</div></div>`;
  }
  function notificationsHtml(o) {
    if (!o.notifications.length) return '<div class="empty">Order updates will appear here.</div>';
    return o.notifications.map(n => `<article class="notice ${n.is_read ? '' : 'unread'}"><div class="notice-copy"><div class="notice-text">${esc(n.text)}</div><div class="notice-time">${fmtDateTime(n.created_at)}</div></div>${n.is_read ? '' : `<button class="read-one" data-read="${n.id}" type="button">Mark read</button>`}</article>`).join('');
  }
  function render(o) {
    data = o;
    const state = o.fulfillment_status;
    const terminal = ['CANCELLED','REJECTED'].includes(state);
    const statusClass = state === 'DELIVERED' ? 'delivered' : state === 'CANCELLED' ? 'cancelled' : state === 'REJECTED' ? 'rejected' : '';
    const items = o.items.map(i => `<article class="product">${i.image ? `<img src="${esc(i.image)}" alt="${esc(i.name)}" loading="lazy">` : `<div class="product-art" aria-hidden="true">${esc((i.name || 'A').slice(0,1).toUpperCase())}</div>`}<div><div class="product-name">${esc(i.name)}</div><div class="product-meta">${esc(i.color)} · Size ${esc(i.size)} · Qty ${i.qty}</div></div></article>`).join('');
    const details = [
      ['Payment verification', o.payment_status === 'VERIFIED' ? 'Verified by GOOD VIBES' : o.payment_status === 'REJECTED' ? 'Could not be verified' : 'Pending manual verification'],
      ['Last updated', fmtDateTime(o.fulfillment_updated_at)],
      ...(o.delivery_note ? [['Delivery note', o.delivery_note]] : []),
      ...(o.courier_tracking_number ? [['Courier tracking number', o.courier_tracking_number]] : [])
    ].map(([label,value]) => `<div class="detail"><span class="detail-label">${esc(label)}</span><span class="detail-value">${esc(value || '—')}</span></div>`).join('');
    const statusMessage = {
      ORDER_PLACED: 'Your order has been received. GOOD VIBES will review and accept it shortly.',
      ACCEPTED: 'Your order is confirmed!',
      PROCESSING: 'Your order is being prepared.',
      PACKED: 'Your order is being packed.',
      SHIPPED: 'Your order has been shipped!',
      OUT_FOR_DELIVERY: 'Your order is out for delivery.',
      DELIVERED: 'Your order has been delivered. Thank you for choosing GOOD VIBES.',
      REJECTED: 'GOOD VIBES could not accept this order. See the latest update below.',
      CANCELLED: 'This order has been cancelled. See the latest update below.'
    }[state] || 'Your order status has been updated.';
    const customerCare = state === 'DELIVERED' ? `<section class="card"><h2>After delivery</h2><p class="muted">Share feedback or contact GOOD VIBES about a return.</p><div class="controls"><button id="review-start" class="button ghost" type="button">Review an item</button><button id="return-start" class="button ghost" type="button">Request a return</button></div><div id="care-form"></div></section>` : '';
    $('#content').innerHTML = `<section class="hero-card"><div class="order-head"><div><div class="order-number">ORDER ${esc(o.id)}</div><h2>${esc(statusMessage)}</h2><div class="order-date">Placed ${fmtDateTime(o.order_date)}</div></div><span class="state ${statusClass}">${esc(STATUS[state] || state)}</span></div>${etaHtml(o)}</section>
      <section class="card"><h2>Order progress</h2>${terminal ? `<p class="muted">${state === 'REJECTED' ? 'The order was not accepted.' : 'The order is no longer moving through delivery.'}</p>` : ''}<ol class="timeline">${timeline(o)}</ol></section>
      <section class="card"><h2>Items in your order</h2><div class="products">${items}</div></section>
      <section class="card"><div class="order-head"><div><h2>Live notifications <span class="bell-mark" aria-label="${o.unread_count} unread notifications"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 9a6 6 0 0 0-12 0c0 6-2 7.5-2 7.5h16S18 15 18 9M10 20a2 2 0 0 0 4 0"/></svg><b>${o.unread_count}</b></span></h2><p class="muted">${o.unread_count ? `${o.unread_count} unread update${o.unread_count === 1 ? '' : 's'}` : 'You are up to date.'}</p></div><div class="controls"><button id="notify-permission" class="button ghost" type="button">${'Notification' in window ? (Notification.permission === 'granted' ? 'Browser alerts on' : 'Enable browser alerts') : 'Browser alerts unavailable'}</button>${o.unread_count ? '<button id="read-all" class="button ghost" type="button">Mark all read</button>' : ''}</div></div><div class="notifications">${notificationsHtml(o)}</div></section>
      <section class="card"><h2>Order details</h2><div class="details-grid">${details}</div></section>${customerCare}`;
    $('#content').hidden = false;
    $('#error').hidden = true;
    $('#read-all')?.addEventListener('click', () => markRead());
    $('#notify-permission')?.addEventListener('click', enableBrowserAlerts);
    $('#content').querySelectorAll('[data-read]').forEach(el => el.addEventListener('click', () => markRead(+el.dataset.read)));
    $('#review-start')?.addEventListener('click', () => reviewForm(o));
    $('#return-start')?.addEventListener('click', () => returnForm(o));
  }
  function reviewForm(o) {
    $('#care-form').innerHTML = `<form id="review-form" class="card"><h3>Review an item</h3><label for="review-product">Product</label><select id="review-product">${o.items.map(i => `<option value="${esc(i.product_id)}">${esc(i.name)} · ${esc(i.color)} · ${esc(i.size)}</option>`).join('')}</select><label for="review-rating">Rating</label><select id="review-rating"><option value="5">5 stars</option><option value="4">4 stars</option><option value="3">3 stars</option><option value="2">2 stars</option><option value="1">1 star</option></select><label for="review-body">Your review</label><textarea id="review-body" minlength="5" maxlength="1000" required></textarea><p class="error" id="care-error" hidden></p><button class="button" type="submit">Send review</button></form>`;
    $('#review-form').addEventListener('submit', async e => {
      e.preventDefault();
      try {
        const response = await fetch('/api/reviews', {method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Requested-With':'good-vibes'},body:JSON.stringify({tracking_token:token,product_id:$('#review-product').value,rating:+$('#review-rating').value,body:$('#review-body').value})});
        const result = await response.json(); if (!response.ok) throw new Error(result.error || 'Could not submit review.');
        $('#care-form').innerHTML = `<p class="empty">${esc(result.note)}</p>`;
      } catch (err) { $('#care-error').hidden = false; $('#care-error').textContent = err.message; }
    });
  }
  function returnForm(o) {
    $('#care-form').innerHTML = `<form id="return-form" class="card"><h3>Request a return</h3><p class="muted">Choose the quantity of each item you would like to return.</p>${o.items.map(i => `<label>${esc(i.name)} · ${esc(i.color)} · ${esc(i.size)} · Quantity<select data-return-item="${i.item_id}">${Array.from({length:i.qty+1},(_,n)=>`<option value="${n}">${n}</option>`).join('')}</select></label>`).join('')}<label for="return-reason">Reason</label><textarea id="return-reason" minlength="5" maxlength="500" required></textarea><p class="error" id="care-error" hidden></p><button class="button" type="submit">Send return request</button></form>`;
    $('#return-form').addEventListener('submit', async e => {
      e.preventDefault();
      const items = [...$('#return-form').querySelectorAll('[data-return-item]')].map(el => ({item_id:+el.dataset.returnItem,qty:+el.value})).filter(x => x.qty > 0);
      if (!items.length) { $('#care-error').hidden = false; $('#care-error').textContent = 'Choose at least one item.'; return; }
      try {
        const response = await fetch('/api/returns', {method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Requested-With':'good-vibes'},body:JSON.stringify({tracking_token:token,items,reason:$('#return-reason').value})});
        const result = await response.json(); if (!response.ok) throw new Error(result.error || 'Could not submit return request.');
        $('#care-form').innerHTML = '<p class="empty">Your return request was sent to GOOD VIBES.</p>';
      } catch (err) { $('#care-error').hidden = false; $('#care-error').textContent = err.message; }
    });
  }
  async function getOrder() {
    if (busy || !token) return;
    busy = true;
    try {
      const response = await fetch('/api/orders/track?token=' + encodeURIComponent(token), {headers:{'X-Requested-With':'good-vibes'},cache:'no-store',credentials:'same-origin'});
      const o = await response.json();
      if (!response.ok) throw new Error(o.error || 'Could not load this tracking link.');
      const unseen = (o.notifications || []).filter(n => n.id > latestId);
      if (!firstLoad && 'Notification' in window && Notification.permission === 'granted') unseen.forEach(n => {
        const notice = new Notification('GOOD VIBES order update', {body:n.text, tag:'good-vibes-order-' + o.id + '-' + n.id});
        notice.onclick = () => { window.focus(); notice.close(); };
      });
      latestId = Math.max(latestId, ...(o.notifications || []).map(n => n.id), 0);
      const editing = $('#care-form')?.contains(document.activeElement);
      if (!editing) render(o);
      setLive('Live · updated ' + new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit'}));
      firstLoad = false;
    } catch (e) {
      setLive('Reconnecting', true);
      if (!data) showError(e.message);
    } finally { busy = false; }
  }
  async function markRead(id) {
    try {
      const response = await fetch('/api/orders/tracking/notifications/read', {
        method:'POST', credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-Requested-With':'good-vibes'},
        body:JSON.stringify({token,...(id ? {id} : {})})
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Could not update notifications.');
      await getOrder();
    } catch (e) { showError(e.message); }
  }
  async function enableBrowserAlerts() {
    if (!('Notification' in window)) return;
    const permission = await Notification.requestPermission();
    if (permission === 'granted') {
      $('#notify-permission').textContent = 'Browser alerts on';
      new Notification('GOOD VIBES order tracking', {body:'You will be notified when your order changes.'});
    } else {
      $('#notify-permission').textContent = 'Browser alerts blocked';
    }
  }
  if (!token) showError('Open the secure tracking link that was provided after checkout.');
  else {
    getOrder();
    window.setInterval(getOrder, 15000);
    window.setInterval(() => { if (data) render(data); }, 60000);
  }
})();
