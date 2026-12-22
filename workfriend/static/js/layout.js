// Geometry for one projected view. Knows nothing about the process model.
//   1. dagre ranks each scope, so expanded subprocesses get columns of their own;
//   2. ranks become columns, lanes become bands, clashes become extra rows;
//   3. libavoid routes connectors around every box;
//   4. labels go to the nearest free spot along their route.
import * as dagre from '../vendor/dagre.js';
import { AvoidLib } from '../vendor/libavoid.js';

let Avoid;
export async function loadRouter(wasmUrl) {
  await AvoidLib.load(wasmUrl);
  Avoid = AvoidLib.getInstance();
}

export const FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif";
export const LANE_HEAD = 148;
const SMALL = 11, LH_SMALL = 14, LH = 17, BODY = 13.5;

let ctx;
const cache = new Map();
export function textWidth(text, size, weight = 400) {
  const key = `${size}|${weight}|${text}`;
  if (cache.has(key)) return cache.get(key);
  let w;
  if (typeof document === 'undefined') w = text.length * size * 0.56;
  else {
    ctx ||= document.createElement('canvas').getContext('2d');
    ctx.font = `${weight} ${size}px ${FONT}`;
    w = ctx.measureText(text).width;
  }
  cache.set(key, w);
  return w;
}

export function wrap(text, width, size, weight = 400, max = 99) {
  const lines = [];
  let cur = '';
  const push = () => { if (cur) lines.push(cur); cur = ''; };
  for (let word of String(text).split(/\s+/).filter(Boolean)) {
    while (textWidth(word, size, weight) > width) { // break unbroken strings rather than overflow
      push();
      let n = word.length - 1;
      while (n > 1 && textWidth(word.slice(0, n), size, weight) > width) n--;
      lines.push(word.slice(0, n));
      word = word.slice(n);
    }
    const next = cur ? `${cur} ${word}` : word;
    if (textWidth(next, size, weight) > width) { push(); cur = word; } else cur = next;
  }
  push();
  if (lines.length > max) {
    lines.length = max;
    while (textWidth(lines[max - 1] + '…', size, weight) > width) lines[max - 1] = lines[max - 1].slice(0, -1);
    lines[max - 1] += '…';
  }
  return lines;
}

// Decides size and text blocks of one box: rows of {text,size,weight,tone}.
function measure(n, lanesOn) {
  const rows = [];
  const add = (text, width, o = {}) => {
    const size = o.size || BODY, weight = o.weight || 400;
    for (const line of wrap(text, width, size, weight, o.max)) rows.push({ text: line, size, weight, tone: o.tone, lh: o.lh || (size > 12 ? LH : LH_SMALL) });
  };
  const small = (text, width, tone = 'muted', max = 2) => add(text, width, { size: SMALL, tone, max });
  const height = () => rows.reduce((a, r) => a + r.lh, 0);
  if (n.kind === 'decision') {
    let w = 176, h;
    for (; ; w += 16) {
      rows.length = 0;
      add(n.label, w * 0.6, { size: 12.5, lh: 15 });
      if (!lanesOn) small(n.role || 'Owner not known', w * 0.5, n.role ? 'muted' : 'warn', 1);
      h = Math.max(84, (height() + 6) / (1 - 0.62));
      if (h <= 128 || w >= 260) break;
    }
    return { w, h, rows };
  }
  if (n.kind === 'start' || n.kind === 'end') {
    add(n.label, 124);
    if (!lanesOn && n.role) small(n.role, 124, 'muted', 1);
    return { w: 156, h: Math.max(44, height() + 18), rows };
  }
  if (n.kind === 'external') {
    small(n.way === 'in' ? 'From' : 'To', 130);
    add(n.label, 130, { size: 12, lh: 15, max: 3 });
    small(n.sub, 130);
    return { w: 156, h: height() + 16, rows };
  }
  if (n.kind === 'port') {
    add(n.label, 144, { size: 12, lh: 15, weight: 600, max: 4 });
    small(n.sub, 144);
    return { w: 168, h: Math.max(48, height() + 16), rows };
  }
  const big = n.kind === 'subprocess' && n.collapsed;
  const w = big ? (lanesOn ? 196 : 256) : 172;
  const inner = w - 28;
  add(n.label, inner, { weight: big ? 600 : 400, size: big && !lanesOn ? 16 : BODY, lh: big && !lanesOn ? 21 : LH });
  if (big) {
    if (n.summary) small(n.summary, inner, 'muted', lanesOn ? 3 : 4);
    if (n.outcome && !lanesOn) small(`Outcome: ${n.outcome}`, inner, 'strong');
    small(`${n.count} step${n.count === 1 ? '' : 's'} · ${(n.roles || []).join(', ')}`, inner, 'muted', 3);
  } else if (!lanesOn) small(n.role || 'Owner not known', inner, n.role ? 'muted' : 'warn', 1);
  if (n.inputs?.length) small(`In: ${n.inputs.join(', ')}`, inner, 'muted', 3);
  if (n.outputs?.length) small(`Out: ${n.outputs.join(', ')}`, inner, 'muted', 3);
  if (n.systems?.length) small(`▤ ${n.systems.join(', ')}`, inner, 'system', 2);
  if (n.hidden_exceptions) small(`${n.hidden_exceptions} exception path${n.hidden_exceptions > 1 ? 's' : ''} hidden`, inner, 'warn');
  return { w, h: Math.max(52, height() + 22 + (big ? 16 : 0)), rows };
}

