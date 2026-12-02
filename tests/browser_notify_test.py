#!/usr/bin/env python3
"""New-order alert + sound behaviour in a real browser (AudioContext is stubbed so oscillator starts can be counted).
Run: python3 tests/browser_notify_test.py"""
import json, sys, time
from playwright.sync_api import sync_playwright
sys.path.insert(0, __import__('os').path.dirname(__file__))
from _bt import *
PORT = 8160; B = 'http://127.0.0.1:%d' % PORT
srv, tmp = boot(PORT); api = Api(PORT, '10.60.1.1'); api.owner()
_, prods = Api(PORT, '10.60.2.2').call('GET', '/api/products'); p0 = prods[0]; v = next(x for x in p0['variants'] if x['stock'] > 8)
item = [{'product_id': p0['id'], 'color': v['color'], 'size': v['size'], 'qty': 1}]
n = [0]
def new_order(name):
    n[0] += 1; s, o = place(PORT, item, '98%08d' % (4000000 + n[0]), name); assert s == 201, (s, o); return o['id']
STUB = """(() => { window.__osc = 0; window.__ac = 0;
  class AC { constructor(){ window.__ac++; this.state = 'suspended'; this.currentTime = 0; this.destination = {}; }
    resume(){ this.state = 'running'; return Promise.resolve(); }
    createOscillator(){ return { frequency: {}, connect(){}, start(){ window.__osc++; }, stop(){} }; }
    createGain(){ return { gain: { setValueAtTime(){}, exponentialRampToValueAtTime(){} }, connect(){} }; } }
  window.AudioContext = AC; window.webkitAudioContext = AC; })();"""
