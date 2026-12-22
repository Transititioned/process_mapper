// Draws a laid-out view as self-contained SVG, so what is exported is what is on screen.
import { FONT, LANE_HEAD, textWidth, wrap } from './layout.js';

const NS = 'http://www.w3.org/2000/svg';
export const C = {
  ink: '#22364d', muted: '#53677c', line: '#52657a', grid: '#cfd8e3', band: '#f4f7fb', paper: '#ffffff',
  fill: '#eef3f9', edge: '#7c8fa4', blueFill: '#e8f1fd', blue: '#2f6fb7', warnFill: '#fff4e6', warn: '#a85f08', warnEdge: '#bd7a1c',
  ok: '#2b7a4b', okFill: '#e6f6ec', box: '#e3e8ef', boxEdge: '#6b7d92', purple: '#6a4bb0',
};
const TONE = { muted: C.muted, strong: C.ink, warn: C.warn, system: '#3d5f8f' };

export function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null && v !== false) el.setAttribute(k, v);
  for (const k of kids.flat()) if (k != null) el.append(k);
  return el;
}
const text = (t, x, y, o = {}) => s('text', { x, y, 'font-size': o.size || 13.5, 'font-weight': o.weight, fill: o.fill || C.ink, 'text-anchor': o.anchor || 'middle', ...o.attrs }, document.createTextNode(t));

function button(x, y, sign, attrs, title) {
  const g = s('g', { class: 'ctl', role: 'button', tabindex: 0, 'aria-label': title, ...attrs },
    s('title', {}, document.createTextNode(title)),
    s('rect', { x: x - 11, y: y - 11, width: 22, height: 22, fill: 'transparent' }),
    s('rect', { x: x - 8, y: y - 8, width: 16, height: 16, rx: 3, fill: C.paper, stroke: C.blue, 'stroke-width': 1.2 }),
    s('path', { d: sign === '+' ? `M${x - 4} ${y}h8M${x} ${y - 4}v8` : sign === '-' ? `M${x - 4} ${y}h8` : `M${x - 4} ${y + 4}L${x + 4} ${y - 4}M${x - 1} ${y - 4}h5v5`, stroke: C.blue, 'stroke-width': 1.6, fill: 'none' }));
  return g;
}

const STATUS = { confirmed: ['✓', C.ok, 'Confirmed'], inferred: ['~', C.warn, 'Inferred, not confirmed'], unresolved: ['?', '#b3372f', 'Unresolved'] };
function badge(status, x, y) {
  const b = STATUS[status];
  if (!b) return null;
  return s('g', { class: 'badge' }, s('title', {}, document.createTextNode(b[2])), s('circle', { cx: x, cy: y, r: 8, fill: C.paper, stroke: b[1], 'stroke-width': 1.4 }),
    text(b[0], x, y + 4, { size: 11, weight: 700, fill: b[1] }));
}

function nodeShape(n) {
  const warn = n.exception || n.status === 'unresolved';
  let fill = n.exception ? C.warnFill : n.kind === 'subprocess' ? C.blueFill : C.fill;
  let stroke = n.exception ? C.warnEdge : n.kind === 'subprocess' ? C.blue : C.edge;
  const dash = n.status === 'inferred' || n.status === 'unresolved' ? '5 3' : null;
  if (n.status === 'unresolved' && !n.exception) stroke = C.warnEdge;
  const base = { class: 'shape', fill, stroke, 'stroke-width': 1.5, 'stroke-dasharray': dash };
  const { x, y, w, h } = n;
  if (n.kind === 'decision') return s('path', { ...base, d: `M${n.cx} ${y}L${x + w} ${n.cy}L${n.cx} ${y + h}L${x} ${n.cy}Z`, 'stroke-linejoin': 'round' });
  if (n.kind === 'start') return s('rect', { ...base, x, y, width: w, height: h, rx: h / 2, fill: warn ? fill : C.okFill, stroke: warn ? stroke : C.ok });
  if (n.kind === 'end') return s('rect', { ...base, x, y, width: w, height: h, rx: h / 2, 'stroke-width': 3 });
  if (n.kind === 'external') return s('rect', { ...base, x, y, width: w, height: h, rx: 14, fill: C.paper, stroke: C.edge, 'stroke-dasharray': '2 3' });
  if (n.kind === 'port') return s('rect', { ...base, x, y, width: w, height: h, rx: 6, fill: C.box, stroke: C.boxEdge, 'stroke-dasharray': null });
  return s('rect', { ...base, x, y, width: w, height: h, rx: 9 });
}