export function layout(graph) {
  const lanesOn = graph.lanes.length > 0;
  const lanes = lanesOn ? graph.lanes.map((l) => ({ ...l })) : [{ id: null, label: '', bare: true }];
  const laneIx = new Map(lanes.map((l, i) => [l.id, i]));

  // Black-boxed lanes contribute one block per contiguous stretch of hidden work.
  const V = [];
  for (const n of graph.nodes) {
    if (n.kind === 'lanebox') {
      for (const p of n.ports) V.push({ ...p, kind: 'port', box: n.id, label: p.label, question_ids: [] });
    } else V.push({ ...n });
  }
  for (const v of V) { Object.assign(v, measure(v, lanesOn)); v.lane = laneIx.get(v.lane_id ?? null) ?? 0; }
  const byId = new Map(V.map((v) => [v.id, v]));
  const boxes = new Map(graph.containers.map((c) => [c.id, { ...c, members: [] }]));
  const parentOf = (id) => (byId.get(id) || boxes.get(id)).parent ?? null;
  const E = graph.edges.map((e) => ({ ...e, s: byId.get(e.source_port || e.source), t: byId.get(e.target_port || e.target) }))
    .filter((e) => e.s && e.t && e.s !== e.t);

  // ---- columns
  function lift(id, scope) {
    let cur = id;
    while (cur != null && parentOf(cur) !== scope) cur = parentOf(cur);
    return cur;
  }
  function place(scope, col) {
    const kids = [...V.filter((v) => (v.parent ?? null) === scope), ...[...boxes.values()].filter((b) => (b.parent ?? null) === scope)]
      .sort((a, b) => a.order - b.order);
    if (!kids.length) return col;
    const g = new dagre.Graph();
    g.setGraph({ rankdir: 'LR', ranksep: 10, nodesep: 10, edgesep: 1 });
    g.setDefaultEdgeLabel(() => ({}));
    for (const k of kids) g.setNode(k.id, { width: 10, height: 10 });
    for (const e of E) {
      const a = lift(e.s.id, scope), b = lift(e.t.id, scope);
      if (a == null || b == null || a === b) continue;
      const w = e.exception ? 1 : 4, old = g.edge(a, b);
      g.setEdge(a, b, { weight: (old?.weight || 0) + w, minlen: 1 });
    }
    dagre.layout(g);
    const ranks = [...new Set(kids.map((k) => Math.round(g.node(k.id).x)))].sort((a, b) => a - b);
    for (const r of ranks) {
      const here = kids.filter((k) => Math.round(g.node(k.id).x) === r);
      const simple = here.filter((k) => byId.has(k.id));
      for (const k of simple) { k.col = col; k.rankY = g.node(k.id).y; }
      if (simple.length) col++;
      for (const k of here.filter((x) => boxes.has(x.id))) {
        k.c0 = col;
        col = Math.max(col + 1, place(k.id, col));
        k.c1 = col - 1;
      }
    }
    return col;
  }
  const nCols = place(null, 0);

  // ---- rows inside each lane; the main path keeps the first row
  lanes.forEach((lane, li) => {
    const mine = V.filter((v) => v.lane === li);
    const hasMain = mine.some((v) => !v.exception);
    lane.rows = 1;
    for (let c = 0; c < nCols; c++) {
      let row = 0;
      for (const v of mine.filter((x) => x.col === c).sort((a, b) => (a.exception - b.exception) || a.rankY - b.rankY || a.order - b.order)) {
        if (v.exception && hasMain && row === 0 && v.kind !== 'port') row = 1;
        v.row = row++;
      }
      lane.rows = Math.max(lane.rows, row);
    }
    lane.rowH = Array.from({ length: lane.rows }, (_, r) => Math.max(0, ...mine.filter((v) => v.row === r).map((v) => v.h)));
  });

  // ---- frames of expanded subprocesses
  const inside = (id, box) => { let p = parentOf(id); while (p != null) { if (p === box) return true; p = parentOf(p); } return false; };
  const frames = [];
  for (const b of boxes.values()) {
    const own = V.filter((v) => inside(v.id, b.id));
    const shown = own.filter((v) => v.kind !== 'port');
    if (!shown.length) continue;
    b.l0 = Math.min(...shown.map((v) => v.lane)); b.l1 = Math.max(...shown.map((v) => v.lane));
    b.v0 = Math.min(...shown.map((v) => v.col)); b.v1 = Math.max(...shown.map((v) => v.col));
    frames.push(b);
  }
  for (const f of frames) {
    f.depth = frames.filter((o) => o !== f && inside(f.id, o.id)).length;
    f.top = frames.filter((o) => o !== f && inside(f.id, o.id) && o.l0 === f.l0).length;
  }
  // How many frames sit within f and share its bottom lane / left / right column: they need nested padding.
  const nest = (f, same) => { const kids = frames.filter((o) => o !== f && inside(o.id, f.id) && same(o)); return kids.length ? 1 + Math.max(...kids.map((o) => nest(o, same))) : 0; };
  for (const f of frames) {
    f.padB = nest(f, (o) => o.l1 === f.l1);
    f.padL = nest(f, (o) => o.v0 === f.v0);
    f.padR = nest(f, (o) => o.v1 === f.v1);
  }

  // ---- y
  const ROW_GAP = 34;
  let y = lanesOn ? 0 : 10;
  lanes.forEach((lane, li) => {
    const heads = Math.max(0, ...frames.filter((f) => f.l0 === li).map((f) => f.top + 1));
    const feet = Math.max(0, ...frames.filter((f) => f.l1 === li).map((f) => f.padB + 1));
    lane.y = y;
    lane.padT = (lane.collapsed ? 16 : 24) + heads * 25;
    let cy = y + lane.padT;
    const need = lane.bare ? 0 : wrap(lane.label, LANE_HEAD - 44, 14, 600).length * 18 + 52;
    const rowsH = lane.rowH.reduce((a, b) => a + b, 0) + ROW_GAP * (lane.rows - 1);
    const extra = Math.max(0, need - lane.padT - rowsH - 16);
    cy += extra / 2;
    lane.rowY = lane.rowH.map((h) => { const c = cy + h / 2; cy += h + ROW_GAP; return c; });
    cy += extra / 2;
    y = cy - ROW_GAP + (lane.collapsed ? 16 : 26) + feet * 9;
    lane.h = y - lane.y;
  });
  const bottom = y;

  // ---- x; a gap grows with the labels and vertical connectors it has to hold
  for (const e of E) {
    e.lines = e.label ? wrap(e.label, 104, SMALL, 400, 4) : [];
    e.lw = e.lines.length ? Math.max(...e.lines.map((l) => textWidth(l, SMALL))) + 8 : 0;
    e.lh = e.lines.length * 13 + 4;
  }
  const colW = Array.from({ length: nCols }, (_, c) => Math.max(60, ...V.filter((v) => v.col === c).map((v) => v.w)));
  const x0 = (lanesOn ? LANE_HEAD : 0) + 26;
  const colX = [];
  let x = x0;
  for (let c = 0; c < nCols; c++) {
    x += 11 * Math.max(0, ...frames.filter((f) => f.v0 === c).map((f) => f.padL + 1));
    colX[c] = x;
    x += colW[c] + 11 * Math.max(0, ...frames.filter((f) => f.v1 === c).map((f) => f.padR + 1));
    if (c < nCols - 1) {
      const out = E.filter((e) => e.s.col === c && e.t.col > c);
      const label = Math.max(0, ...out.map((e) => e.lw));
      const verticals = E.filter((e) => Math.min(e.s.col, e.t.col) <= c && Math.max(e.s.col, e.t.col) > c && (e.s.lane !== e.t.lane || e.s.row !== e.t.row)).length;
      x += Math.max(44, label ? label + 26 : 0) + Math.min(5, Math.max(0, verticals - 1)) * 9;
    }
  }
  const width = x + 26;
  for (const v of V) {
    v.cx = colX[v.col] + colW[v.col] / 2;
    v.cy = lanes[v.lane].rowY[v.row];
    v.x = v.cx - v.w / 2; v.y = v.cy - v.h / 2;
  }
  for (const f of frames) {
    f.x = colX[f.v0] - 11 * (f.padL + 1);
    f.x2 = colX[f.v1] + colW[f.v1] + 11 * (f.padR + 1);
    f.y = lanes[f.l0].y + 7 + f.top * 25;
    f.y2 = lanes[f.l1].y + lanes[f.l1].h - 7 - 9 * Math.max(0, frames.filter((o) => o !== f && inside(f.id, o.id) && o.l1 === f.l1).length);
    f.w = f.x2 - f.x; f.h = f.y2 - f.y;
  }
  const trays = lanes.map((l, i) => {
    const mine = V.filter((v) => v.lane === i && v.kind === 'port');
    if (!mine.length) return null;
    const a = Math.min(...mine.map((v) => v.x)) - 9, b = Math.max(...mine.map((v) => v.x + v.w)) + 9;
    const t = Math.min(...mine.map((v) => v.y)) - 7, u = Math.max(...mine.map((v) => v.y + v.h)) + 7;
    return { id: mine[0].box, x: a, y: t, w: b - a, h: u - t };
  }).filter(Boolean);

  route(V, E);
  placeLabels(V, E, frames);

  let minY = 0, maxY = bottom, maxX = width, minX = 0;
  for (const e of E) for (const p of e.points) {
    minY = Math.min(minY, p.y - 12); maxY = Math.max(maxY, p.y + 12); maxX = Math.max(maxX, p.x + 12); minX = Math.min(minX, p.x - 12);
  }
  return { nodes: V, edges: E, lanes: lanesOn ? lanes : [], frames, trays, width: maxX, contentWidth: maxX, height: maxY, minX, minY };
}

