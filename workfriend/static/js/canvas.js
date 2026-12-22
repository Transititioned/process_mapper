// The map canvas. Visual zoom (pan, scale) lives here and only here; it never changes what is shown.
import { h } from './dom.js';
import { S, saveView } from './store.js';
import { layout } from './layout.js';
import { draw, s } from './render.js';

export let L = null; // current layout, also read by export and tests
let svg, world, holder, pct;
const MIN = 0.08, MAX = 4;

export function mount(handlers) {
  svg = s('svg', { role: 'application', 'aria-label': 'Process map' });
  pct = h('span', { class: 'pct', 'data-testid': 'zoom-level' });
  holder = h('div', { class: 'canvas', 'data-testid': 'canvas' }, svg, h('div', { class: 'zoom', role: 'group', 'aria-label': 'Visual zoom' },
    h('span', { class: 'small muted' }, 'Zoom'),
    h('button', { title: 'Zoom out', 'aria-label': 'Zoom out', onclick: () => zoomBy(1 / 1.25) }, '−'), pct,
    h('button', { title: 'Zoom in', 'aria-label': 'Zoom in', onclick: () => zoomBy(1.25) }, '+'),
    h('button', { title: 'Fit the whole view on screen', onclick: () => fit(true) }, 'Fit'),
    h('button', { title: 'Back to 100%', onclick: () => reset() }, 'Reset')));

  let drag = null;
  svg.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.button !== 1) return;
    drag = { x: e.clientX, y: e.clientY, v: { ...S.view.viewport }, moved: false, target: e.target };
  });
  svg.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    if (!drag.moved) { drag.moved = true; svg.setPointerCapture(e.pointerId); svg.classList.add('pan'); }
    S.view.viewport = { ...drag.v, x: drag.v.x + dx, y: drag.v.y + dy };
    apply();
  });
  const end = (e) => {
    const d = drag; drag = null;
    svg.classList.remove('pan');
    if (!d) return;
    if (d.moved) saveView(); else if (e.type === 'pointerup') handlers.click(d.target, e);
  };
  svg.addEventListener('pointerup', end);
  svg.addEventListener('pointercancel', end);
  svg.addEventListener('dblclick', (e) => handlers.dblclick(e.target));
  svg.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); handlers.click(e.target, e); }
    const step = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key];
    if (step) { e.preventDefault(); const v = S.view.viewport; S.view.viewport = { ...v, x: v.x + step[0], y: v.y + step[1] }; apply(); saveView(); }
  });
  svg.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) zoomBy(Math.exp(-e.deltaY * 0.01), e.clientX, e.clientY);
    else { const v = S.view.viewport; S.view.viewport = { ...v, x: v.x - (e.shiftKey ? e.deltaY : e.deltaX), y: v.y - (e.shiftKey ? 0 : e.deltaY) }; apply(); saveView(); }
  }, { passive: false });
  return holder;
}

export function screenPos(id) {
  const n = L?.nodes.find((x) => x.id === id) || L?.frames.find((x) => x.id === id) || L?.nodes.find((x) => x.box === id);
  if (!n || !S.view.viewport) return null;
  const v = S.view.viewport;
  return { x: v.x + (n.cx ?? n.x + 80) * v.k, y: v.y + (n.cy ?? n.y + 12) * v.k };
}

// keep: {id, pos} pins an item to where it was, so expanding does not make people lose their place.
export function show(graph, keep) {
  L = layout(graph);
  for (const l of L.lanes) if (l.collapsed) l.count = graph.nodes.find((n) => n.id === `lane:${l.id}`)?.count ?? 0;
  world = draw(L);
  svg.replaceChildren(world);
  if (!S.view.viewport) fit(false);
  else if (keep?.pos) {
    const now = screenPos(keep.id);
    if (now) { const v = S.view.viewport; S.view.viewport = { ...v, x: v.x + keep.pos.x - now.x, y: v.y + keep.pos.y - now.y }; }
  }
  apply();
}

function apply() {
  if (!world || !S.view.viewport) return;
  const { x, y, k } = S.view.viewport;
  world.setAttribute('transform', `translate(${x} ${y}) scale(${k})`);
  world.querySelector('.lane-heads').setAttribute('transform', `translate(${Math.max(0, Math.min(-x / k, L.width - 400))} 0)`); // lane names stay in sight while panning
  pct.textContent = `${Math.round(k * 100)}%`;
}

const size = () => { const r = holder.getBoundingClientRect(); return { w: r.width || 1000, h: r.height || 600 }; };
export function fit(all) {
  if (!L) return;
  const { w, h: hh } = size(), pad = 24, W = L.width - L.minX, H = L.height - L.minY;
  const whole = Math.min((w - pad * 2) / W, (hh - pad * 2) / H, 1.25);
  const k = Math.max(MIN, all ? whole : Math.max(whole, 0.6)); // a new view opens readable, even if it runs off the edge
  const x = W * k <= w - pad ? (w - W * k) / 2 - L.minX * k : pad / 2 - L.minX * k;
  const y = H * k <= hh - pad ? (hh - H * k) / 2 - L.minY * k : pad / 2 - L.minY * k;
  S.view.viewport = { x, y, k };
  apply(); saveView();
}
export function reset() { if (!L) return; S.view.viewport = { x: 12 - L.minX, y: 12 - L.minY, k: 1 }; apply(); saveView(); }
export function zoomBy(f, cx, cy) {
  const r = holder.getBoundingClientRect(), v = S.view.viewport;
  const px = cx === undefined ? r.width / 2 : cx - r.left, py = cy === undefined ? r.height / 2 : cy - r.top;
  const k = Math.min(MAX, Math.max(MIN, v.k * f)), q = k / v.k;
  S.view.viewport = { x: px - (px - v.x) * q, y: py - (py - v.y) * q, k };
  apply(); saveView();
}
export function centre(id) {
  const p = screenPos(id); if (!p) return;
  const { w, h: hh } = size(), v = S.view.viewport;
  S.view.viewport = { ...v, x: v.x + w / 2 - p.x, y: v.y + hh / 2 - p.y };
  apply(); saveView();
}
export function mark(sel, multi) {
  svg?.querySelectorAll('.sel').forEach((e) => e.classList.remove('sel'));
  if (!svg) return;
  for (const e of svg.querySelectorAll('.node')) if ((sel?.kind !== 'edge' && e.dataset.id === sel?.id) || multi.includes(e.dataset.id)) e.classList.add('sel');
  if (sel?.kind === 'edge') svg.querySelector(`.edge[data-edge="${CSS.escape(sel.id)}"]`)?.classList.add('sel');
}