function drawNode(n) {
  const isPort = n.kind === 'port';
  const g = s('g', { class: `node ${n.kind}`, 'data-id': isPort ? n.box : n.id, 'data-port': isPort ? n.id : null, 'data-node': n.node_id || null, tabindex: 0, role: 'button',
    'aria-label': `${n.label}${n.kind === 'decision' ? ', decision' : ''}${n.status ? ', ' + n.status : ''}` });
  g.append(s('title', {}, document.createTextNode(isPort ? `${n.label} (${n.sub}). Expand the lane to see inside.` : n.label)), nodeShape(n));
  const total = n.rows.reduce((a, r) => a + r.lh, 0);
  let y = n.cy - total / 2 - (n.collapsed ? 8 : 0);
  for (const r of n.rows) {
    y += r.lh;
    g.append(text(r.text, n.cx, y - r.lh * 0.28, { size: r.size, weight: r.weight, fill: TONE[r.tone] || C.ink }));
  }
  if (!isPort && n.kind !== 'external') {
    const dx = n.kind === 'decision' ? n.w * 0.2 : 3, dy = n.kind === 'decision' ? n.h * 0.2 : 2;
    const b = badge(n.status, n.x + dx, n.y + dy);
    if (b) g.append(b);
    if (n.question_ids?.length) {
      const label = `${n.question_ids.length} open question${n.question_ids.length > 1 ? 's' : ''}`;
      const qx = n.x + n.w - dx - 6, qy = n.y + dy;
      g.append(s('g', { class: 'qbadge' }, s('title', {}, document.createTextNode(label)), s('rect', { x: qx - 13, y: qy - 8, width: 26, height: 16, rx: 8, fill: C.purple }),
        text(`${n.question_ids.length}?`, qx, qy + 4, { size: 11, weight: 700, fill: '#fff' })));
    }
  }
  if (n.collapsed) g.append(button(n.cx, n.y + n.h - 13, '+', { 'data-act': 'expand', 'data-target': n.id }, `Expand ${n.label} here`));
  return g;
}

function path(points, r = 6) {
  let d = `M${points[0].x} ${points[0].y}`;
  for (let i = 1; i < points.length; i++) {
    const p = points[i], a = points[i - 1], b = points[i + 1];
    if (!b) { d += `L${p.x} ${p.y}`; break; }
    const l1 = Math.hypot(p.x - a.x, p.y - a.y), l2 = Math.hypot(b.x - p.x, b.y - p.y), q = Math.min(r, l1 / 2, l2 / 2);
    d += `L${p.x - ((p.x - a.x) / l1) * q} ${p.y - ((p.y - a.y) / l1) * q}Q${p.x} ${p.y} ${p.x + ((b.x - p.x) / l2) * q} ${p.y + ((b.y - p.y) / l2) * q}`;
  }
  return d;
}

function drawEdge(e) {
  const color = e.exception ? C.warnEdge : C.line;
  const d = path(e.points);
  const g = s('g', { class: 'edge', 'data-edge': e.id, tabindex: 0, role: 'button', 'aria-label': `Connection ${e.between.join('; ')}${e.label ? ', ' + e.label : ''}` },
    s('title', {}, document.createTextNode(e.between.join('\n'))),
    s('path', { d, fill: 'none', stroke: 'transparent', 'stroke-width': 14 }),
    s('path', { class: 'wire', d, fill: 'none', stroke: color, 'stroke-width': 1.7, 'marker-end': `url(#arrow-${e.exception ? 'x' : 'n'})`, 'stroke-dasharray': e.status === 'inferred' || e.status === 'unresolved' ? '6 4' : null }));
  return g;
}
function drawLabel(e) {
  if (!e.box) return null;
  return s('g', { class: 'elabel', 'data-edge': e.id }, s('rect', { x: e.box.x, y: e.box.y, width: e.box.w, height: e.box.h, rx: 3, fill: C.paper, 'fill-opacity': 0.93 }),
    e.lines.map((l, i) => text(l, e.box.x + e.box.w / 2, e.box.y + 12 + i * 13, { size: 11, fill: e.exception ? C.warn : C.ink })));
}

