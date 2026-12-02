#!/usr/bin/env python3
"""API tests for private customer tracking and independent order fulfilment."""
import http.client, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get('TEST_PORT', 8157))
RESULTS = []
TMP = tempfile.mkdtemp(prefix='good-vibestracking')
DB = os.path.join(TMP, 'good-vibes.db')


def check(name, ok, extra=''):
    RESULTS.append((name, bool(ok)))
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <-- ' + str(extra)))


class Client:
    def __init__(self, ip='10.80.0.1'):
        self.ip, self.cookie = ip, None

    def call(self, method, path, body=None, header=True):
        conn = http.client.HTTPConnection('127.0.0.1', PORT, timeout=20)
        headers = {'Content-Type': 'application/json', 'X-Forwarded-For': self.ip}
        if header:
            headers['X-Requested-With'] = 'good-vibes'
        if self.cookie:
            headers['Cookie'] = 'good-vibes_sess=' + self.cookie
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = conn.getresponse()
        raw = response.read()
        cookie = response.getheader('Set-Cookie')
        if cookie and cookie.startswith('good-vibes_sess='):
            self.cookie = cookie.split(';')[0][len('good-vibes_sess='):] or None
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        conn.close()
        return response.status, payload, response.getheaders(), raw


env = dict(os.environ, GV_DB=DB, GV_PORT=str(PORT), GV_TRUST_PROXY='1',
           GV_BOOTSTRAP_USER='owner', GV_BOOTSTRAP_PASSWORD='Test-Only-Temp#91')
