// Legibility measured, not eyeballed: nothing overlaps and connectors stay off boxes, in many views.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boot, loadSample, answerAll } from './harness.mjs';

// Runs in the page. Returns a list of faults for one view.
async function inspect({ view, relabel }) {
  const { layout, overlap, textWidth } = await import('/static/js/layout.js');
  const pid = location.hash.slice(1);
  const post = (p, b) => fetch(`/api/projects/${pid}${p}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }).then((r) => r.json());
  if (view.preset && view.preset !== 'custom') view = { ...(await post('/preset', { preset: view.preset, role_id: view.role })), ...view.patch };
  const g = await post('/graph', view);
  if (relabel) { for (const n of g.nodes) n.label = `${n.label} including checks agreed with the regional operations manager`; for (const e of g.edges) if (e.label) e.label += ' subject to written approval'; }
  const L = layout(g), out = [];
  const each = (a, f) => a.forEach((x, i) => a.slice(i + 1).forEach((y) => f(x, y)));
  each(L.nodes, (a, b) => { if (overlap(a, b)) out.push(`boxes ${a.id} / ${b.id}`); });
  const labels = L.edges.filter((e) => e.box);
  each(labels, (a, b) => { if (overlap(a.box, b.box) > 6) out.push(`labels ${a.label} / ${b.label}`); });
  for (const e of labels) for (const n of L.nodes) {
    const core = n.kind === 'decision' ? { x: n.x + n.w * 0.2, y: n.y + n.h * 0.2, w: n.w * 0.6, h: n.h * 0.6 } : n;
    if (overlap(e.box, core) > 6) out.push(`label "${e.label}" on ${n.id}`);
  }
  for (const n of L.nodes) {
    const lane = L.lanes[n.lane];
    if (lane && (n.y < lane.y || n.y + n.h > lane.y + lane.h)) out.push(`${n.id} outside its lane`);
    const tall = n.rows.reduce((a, r) => a + r.lh, 0);
    if (tall > n.h) out.push(`text too tall in ${n.id}`);
    for (const r of n.rows) if (textWidth(r.text, r.size, r.weight) > n.w - 8) out.push(`text too wide in ${n.id}: ${r.text}`);
  }
  for (const e of L.edges) for (let i = 1; i < e.points.length; i++) {
    const p = e.points[i - 1], q = e.points[i];
    if (Math.abs(p.x - q.x) > 0.6 && Math.abs(p.y - q.y) > 0.6) out.push(`diagonal ${e.between[0]}`);
    const s = { x: Math.min(p.x, q.x), y: Math.min(p.y, q.y), w: Math.abs(p.x - q.x) || 0.1, h: Math.abs(p.y - q.y) || 0.1 };
    for (const n of L.nodes) if (overlap(s, { x: n.x + 2, y: n.y + 2, w: n.w - 4, h: n.h - 4 })) out.push(`connector ${e.between[0]} crosses ${n.id}`);
  }
  for (const f of L.frames) for (const n of L.nodes) { // a frame holds its own members only
    let c = n.parent, mine = false; while (c) { if (c === f.id) mine = true; c = g.containers.find((x) => x.id === c)?.parent; }
    if (!mine && n.kind !== 'port' && overlap(f, n)) out.push(`${n.id} drawn inside ${f.id}`);
  }
  return { faults: [...new Set(out)], nodes: L.nodes.length };
}

const COMPOSITES = ['receive-order', 'check-credit', 'fulfil-order', 'resolve-shortage', 'pick-and-pack', 'dispatch-order', 'receive-payment'];
const ROLES = ['customer', 'sales', 'finance', 'warehouse', 'dispatch'];
let seed = 7;
const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
const some = (xs, p) => xs.filter(() => rnd() < p);

test('no overlaps in any view', async (t) => {
  const { page, stop } = await boot();
  try {
    await loadSample(page);
    const views = [{ preset: 'executive' }, { preset: 'operational' }, { preset: 'detailed' }, ...ROLES.slice(1).map((role) => ({ preset: 'department', role })),
      { preset: 'operational', patch: { collapsed_roles: ['finance', 'sales'], expanded: ['receive-order', 'fulfil-order', 'receive-payment', 'pick-and-pack'] } }];
    const run = async (name, list, relabel) => {
      const bad = [];
      for (const view of list) { const r = await page.evaluate(inspect, { view, relabel }); if (r.faults.length) bad.push({ view: JSON.stringify(view), faults: r.faults }); }
      assert.deepEqual(bad, [], name);
    };
    await t.test('draft model, presets', () => run('draft', views));
    await answerAll(page);
    await t.test('clarified model, presets', () => run('clarified', views));
    await t.test('clarified model, long labels', () => run('long', views, true));
    await t.test('80 random combinations of drill-down, expansion and black-boxing', () => run('random', Array.from({ length: 80 }, () => ({
      preset: 'custom', scope_id: rnd() < 0.3 ? COMPOSITES[Math.floor(rnd() * 7)] : null, expanded: some(COMPOSITES, 0.55), show_lanes: rnd() < 0.8, collapsed_roles: some(ROLES, 0.3),
      collapsed_groups: some(['Office', 'Operations'], 0.2), show_exceptions: rnd() < 0.75, show_detail: rnd() < 0.5, show_systems: rnd() < 0.5 }))));
  } finally { await stop(); }
});
