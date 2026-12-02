"""Shared helpers for the browser test files: boot a throwaway server, record checks, place orders over HTTP."""
import atexit, http.client, json, os, subprocess, sys, tempfile, time, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SHOTS = os.path.join(ROOT, 'tests', 'screens'); os.makedirs(SHOTS, exist_ok=True)
RES = []
def check(n, ok, extra=''):
    RES.append((n, bool(ok))); print(('PASS  ' if ok else 'FAIL  ') + n + ('' if ok else '   <-- ' + str(extra)))
def boot(port):
    tmp = tempfile.mkdtemp(prefix='good-vibesbt'); env = dict(os.environ, GV_DB=tmp + '/a.db', GV_PORT=str(port), GV_TRUST_PROXY='1'); env.pop('GV_SECURE', None); env.update(GV_BOOTSTRAP_USER='owner', GV_BOOTSTRAP_PASSWORD='Test-Only-Temp#91')
    srv = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); atexit.register(lambda: srv.poll() is None and srv.terminate())
    for _ in range(60):
        try: http.client.HTTPConnection('127.0.0.1', port, timeout=1).request('GET', '/healthz'); break
        except OSError: time.sleep(.25)
    return srv, tmp
class Api:
    def __init__(s, port, ip='10.60.0.1'): s.port, s.ip, s.ck = port, ip, None
    def call(s, m, p, b=None):
        c = http.client.HTTPConnection('127.0.0.1', s.port, timeout=30); h = {'Content-Type': 'application/json', 'X-Requested-With': 'good-vibes', 'X-Forwarded-For': s.ip}
        if s.ck: h['Cookie'] = 'good-vibes_sess=' + s.ck
        c.request(m, p, json.dumps(b) if b is not None else None, h); r = c.getresponse(); d = r.read(); sc = r.getheader('Set-Cookie')
        if sc and sc.startswith('good-vibes_sess='): s.ck = sc.split(';')[0][len('good-vibes_sess='):] or None
        try: j = json.loads(d)
        except ValueError: j = None
        c.close(); return r.status, j
    def owner(s, new='Gold&Crown#Secure26'):
        s.call('POST', '/api/owner/login', {'username': 'owner', 'password': 'Test-Only-Temp#91'}); s.call('POST', '/api/owner/change-password', {'current': 'Test-Only-Temp#91', 'new': new})
def place(port, items, phone, name, key=None, coupon=None, exp=None):
    b = {'customer': {'name': name, 'phone': phone, 'email': ''}, 'address': {'line1': '12 MG Road', 'area': '', 'city': 'Bengaluru', 'state': 'Karnataka', 'pin': '560001'}, 'items': items, 'coupon': coupon, 'payment_ref': 'UPI12345678', 'idempotency_key': key or 'bt%d' % time.time_ns()}
    if exp is not None: b['expected_total'] = exp
    return Api(port, '10.61.%d.%d' % (time.time_ns() % 250, time.time_ns() % 241 // 1)).call('POST', '/api/orders', b)
def finish(srv, tmp):
    srv.terminate(); srv.wait(5); shutil.rmtree(tmp, ignore_errors=True)
    fails = [n for n, ok in RES if not ok]; print('\n%d checks, %d passed, %d failed' % (len(RES), len(RES) - len(fails), len(fails)))
    for n in fails: print('  FAILED:', n)
    sys.exit(1 if fails else 0)
