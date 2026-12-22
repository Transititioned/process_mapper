export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || (v === false && !k.startsWith('aria-'))) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'value') el.value = v;
    else if (k === 'checked' || k === 'disabled' || k === 'selected' || k === 'open') el[k] = !!v;
    else el.setAttribute(k, v === true && !k.startsWith('aria-') ? '' : v);
  }
  add(el, kids);
  return el;
}
function add(el, kids) { for (const k of kids.flat(9)) if (k !== null && k !== undefined && k !== false) el.append(k); } // strings become text nodes, never HTML
export const field = (label, control) => h('label', { class: 'field' }, label, control);
export const check = (label, checked, onchange, attrs = {}) => h('label', { class: 'check' }, h('input', { type: 'checkbox', checked, onchange: (e) => onchange(e.target.checked), ...attrs }), h('span', {}, label));
export const select = (options, value, onchange, attrs = {}) => {
  const el = h('select', { onchange: (e) => onchange(e.target.value), ...attrs }, options.map(([v, l]) => h('option', { value: v }, l)));
  el.value = value ?? '';
  return el;
};
export const pill = (cls, text = cls) => h('span', { class: `pill ${cls}` }, text);
export function toast(msg, bad = false) {
  const el = h('div', { class: bad ? 'bad' : '' }, msg);
  document.getElementById('toast').append(el);
  setTimeout(() => el.remove(), bad ? 9000 : 4500);
}
export function dialog(title, body, actions = []) {
  return new Promise((resolve) => {
    const d = h('dialog', { 'aria-label': title }, h('h2', {}, title), h('div', { style: 'margin:12px 0;max-height:62vh;overflow:auto' }, body),
      h('div', { class: 'row', style: 'justify-content:flex-end' }, h('button', { onclick: () => d.close() }, actions.length ? 'Cancel' : 'Close'),
        actions.map((a) => h('button', { class: a.cls || 'primary', onclick: () => { const v = a.value(); if (v !== false) { d.returned = v; d.close(); } } }, a.label))));
    d.addEventListener('close', () => { resolve(d.returned); d.remove(); });
    document.body.append(d);
    d.showModal();
  });
}
export const confirmBox = (title, text, label) => dialog(title, h('p', {}, text), [{ label, cls: 'danger', value: () => true }]);
export function promptBox(title, label, value = '') {
  const input = h('input', { type: 'text', value, maxlength: 200, onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); e.target.closest('dialog').querySelector('.primary').click(); } } });
  const p = dialog(title, field(label, input), [{ label: 'OK', value: () => input.value.trim() || false }]);
  input.focus(); input.select();
  return p;
}
export function download(name, blob) {
  const a = h('a', { href: URL.createObjectURL(blob), download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