env.pop('GV_SECURE', None)
server = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
try:
    for _ in range(80):
        try:
            http.client.HTTPConnection('127.0.0.1', PORT, timeout=1).request('GET', '/healthz')
            break
        except OSError:
            time.sleep(.25)
    else:
        raise SystemExit('tracking test server did not start')

    owner = Client('10.80.0.1')
    customer = Client('10.80.0.2')
    s, _, _, _ = owner.call('POST', '/api/owner/login', {'username': 'owner', 'password': 'Test-Only-Temp#91'})
    check('test owner login works', s == 200)
    s, _, _, _ = owner.call('POST', '/api/owner/change-password',
                            {'current': 'Test-Only-Temp#91', 'new': 'Gold&Crown#Secure26'})
    check('owner password change works', s == 200)

    _, products, _, _ = customer.call('GET', '/api/products')
    product = products[0]
    variant = max((v for v in product['variants'] if v['stock'] >= 5), key=lambda v: v['stock'])
    item = {'product_id': product['id'], 'color': variant['color'], 'size': variant['size'], 'qty': 1}

    def place(phone, name):
        body = {
            'customer': {'name': name, 'phone': phone, 'email': name.lower().replace(' ', '.') + '@example.test'},
            'address': {'line1': '12 MG Road', 'area': '', 'city': 'Bengaluru', 'state': 'Karnataka', 'pin': '560001'},
            'items': [item], 'payment_ref': 'UPI12345678', 'idempotency_key': 'track-' + phone
        }
        return customer.call('POST', '/api/orders', body)

    s, placed, _, _ = place('9876543210', 'Ravi Kumar')
    check('checkout still creates a pending-payment order and a private link',
          s == 201 and placed['status'] == 'PAYMENT_PENDING' and placed['payment_status'] == 'PENDING'
          and placed['tracking_url'].startswith('/track?token='))
    token = parse_qs(urlparse(placed['tracking_url']).query).get('token', [''])[0]
    check('tracking token is unpredictable URL-safe material', bool(re.fullmatch(r'[A-Za-z0-9_-]{43}', token)))
    s, track, headers, _ = customer.call('GET', '/api/orders/track?token=' + token)
    check('valid token opens only a minimal customer order view',
          s == 200 and track['id'] == placed['id']
          and not any(k in track for k in ('phone', 'email', 'address', 'customer')))
    check('secure tracking view includes the order total for My Orders',
          track['total'] == placed['total'])
    s, _, _, _ = customer.call('GET', '/api/orders/track?id=' + placed['id'] + '&phone=9876543210')
    check('guessable order ID plus phone no longer grants tracking access', s == 404)
    s, _, _, _ = customer.call('GET', '/api/orders/track?token=' + ('A' * 43))
    check('invalid token cannot reveal an order', s == 404)
    s, page, h, body = customer.call('GET', '/track?token=' + token)
    header_map = {k.lower(): v for k, v in h}
    check('tracking page is public, uncacheable and has a strict CSP',
          s == 200 and b'tracking.js' in body and header_map.get('cache-control') == 'no-store'
          and 'frame-ancestors' in header_map.get('content-security-policy', ''))
    check('tracking response does not expose a customer address or phone',
          '9876543210' not in json.dumps(track) and 'line1' not in json.dumps(track))

    s, _, _, _ = Client('10.80.0.3').call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                                         {'status': 'ACCEPTED'})
    check('owner fulfillment API requires an authenticated owner', s == 401)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                            {'status': 'ACCEPTED'}, header=False)
    check('owner fulfillment update requires the CSRF header', s == 403)

    s, accepted, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                                   {'status': 'ACCEPTED'})
    s, details, _, _ = owner.call('GET', '/api/owner/orders/' + placed['id'])
    check('owner can accept an unpaid order without marking it paid',
          s == 200 and accepted['fulfillment_status'] == 'ACCEPTED'
          and details['status'] == 'PAYMENT_PENDING' and details['payment_status'] == 'PENDING')
    s, track, _, _ = customer.call('GET', '/api/orders/track?token=' + token)
    accepted_notice = next((n for n in track['notifications'] if n['kind'] == 'accepted'), None)
    check('customer immediately receives acceptance notification',
          s == 200 and track['fulfillment_status'] == 'ACCEPTED' and accepted_notice
          and 'accepted by GOOD VIBES' in accepted_notice['text'])
    check('new customer notification starts unread', bool(accepted_notice and accepted_notice['is_read'] == 0))
    s, read, _, _ = customer.call('POST', '/api/orders/tracking/notifications/read',
                                  {'token': token, 'id': accepted_notice['id']})
    check('customer can mark an individual notification read', s == 200 and read['unread_count'] == 0)
    s, track, _, _ = customer.call('GET', '/api/orders/track?token=' + token)
    check('read state is persisted in notification history',
          next(n for n in track['notifications'] if n['id'] == accepted_notice['id'])['is_read'] == 1)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                            {'status': 'ACCEPTED'})
    check('duplicate status transition is rejected', s == 409)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                            {'status': 'SHIPPED'})
    check('skipping required status transitions is rejected', s == 409)

    ist = timezone(timedelta(hours=5, minutes=30))
    due = (datetime.now(ist).date() + timedelta(days=5)).isoformat()
    s, eta, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                              {'expected_delivery_date': due, 'delivery_note': 'Leave at reception',
                               'courier_tracking_number': 'GV-TRACK-123'})
    s, track, _, _ = customer.call('GET', '/api/orders/track?token=' + token)
    delivery_notice = next((n for n in track['notifications'] if n['kind'] == 'delivery_date'), None)
    check('expected date, delivery note and courier number are saved and shown to customer',
          s == 200 and eta['expected_delivery_date'] == due and track['expected_delivery_date'] == due
          and track['delivery_note'] == 'Leave at reception'
          and track['courier_tracking_number'] == 'GV-TRACK-123')
    check('remaining days use the current local date, not a hardcoded value',
          track['remaining_days'] == (datetime.strptime(due, '%Y-%m-%d').date()
                                      - datetime.now(ist).date()).days)
    with sqlite3.connect(DB) as con:
        has_eta_history = con.execute(
            'SELECT 1 FROM order_tracking_history WHERE order_id=? AND event=?',
            (placed['id'], 'delivery_date')).fetchone() is not None
    check('delivery date change creates a notification and history entry',
          delivery_notice is not None and has_eta_history)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                            {'expected_delivery_date': '2026-02-30'})
    check('invalid calendar date is rejected', s == 400)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                            {'expected_delivery_date': due})
    check('duplicate delivery date update is rejected', s == 409)

    transitions = ['PROCESSING', 'PACKED', 'SHIPPED', 'OUT_FOR_DELIVERY', 'DELIVERED']
    passed = True
    for state in transitions:
        s, response, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                                       {'status': state})
        passed = passed and s == 200 and response['fulfillment_status'] == state
        s, state_data, _, _ = customer.call('GET', '/api/orders/track?token=' + token)
        passed = passed and s == 200 and state_data['fulfillment_status'] == state
    check('processing, packed, shipped, out-for-delivery and delivered transitions reach tracking',
          passed)
    check('fulfillment never changes the separate pending payment state',
          state_data['payment_status'] == 'PENDING')
    statuses = {n['kind'] for n in state_data['notifications']}
    check('tracking notification history includes all required lifecycle updates',
          {'accepted', 'preparation_started', 'packed', 'shipped', 'out_for_delivery', 'delivered', 'delivery_date'} <= statuses)
    s, all_read, _, _ = customer.call('POST', '/api/orders/tracking/notifications/read', {'token': token})
    check('mark all read persists customer notification history',
          s == 200 and all_read['unread_count'] == 0)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + placed['id'] + '/fulfillment',
                            {'status': 'PROCESSING'})
    check('delivered order cannot move backwards', s == 409)

    s, unpaid, _, _ = place('9876543211', 'Asha Rao')
    unpaid_token = parse_qs(urlparse(unpaid['tracking_url']).query)['token'][0]
    s, result, _, _ = owner.call('POST', '/api/owner/orders/' + unpaid['id'] + '/fulfillment',
                                 {'status': 'ACCEPTED'})
    check('second customer order can be independently accepted', s == 200 and result['fulfillment_status'] == 'ACCEPTED')
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + unpaid['id'] + '/status',
                            {'status': 'PAID', 'note': 'Confirmed in UPI'})
    s, details, _, _ = owner.call('GET', '/api/owner/orders/' + unpaid['id'])
    check('manual payment verification remains available after acceptance',
          s == 200 and details['payment_status'] == 'VERIFIED'
          and details['fulfillment_status'] == 'ACCEPTED')
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + unpaid['id'] + '/fulfillment',
                            {'status': 'CANCELLED', 'reason': 'Customer requested cancellation'})
    s, cancelled, _, _ = customer.call('GET', '/api/orders/track?token=' + unpaid_token)
    check('cancellation requires and notifies a reason without changing verified payment',
          s == 200 and cancelled['fulfillment_status'] == 'CANCELLED'
          and cancelled['payment_status'] == 'VERIFIED'
          and any(n['kind'] == 'cancelled' and 'Customer requested cancellation' in n['text']
                  for n in cancelled['notifications']))
    s, rejected_order, _, _ = place('9876543212', 'Neel Shah')
    rejected_token = parse_qs(urlparse(rejected_order['tracking_url']).query)['token'][0]
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + rejected_order['id'] + '/fulfillment',
                            {'status': 'REJECTED'})
    check('reject/cancel without a reason is refused', s == 400)
    s, _, _, _ = owner.call('POST', '/api/owner/orders/' + rejected_order['id'] + '/fulfillment',
                            {'status': 'REJECTED', 'reason': 'Item unavailable'})
    s, rejected_track, _, _ = customer.call('GET', '/api/orders/track?token=' + rejected_token)
    check('rejection requires a reason and payment stays pending',
          s == 200 and rejected_track['fulfillment_status'] == 'REJECTED'
          and rejected_track['payment_status'] == 'PENDING'
          and any(n['kind'] == 'rejected' and 'Item unavailable' in n['text'] for n in rejected_track['notifications']))
    s, other_track, _, _ = customer.call('GET', '/api/orders/track?token=' + unpaid_token)
    check('different tracking tokens cannot disclose one another’s order',
          s == 200 and other_track['id'] == unpaid['id'] and other_track['id'] != placed['id'])
finally:
    server.terminate()
    server.wait(5)
    shutil.rmtree(TMP, ignore_errors=True)
    failures = [name for name, ok in RESULTS if not ok]
    print('\n%d checks, %d passed, %d failed' % (len(RESULTS), len(RESULTS) - len(failures), len(failures)))
    for name in failures:
        print('  FAILED:', name)
    if failures:
        sys.exit(1)