// ---- connector routing
function sides(e, isMain, taken) {
  const { s, t } = e, dy = t.cy - s.cy, sameRow = Math.abs(dy) < 2;
  const vert = dy > 0 ? 'bottom' : 'top';
  if (t.col === s.col) return [vert, dy > 0 ? 'top' : 'bottom'];
  if (t.col > s.col) {
    let out = 'right';
    if (s.kind === 'decision' && !isMain) out = sameRow ? (taken.top <= taken.bottom ? 'top' : 'bottom') : vert;
    return [out, 'left'];
  }
  if (sameRow) return ['bottom', 'bottom'];
  return dy < 0 ? ['left', 'bottom'] : ['bottom', 'top'];
}

function route(V, E) {
  if (!E.length) return;
  const D = Avoid.ConnDirFlag, P = Avoid.RoutingParameter, O = Avoid.RoutingOption;
  const dir = { top: D.ConnDirUp, bottom: D.ConnDirDown, left: D.ConnDirLeft, right: D.ConnDirRight };
  const slots = new Map();
  const use = (v, side, e, end) => { const k = `${v.id}|${side}`; if (!slots.has(k)) slots.set(k, { v, side, list: [] }); slots.get(k).list.push({ e, end }); };

  for (const v of V) {
    const outs = E.filter((e) => e.s === v);
    // One forward outcome leaves a decision to the right: the main path if there is one, else the nearest.
    const ahead = outs.filter((e) => e.t.col > v.col).sort((a, b) => (a.exception - b.exception) || Math.abs(a.t.cy - v.cy) - Math.abs(b.t.cy - v.cy) || a.t.col - b.t.col);
    const taken = { top: 0, bottom: 0, left: 0, right: 0 };
    // Same-row outcomes choose last, so they take whichever tip is still free.
    for (const e of [...outs].sort((a, b) => (Math.abs(a.t.cy - v.cy) < 2) - (Math.abs(b.t.cy - v.cy) < 2))) { [e.so, e.ti] = sides(e, ahead[0] === e, taken); taken[e.so]++; }
  }
  for (const e of E) { use(e.s, e.so, e, 's'); use(e.t, e.ti, e, 't'); }

  for (const { v, side, list } of slots.values()) {
    const horiz = side === 'left' || side === 'right';
    const pos = (it) => { const o = it.end === 's' ? it.e.t : it.e.s; return horiz ? o.cy + (it.end === 's' && side === 'left' ? 1e4 : 0) : o.cx; };
    list.sort((a, b) => pos(a) - pos(b));
    const tip = v.kind === 'decision';
    const centre = horiz ? v.cy : v.cx;
    // Keep the straight-through connector in the middle; spread the rest to either side of it.
    let mid = list.findIndex((it) => Math.abs(pos(it) - centre) < 2 && !it.e.exception);
    if (mid < 0) mid = list.length === 1 ? 0 : (list.length - 1) / 2;
    const span = (horiz ? v.h : v.w) * 0.36, step = Math.min(horiz ? 13 : 26, span / Math.max(1, mid, list.length - 1 - mid));
    list.forEach((it, i) => {
      const off = ((i - mid) * (tip ? 6 : step)) / (horiz ? v.h : v.w); // libavoid needs distinct pins, even on a tip
      it.e[it.end === 's' ? 'pinS' : 'pinT'] = {
        x: side === 'left' ? 0 : side === 'right' ? 1 : 0.5 + off,
        y: side === 'top' ? 0 : side === 'bottom' ? 1 : 0.5 + off, directions: dir[side],
      };
    });
  }

  const router = new Avoid.Router(Avoid.RouterFlag.OrthogonalRouting);
  try {
    router.setRoutingParameter(P.shapeBufferDistance, 11);
    router.setRoutingParameter(P.idealNudgingDistance, 9);
    router.setRoutingParameter(P.segmentPenalty, 60);
    router.setRoutingParameter(P.crossingPenalty, 90);
    router.setRoutingParameter(P.fixedSharedPathPenalty, 110);
    router.setRoutingOption(O.nudgeOrthogonalTouchingColinearSegments, true);
    router.setRoutingOption(O.penaliseOrthogonalSharedPathsAtConnEnds, true);
    const shapes = new Map(V.map((v) => [v.id, router.addShape({ x: v.x, y: v.y, width: v.w, height: v.h })]));
    let cls = 1;
    for (const e of E) {
      const a = cls++, b = cls++;
      shapes.get(e.s.id).addPin({ classId: a, ...e.pinS });
      shapes.get(e.t.id).addPin({ classId: b, ...e.pinT });
      e.conn = router.addConnector({ shape: shapes.get(e.s.id), pin: a }, { shape: shapes.get(e.t.id), pin: b });
    }
    router.processTransaction();
    for (const e of E) { e.points = tidy(e.conn.displayRoute().map((p) => ({ x: p.x, y: p.y }))); delete e.conn; }
  } finally { router.delete(); }
}