export function draw(L) {
  const root = s('g', { class: 'world', 'font-family': FONT });
  root.append(s('defs', {}, [['n', C.line], ['x', C.warnEdge]].map(([k, fill]) =>
    s('marker', { id: `arrow-${k}`, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 11, markerHeight: 11, markerUnits: 'userSpaceOnUse', orient: 'auto' }, s('path', { d: 'M0 1L10 5L0 9Z', fill })))));
  const heads = s('g', { class: 'lane-heads' });
  L.lanes.forEach((l, i) => {
    root.append(s('rect', { class: 'lane', 'data-lane': l.id, x: 0, y: l.y, width: L.width, height: l.h, fill: i % 2 ? C.paper : C.band, stroke: C.grid }));
    const g = s('g', { class: 'lane-head', 'data-lane-head': l.id }, s('rect', { x: 0, y: l.y, width: LANE_HEAD, height: l.h, fill: l.collapsed ? '#dfe6ee' : i % 2 ? '#f7f9fc' : '#eaf0f7', stroke: C.grid }));
    const lines = wrap(l.label, LANE_HEAD - 44, 14, 600);
    const top = l.y + l.h / 2 - (lines.length * 18 + (l.sub ? 14 : 0)) / 2 + 13;
    lines.forEach((t, k) => g.append(text(t, 12, top + k * 18, { size: 14, weight: 600, anchor: 'start', fill: l.kind === 'unassigned' ? C.warn : C.ink })));
    const sub = l.collapsed ? l.count ? `Collapsed · ${l.count} step${l.count > 1 ? 's' : ''}` : 'Collapsed' : l.kind === 'external' ? 'External' : l.status === 'unresolved' ? 'To be settled' : '';
    if (sub) g.append(text(sub, 12, top + lines.length * 18 - 2, { size: 11, anchor: 'start', fill: C.muted }));
    g.append(button(LANE_HEAD - 17, l.y + l.h / 2, l.collapsed ? '+' : '-', { 'data-act': 'lane', 'data-target': l.id }, `${l.collapsed ? 'Expand' : 'Collapse'} the ${l.label} lane`));
    heads.append(g);
  });
  for (const f of [...L.frames].sort((a, b) => a.depth - b.depth)) {
    const g = s('g', { class: 'frame', 'data-frame': f.id }, s('rect', { x: f.x, y: f.y, width: f.w, height: f.h, rx: 8, fill: f.exception ? '#f6a94a' : '#5b9be6', 'fill-opacity': 0.06, stroke: f.exception ? C.warnEdge : C.blue, 'stroke-opacity': 0.55, 'stroke-dasharray': '3 3' }));
    const label = wrap(f.label, Math.max(60, f.w - 66), 12, 600, 1)[0];
    const w = textWidth(label, 12, 600);
    g.append(text(label, f.x + 9, f.y + 16, { size: 12, weight: 600, anchor: 'start', fill: f.exception ? C.warn : C.blue, attrs: { 'data-node': f.id, class: 'frame-title' } }),
      button(f.x + w + 24, f.y + 12, '-', { 'data-act': 'collapse', 'data-target': f.id }, `Collapse ${f.label}`),
      button(f.x + w + 45, f.y + 12, 'open', { 'data-act': 'open', 'data-target': f.id }, `Open ${f.label} on its own`));
    root.append(g);
  }
  for (const t of L.trays) root.append(s('rect', { class: 'tray', 'data-id': t.id, x: t.x, y: t.y, width: t.w, height: t.h, rx: 9, fill: '#c9d2dd', 'fill-opacity': 0.55, stroke: C.boxEdge }));
  root.append(s('g', { class: 'edges' }, L.edges.map(drawEdge)), s('g', { class: 'nodes' }, L.nodes.map(drawNode)), s('g', { class: 'labels' }, L.edges.map(drawLabel)), heads);
  return root;
}

export function legend(x, y) {
  const g = s('g', { 'font-family': FONT });
  let cx = x;
  const item = (icon, label) => { g.append(icon(cx)); g.append(text(label, cx + 24, y + 4, { size: 11, anchor: 'start', fill: C.muted })); cx += textWidth(label, 11) + 48; };
  for (const k of ['confirmed', 'inferred', 'unresolved']) item((q) => badge(k, q + 10, y), STATUS[k][2]);
  item((q) => s('rect', { x: q + 1, y: y - 7, width: 18, height: 14, rx: 3, fill: C.fill, stroke: C.edge }), 'Stated in source');
  item((q) => s('rect', { x: q + 1, y: y - 7, width: 18, height: 14, rx: 3, fill: C.warnFill, stroke: C.warnEdge }), 'Exception path');
  item((q) => s('g', {}, s('rect', { x: q, y: y - 8, width: 22, height: 16, rx: 8, fill: C.purple }), text('n?', q + 11, y + 4, { size: 10, weight: 700, fill: '#fff' })), 'Open questions');
  return { g, width: cx - x };
}
