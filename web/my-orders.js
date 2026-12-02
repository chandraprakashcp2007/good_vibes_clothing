'use strict';
(() => {
  const KEY = 'good-vibes_my_order_tokens_v1';
  const TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;
  const $ = selector => document.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[char]));
  const STATUS = {
    ORDER_PLACED:'Order placed', ACCEPTED:'Accepted by GOOD VIBES', PROCESSING:'Preparing your order',
    PACKED:'Packed', SHIPPED:'Shipped', OUT_FOR_DELIVERY:'Out for delivery',
    DELIVERED:'Delivered', REJECTED:'Order rejected', CANCELLED:'Order cancelled'
  };
  let busy = false;

  function readTokens() {
    const raw = localStorage.getItem(KEY);
    if (raw === null) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) throw new Error('Saved order history could not be read.');
    return [...new Set(parsed.filter(value => typeof value === 'string' && TOKEN_RE.test(value)))];
  }
  function setLive(text, offline = false) {
    const live = $('#live');
    live.classList.toggle('offline', offline);
    live.lastChild.textContent = ' ' + text;
  }
  function money(paise) {
    return new Intl.NumberFormat('en-IN', {style:'currency', currency:'INR', maximumFractionDigits:2})
      .format(Number(paise) / 100);
  }
  function dateTime(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? 'Date unavailable' :
      date.toLocaleString('en-IN', {dateStyle:'medium', timeStyle:'short', timeZone:'Asia/Kolkata'});
  }
  function dateOnly(value) {
    if (!value) return 'Not estimated yet';
    const date = new Date(value + 'T00:00:00+05:30');
    return Number.isNaN(date.getTime()) ? 'Not estimated yet' :
      date.toLocaleDateString('en-IN', {dateStyle:'long', timeZone:'Asia/Kolkata'});
  }
  function paymentLabel(status) {
    return status === 'VERIFIED' ? 'Verified' : status === 'REJECTED' ? 'Rejected' : 'Pending verification';
  }
  function orderCard(token, order) {
    const status = STATUS[order.fulfillment_status] || order.fulfillment_status || 'Status unavailable';
    const items = (order.items || []).map(item =>
      `<li>${esc(item.name)} <span class="muted">× ${Number(item.qty) || 0}</span></li>`).join('');
    const delivery = order.expected_delivery_date ? dateOnly(order.expected_delivery_date) : 'Not estimated yet';
    return `<article class="card history-card" data-order-id="${esc(order.id)}">
      <div class="history-top">
        <div><div class="order-number">ORDER ${esc(order.id)}</div><div class="order-date">Placed ${esc(dateTime(order.order_date))}</div></div>
        <span class="state">${esc(status)}</span>
      </div>
      <ul class="history-items">${items || '<li>Item details unavailable</li>'}</ul>
      <div class="history-fields">
        <div class="history-field"><span class="history-label">Order total</span><strong class="history-value" data-total="${Number(order.total) || 0}">${esc(money(order.total))}</strong></div>
        <div class="history-field"><span class="history-label">Payment status</span><span class="history-value">${esc(paymentLabel(order.payment_status))}</span></div>
        <div class="history-field"><span class="history-label">Expected delivery</span><span class="history-value">${esc(delivery)}</span></div>
      </div>
      <div class="history-actions"><a class="button" data-track-order href="/track?token=${encodeURIComponent(token)}">Track Order</a></div>
    </article>`;
  }
  function errorCard(token) {
    return `<article class="card history-card"><div class="order-head"><h2>Order details unavailable</h2></div>
      <p class="history-error">This saved order could not be refreshed right now. Try again shortly.</p>
      <div class="history-actions"><a class="button ghost" href="/track?token=${encodeURIComponent(token)}">Track Order</a></div></article>`;
  }
  async function fetchOrder(token) {
    const response = await fetch('/api/orders/track?token=' + encodeURIComponent(token), {
      headers:{'X-Requested-With':'good-vibes'}, cache:'no-store', credentials:'same-origin'
    });
    const order = await response.json();
    if (!response.ok) throw new Error(order.error || 'Order refresh failed.');
    return order;
  }
  async function refreshOrders() {
    if (busy) return;
    busy = true;
    $('#refresh').disabled = true;
    $('#error').hidden = true;
    setLive('Refreshing orders');
    try {
      const tokens = readTokens();
      if (!tokens.length) {
        $('#orders').innerHTML = '';
        $('#empty').hidden = false;
        setLive('No saved orders');
        return;
      }
      $('#empty').hidden = true;
      let next = 0, failed = false;
      const results = new Array(tokens.length);
      async function worker() {
        while (next < tokens.length) {
          const index = next++;
          try { results[index] = orderCard(tokens[index], await fetchOrder(tokens[index])); }
          catch (error) { failed = true; results[index] = errorCard(tokens[index]); }
        }
      }
      await Promise.all(Array.from({length:Math.min(4, tokens.length)}, worker));
      $('#orders').innerHTML = results.join('');
      setLive(failed ? 'Some orders could not be refreshed' : 'Updated ' +
        new Date().toLocaleTimeString('en-IN', {hour:'2-digit', minute:'2-digit'}), failed);
    } catch (error) {
      $('#empty').hidden = true;
      $('#orders').innerHTML = '';
      $('#error').hidden = false;
      $('#error').textContent = error instanceof SyntaxError ?
        'Saved order history could not be read. Browser storage may be damaged or unavailable.' : error.message;
      setLive('Unable to load orders', true);
    } finally {
      busy = false;
      $('#refresh').disabled = false;
    }
  }

  $('#refresh').addEventListener('click', refreshOrders);
  window.addEventListener('storage', event => { if (event.key === KEY) refreshOrders(); });
  refreshOrders();
  window.setInterval(() => { if (!document.hidden) refreshOrders(); }, 60000);
})();
