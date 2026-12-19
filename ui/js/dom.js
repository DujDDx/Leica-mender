// Small DOM helpers.  Text is always inserted as text, never as HTML.
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else if (k === 'checked') el.checked = !!v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}

export function clear(el, ...kids) { el.replaceChildren(); for (const k of kids.flat(Infinity)) if (k) el.append(k); return el; }

export function toast(text, error = false) {
  const box = document.getElementById('toast');
  const t = h('div', { class: 't' + (error ? ' err' : '') }, text);
  box.append(t);
  setTimeout(() => t.remove(), error ? 9000 : 3500);
}

// modal(title, body nodes, [{label, value, kind}]) -> Promise of the chosen value (null when closed)
export function modal(title, body, actions) {
  return new Promise((resolve) => {
    const root = document.getElementById('modal');
    const done = (v) => { root.classList.add('hidden'); root.replaceChildren(); resolve(v); };
    const buttons = actions.map((a) => h('button', { class: a.kind || '', onclick: () => done(typeof a.value === 'function' ? a.value() : a.value), disabled: a.disabled }, a.label));
    clear(root, h('div', { class: 'box' }, h('h2', {}, title), body, h('div', { class: 'actions' }, buttons)));
    root.classList.remove('hidden');
  });
}

let busyCount = 0;
export async function busy(text, promise) {
  busyCount++;
  const el = h('div', { class: 'busy' }, h('div', {}, h('div', { class: 'spin' }), text));
  document.body.append(el);
  try { return await promise; } finally { el.remove(); busyCount--; }
}