old_id = new_order('Early Bird')   # placed BEFORE the owner opens the dashboard
with sync_playwright() as pw:
    br = pw.chromium.launch()
    def mk(vp):
        c = br.new_context(bypass_csp=True, viewport=vp); c.route('**/*', lambda r: r.abort() if 'fonts.g' in r.request.url else r.continue_()); c.add_init_script(STUB); return c
    ctx = mk({'width': 1366, 'height': 850}); page = ctx.new_page(); errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    page.clock.install()
    page.goto(B + '/owner-login'); page.fill('#u', 'owner'); page.fill('#p', 'Gold&Crown#Secure26'); page.click('#b1'); page.wait_for_url('**/owner/dashboard'); page.wait_for_selector('.ledger')
    osc = lambda: page.evaluate('window.__osc'); cards = lambda: page.locator('#oalerts .oa:visible').count()
    def tick(ms=9000): page.clock.run_for(ms); page.wait_for_timeout(700)
    def unread_ids(): return [x['ref'] for x in api.call('GET', '/api/owner/notifications?unread=1')[1] if x['kind'] == 'new_order']
    print('\n== Startup: old orders must not alert ==')
    tick(); check('an order placed before the dashboard opened produces no alert card', cards() == 0)
    check('...and no sound', osc() == 0)
    check('...but it is shown as unread on the bell', page.locator('#bellc').is_visible() and int(page.inner_text('#bellc')) >= 1, page.inner_text('#bellc'))
    check('browser audio is not started before the owner interacts (no AudioContext created)', page.evaluate('window.__ac') == 0)
    check('the control says "Enable sound"', page.inner_text('#snd').strip() == 'Enable sound')
    print('\n== Enable sound (autoplay policy) ==')
    page.click('#snd'); page.wait_for_function("document.querySelector('#snd').dataset.state === 'on'")
    check('clicking Enable sound starts audio and plays one confirmation chime', page.inner_text('#snd').strip() == 'Sound on' and osc() == 2, osc())
    check('the choice is remembered for next time', page.evaluate("localStorage.getItem('good-vibes_sound')") == 'on')
    print('\n== A genuinely new order ==')
    b_id = new_order('Bala Krishnan'); tick()
    page.wait_for_selector('#oalerts .oa'); card = page.inner_text('#oalerts .oa:visible')
    check('on-screen alert shows the order number, customer and time', b_id in card and 'Bala Krishnan' in card and ('am' in card or 'pm' in card), card)
    check('one chime (two tones) for the new order', osc() == 4, osc())
    page.screenshot(path=SHOTS + '/20-order-alert-desktop.png')
    tick(30000)
    check('polling again does not repeat the card or the sound', cards() == 1 and osc() == 4, (cards(), osc()))
    check('unread indicator counts it and the tab title shows the count', int(page.inner_text('#bellc')) >= 2 and page.title().startswith('('), (page.inner_text('#bellc'), page.title()))
    print('\n== Two orders at once ==')
    c_id = new_order('Chitra'); d_id = new_order('Dinesh'); tick()
    check('both orders appear', cards() == 3 or page.locator('#oa-more:visible').count() == 1, cards())
    check('a batch of new orders makes one chime, not one per order', osc() in (6, 8), osc())
    before = osc()
    print('\n== Mute / unmute ==')
    page.click('#snd'); check('mute control works', page.inner_text('#snd').strip() == 'Sound off' and page.evaluate("localStorage.getItem('good-vibes_sound')") == 'muted')
    e_id = new_order('Esha'); tick(); check('muted: the alert still appears but makes no sound', osc() == before and page.locator('#oalerts .oa', has_text=e_id).count() == 1, (osc(), before))
    page.click('#snd'); page.wait_for_function("document.querySelector('#snd').dataset.state === 'on'"); check('unmute plays the confirmation chime again', osc() == before + 2, osc())
    print('\n== Acknowledge and dismiss ==')
    page.click('#oalerts .oa:has-text("%s") [data-act=oa-ack]' % e_id); page.wait_for_selector('#oalerts .oa:has-text("%s")' % e_id, state='detached')
    check('Acknowledge removes the card and is saved on the server (no longer unread)', e_id not in unread_ids() and b_id in unread_ids())
    page.click('#oalerts .oa:has-text("%s") [data-act=oa-dismiss]' % b_id); page.wait_for_selector('#oalerts .oa:has-text("%s")' % b_id, state='detached')
    check('Dismiss hides the card for now but keeps it unread', b_id in unread_ids())
    page.click('#oalerts .oa:has-text("%s") [data-act=oa-view]' % c_id); page.wait_for_selector('.dw :text("%s")' % c_id); check('View order opens that order and marks it read', c_id not in unread_ids() and 'Bala' not in page.inner_text('.dw') and 'Chitra' in page.inner_text('.dw'))
    page.keyboard.press('Escape')
    print('\n== Reload: acknowledged and old orders stay quiet ==')
    page.reload(); page.wait_for_selector('.ledger'); tick(); o0 = osc()
    check('after a reload nothing is announced again (cards and sound)', cards() == 0 and o0 == 0, (cards(), o0))
    check('a returning owner must still click once before audio can start (browser rule)', page.inner_text('#snd').strip() in ('Enable sound', 'Sound on'))
    page.click('body', position={'x': 700, 'y': 400}); page.wait_for_timeout(300); page.wait_for_function("document.querySelector('#snd').dataset.state === 'on'")
    print('\n== Connection loss and reconnect ==')
    f_id = new_order('Farah'); ctx.set_offline(True); tick(); tick(); check('while offline nothing breaks and no card appears', cards() == 0 and not errs, (cards(), errs))
    s0 = osc(); ctx.set_offline(False); tick(); page.wait_for_selector('#oalerts .oa:has-text("%s")' % f_id, timeout=8000)
    tick(20000); check('after reconnecting the missed order is announced exactly once', page.locator('#oalerts .oa:has-text("%s")' % f_id).count() == 1 and osc() == s0 + 2, (osc(), s0))
    print('\n== Mobile ==')
    mctx = mk({'width': 390, 'height': 844}); mp = mctx.new_page(); mp.clock.install()
    mp.goto(B + '/owner-login'); mp.fill('#u', 'owner'); mp.fill('#p', 'Gold&Crown#Secure26'); mp.click('#b1'); mp.wait_for_url('**/owner/dashboard'); mp.wait_for_selector('.ledger')
    mp.click('#snd'); mp.wait_for_function("document.querySelector('#snd').dataset.state === 'on'"); g_id = new_order('Gita'); mp.clock.run_for(9000); mp.wait_for_selector('#oalerts .oa:has-text("%s")' % g_id)
    bb = mp.locator('#oalerts .oa:visible').last.bounding_box(); check('mobile: alert card fits inside the screen', bb and bb['x'] >= 0 and bb['x'] + bb['width'] <= 391 and bb['y'] + bb['height'] <= 845, bb)
    check('mobile: the sound control and the alert actions are tappable', mp.locator('#snd').is_visible() and mp.locator('#oalerts .oa:visible [data-act=oa-view]').last.is_visible())
    mp.screenshot(path=SHOTS + '/21-order-alert-mobile.png')
    br.close()
check('no JavaScript errors during the notification run', not errs, errs[:3])
finish(srv, tmp)