function tidy(pts) {
  const out = [];
  for (const p of pts) {
    const a = out[out.length - 1], b = out[out.length - 2];
    if (a && Math.abs(a.x - p.x) < 0.5 && Math.abs(a.y - p.y) < 0.5) continue;
    if (a && b && ((Math.abs(a.x - b.x) < 0.5 && Math.abs(p.x - a.x) < 0.5) || (Math.abs(a.y - b.y) < 0.5 && Math.abs(p.y - a.y) < 0.5))) out.pop();
    out.push(p);
  }
  return out;
}

// ---- labels
export const overlap = (a, b, m = 0) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) + m) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) + m);

function placeLabels(V, E, frames) {
  const segs = [];
  for (const e of E) for (let i = 1; i < e.points.length; i++) {
    const p = e.points[i - 1], q = e.points[i];
    segs.push({ e, x: Math.min(p.x, q.x), y: Math.min(p.y, q.y), w: Math.abs(p.x - q.x), h: Math.abs(p.y - q.y) });
  }
  const placed = [];
  const titles = frames.map((f) => ({ x: f.x, y: f.y, w: Math.min(f.w, textWidth(f.label, 12, 600) + 70), h: 22 }));
  for (const e of [...E].filter((x) => x.lines.length).sort((a, b) => length(a) - length(b))) {
    let best = null, along = 0;
    for (let i = 1; i < e.points.length; i++) {
      const p = e.points[i - 1], q = e.points[i], len = Math.abs(p.x - q.x) + Math.abs(p.y - q.y);
      const horiz = Math.abs(p.y - q.y) < 0.5;
      const steps = Math.max(1, Math.floor(len / 8));
      for (let k = 0; k <= steps; k++) {
        const f = k / steps, cx = p.x + (q.x - p.x) * f, cy = p.y + (q.y - p.y) * f;
        // On the line, or beside it when the line is too short to carry the text.
        const spots = horiz ? [[0, 0, 0], [0, -e.lh / 2 - 3, 12], [0, e.lh / 2 + 3, 14]] : [[0, 0, 0], [e.lw / 2 + 4, 0, 10], [-e.lw / 2 - 4, 0, 12]];
        for (const [dx, dy, extra] of spots) {
          const r = { x: cx + dx - e.lw / 2, y: cy + dy - e.lh / 2, w: e.lw, h: e.lh };
          let cost = extra + (along + len * f) * 0.12;
          for (const v of V) if (overlap(r, v, 3)) cost += v.kind === 'decision' && overlap(r, core(v)) === 0 ? 60 : 900;
          for (const o of placed) if (overlap(r, o, 2)) cost += 900;
          for (const t of titles) if (overlap(r, t)) cost += 200;
          for (const s of segs) if (s.e !== e && overlap(r, { ...s, w: s.w + 1, h: s.h + 1 })) cost += 45;
          const ends = [e.points[0], e.points[e.points.length - 1]];
          for (const z of ends) if (overlap(r, { x: z.x - 6, y: z.y - 6, w: 12, h: 12 })) cost += 40;
          if (!best || cost < best.cost) best = { ...r, cost };
        }
      }
      along += len;
    }
    e.box = best;
    placed.push(best);
  }
}
const length = (e) => e.points.reduce((a, p, i) => (i ? a + Math.abs(p.x - e.points[i - 1].x) + Math.abs(p.y - e.points[i - 1].y) : 0), 0);
const core = (v) => ({ x: v.cx - v.w * 0.33, y: v.cy - v.h * 0.33, w: v.w * 0.66, h: v.h * 0.66 });
