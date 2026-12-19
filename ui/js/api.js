// Bridge to the Python side: the endpoints pywebview exposes in the window, or the 127.0.0.1 server in development (token in the address).
const token = new URLSearchParams(location.hash.slice(1)).get('token');

export function ready() {
  return new Promise((resolve) => {
    if (token || (window.pywebview && window.pywebview.api)) return resolve();
    window.addEventListener('pywebviewready', () => resolve(), { once: true });
  });
}

export async function call(name, ...args) {
  try {
    if (!token && window.pywebview && window.pywebview.api) return await window.pywebview.api[name](...args);
    const r = await fetch('/api/' + name, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': token || '' }, body: JSON.stringify({ args }),
    });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return await r.json();
  } catch (e) {
    return { ok: false, error: { code: 'app.internal', params: { detail: String(e.message || e) }, text: String(e.message || e) } };
  }
}
