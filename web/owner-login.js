/* Owner sign-in page. Credentials are checked by the server only. */
const $ = s => document.querySelector(s);
async function J(m, u, b) {
  let r;
  try { r = await fetch(u, { method: m, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'good-vibes' }, body: b ? JSON.stringify(b) : undefined }); }
  catch (e) { throw Object.assign(new Error('Could not reach the server. Check your connection.'), { status: 0 }); }
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw Object.assign(new Error(d.error || 'Something went wrong'), { status: r.status });
  return d;
}
const go = () => location.replace('/owner/dashboard');
function showChange() {
  $('#login').hidden = true; $('#change').hidden = false;
  $('#title').textContent = 'Set a new password'; $('#sub').textContent = 'One more step before the dashboard.';
  $('#c0').focus();
}
(async () => {
  try { const me = await J('GET', '/api/owner/me'); if (me.must_change) showChange(); else go(); } catch (e) { $('#u').focus(); }
})();
$('#login').addEventListener('submit', async ev => {
  ev.preventDefault();
  const u = $('#u').value.trim(), p = $('#p').value, err = $('#e1'), btn = $('#b1');
  err.textContent = '';
  if (!u || !p) { err.textContent = 'Enter your login ID and password.'; return; }
  btn.disabled = true;
  try {
    const r = await J('POST', '/api/owner/login', { username: u, password: p });
    if (r.must_change) { $('#c0').value = p; showChange(); $('#c0').value = ''; $('#c1').focus(); } else go();
  } catch (e) {
    err.textContent = e.status === 401 ? 'Wrong login ID or password.' : e.message;
    $('#p').value = '';
  } finally { btn.disabled = false; }
});
$('#change').addEventListener('submit', async ev => {
  ev.preventDefault();
  const err = $('#e2'), btn = $('#b2'); err.textContent = '';
  if ($('#c1').value !== $('#c2').value) { err.textContent = 'The two new passwords do not match.'; return; }
  btn.disabled = true;
  try { await J('POST', '/api/owner/change-password', { current: $('#c0').value, new: $('#c1').value }); go(); }
  catch (e) { err.textContent = e.message; }
  finally { btn.disabled = false; }
});
