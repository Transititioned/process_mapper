// Map tab: semantic zoom (what is shown), lanes, selection and the toolbar around the canvas.
import { h, check, select, toast, promptBox } from './dom.js';
import { S, api, command, refreshGraph, rerender, saveView, node, kids, ancestors } from './store.js';
import * as canvas from './canvas.js';
import { inspector } from './inspector.js';
import { viewName } from './export.js';

let holder = null, pending = null;

// Every change of view goes through here. The process itself is never touched.
export async function setView(patch, { fit = false, keep } = {}) {
  const pos = keep && canvas.screenPos(keep);
  S.view = { ...S.view, preset: 'custom', ...patch };
  if (fit) S.view.viewport = null;
  try { await refreshGraph(); } catch (e) { toast(e.message, true); return; }
  pending = keep ? { id: keep, pos } : null;
  saveView();
  rerender();
}
export async function preset(name, role) {
  const v = await api('POST', `/projects/${S.project.id}/preset`, { preset: name, role_id: role || null });
  await setView(v, { fit: true });
}
const toggled = (list, x, on) => (on ? [...new Set([...list, x])] : list.filter((i) => i !== x));
export const expand = (id, on = true) => setView({ expanded: toggled(S.view.expanded, id, on) }, { keep: id });
export const open = (id) => { S.sel = null; S.multi = []; return setView({ scope_id: id }, { fit: true }); };
export function lane(id) {
  const g = id.startsWith('group:') ? id.slice(6) : null;
  const l = S.graph.lanes.find((x) => x.id === id);
  if (g) return setView({ collapsed_groups: S.view.collapsed_groups.filter((x) => x !== g) }, { keep: `lane:${id}` });
  return setView({ collapsed_roles: toggled(S.view.collapsed_roles, id, !l.collapsed) });
}

// Bring an item on screen from anywhere: opens what hides it, and nothing else.
export async function reveal(id) {
  const m = S.project.model;
  const e = m.edges.find((x) => x.id === id);
  const ids = e ? [e.source, e.target] : [id];
  if (!ids.every(node)) return toast('This item is not drawn on the map.');
  const v = S.view, up = ids.flatMap(ancestors);
  const inScope = !v.scope_id || ids.every((i) => ancestors(i).includes(v.scope_id));
  const roles = ids.map((i) => node(i).role_id || 'unassigned');
  const hidden = ids.some((i) => [i, ...ancestors(i)].some((x) => node(x).exception)) || e?.kind === 'exception';
  S.tab = 'map'; S.multi = [];
  S.sel = { kind: e ? 'edge' : 'node', id };
  const self = ids.filter((i) => v.expanded.includes(i));
  await setView({ expanded: [...new Set([...v.expanded, ...up])].filter((x) => !self.includes(x)), scope_id: inScope ? v.scope_id : null, show_exceptions: v.show_exceptions || hidden,
    collapsed_roles: v.collapsed_roles.filter((r) => !roles.includes(r)), collapsed_groups: v.collapsed_groups.filter((g) => !m.roles.some((r) => r.group === g && roles.includes(r.id))) });
  canvas.centre(ids[0]);
}

function click(target, ev) {
  const act = target.closest('[data-act]');
  if (act) {
    const id = act.dataset.target;
    return { expand: () => expand(id), collapse: () => expand(id, false), open: () => open(id), lane: () => lane(id) }[act.dataset.act]();
  }
  const n = target.closest('.node, .tray'), edge = target.closest('[data-edge]'), title = target.closest('.frame-title');
  if (S.connect && n?.dataset.node) return finishConnect(n.dataset.node);
  if (n && ev.shiftKey && n.dataset.node) {
    S.multi = toggled(S.multi.length ? S.multi : S.sel?.kind === 'node' ? [S.sel.id] : [], n.dataset.node, !S.multi.includes(n.dataset.node));
    S.sel = null;
  } else {
    S.multi = [];
    S.sel = title ? { kind: 'node', id: title.dataset.node } : edge ? { kind: 'edge', id: edge.dataset.edge }
      : n ? (n.dataset.id.startsWith('lane:') ? { kind: 'lane', id: n.dataset.id } : { kind: 'node', id: n.dataset.node }) : null;
  }
  paintSide();
}
function dblclick(target) {
  if (target.closest('[data-act]')) return;
  const n = target.closest('.node');
  if (!n) return;
  if (n.dataset.id.startsWith('lane:')) return lane(n.dataset.id.slice(5));
  if (n.dataset.id.startsWith('ext-')) return reveal(n.dataset.node);
  if (kids(n.dataset.node).length) open(n.dataset.node);
}
async function finishConnect(target) {
  const source = S.connect; S.connect = null;
  const isDecision = node(source).type === 'decision';
  const label = isDecision ? await promptBox('Name this outcome', 'Outcome', 'Yes') : '';
  if (isDecision && !label) return rerender();
  command({ op: 'add_edge', source, target, label });
}

// ---------- chrome
export function mapPage() {
  holder ||= canvas.mount({ click, dblclick });
  const g = S.graph, v = S.view, m = S.project.model;
  if (!g) return h('div', { class: 'page' }, h('div', { class: 'inner notice warn' }, 'There is no process to draw yet. Start with the source text.'));
  const P = (name, label) => h('button', { 'data-preset': name, class: v.base_preset === name ? 'on' : '', 'aria-pressed': v.base_preset === name, onclick: () => preset(name) }, label);
  const crumbs = g.breadcrumbs.map((c, i) => [i ? h('span', { class: 'muted' }, '›') : null, i === g.breadcrumbs.length - 1 ? h('span', { 'aria-current': 'page' }, c.label) : h('button', { class: 'link', onclick: () => open(c.id) }, c.label)]);
  const composite = m.nodes.filter((n) => kids(n.id).length).map((n) => n.id);
  const bar = h('div', { class: 'bar' },
    h('div', { class: 'seg', role: 'group', 'aria-label': 'Level of detail' }, P('executive', 'Executive'), P('operational', 'Cross-functional'), P('department', 'Department'), P('detailed', 'Detailed')),
    v.base_preset === 'department' ? select(m.roles.filter((r) => r.kind === 'internal').map((r) => [r.id, r.name]), v.focus_role_id, (r) => preset('department', r), { 'aria-label': 'Department', style: 'width:auto' }) : null,
    h('nav', { class: 'crumbs grow', 'aria-label': 'Breadcrumb', 'data-testid': 'crumbs' }, crumbs, g.scope_id ? h('button', { class: 'small', onclick: () => open(g.breadcrumbs[g.breadcrumbs.length - 2].id) }, 'Up a level') : null),
    g.provisional ? h('span', { class: 'pill provisional', 'data-testid': 'provisional' }, g.unresolved_questions ? `Provisional: ${g.unresolved_questions} unresolved` : 'Provisional: some items inferred') : pillOk(),
    S.present ? h('button', { onclick: () => present(false) }, 'Exit presentation') : null);

  const tree = (parent) => h('ul', { class: 'tree' }, kids(parent).map((n) => {
    const comp = kids(n.id).length > 0, on = v.expanded.includes(n.id);
    return h('li', {}, h('div', { class: 't' }, comp ? h('button', { 'aria-label': `${on ? 'Collapse' : 'Expand'} ${n.label}`, 'aria-expanded': on, 'data-tree': n.id, onclick: () => expand(n.id, !on) }, on ? '−' : '+') : h('span', { style: 'width:20px' }),
      h('button', { class: 'lbl', title: n.label, style: comp ? 'font-weight:600' : n.exception ? 'color:var(--warn)' : '', onclick: () => reveal(n.id) }, n.label),
      comp ? h('button', { title: `Open ${n.label} on its own`, 'aria-label': `Open ${n.label} on its own`, onclick: () => open(n.id) }, '⤢') : null), comp && on ? tree(n.id) : null);
  }));
  const groups = [...new Set(m.roles.map((r) => r.group).filter(Boolean))];
  const roleRow = (id, name) => { const off = v.collapsed_roles.includes(id); return check(name, !off, (on) => setView({ collapsed_roles: toggled(v.collapsed_roles, id, !on), show_lanes: true }), { 'data-lane-toggle': id }); };
  const inGroup = (x) => m.roles.filter((r) => (r.group || null) === x);
  const side = h('aside', { class: 'side', 'aria-label': 'View options' },
    h('h3', {}, 'Show'), check('Lanes', v.show_lanes, (on) => setView({ show_lanes: on }, { fit: true })), check('Exception paths', v.show_exceptions, (on) => setView({ show_exceptions: on })), check('Systems', v.show_systems, (on) => setView({ show_systems: on })), check('Inputs and outputs', v.show_detail, (on) => setView({ show_detail: on })),
    h('h3', {}, 'Lanes shown in full'), inGroup(null).map((r) => roleRow(r.id, r.name)),
    groups.map((x) => { const off = v.collapsed_groups.includes(x); return h('div', {}, h('div', { class: 'row', style: 'margin-top:5px' }, h('strong', { class: 'grow' }, x), h('button', { class: 'small', 'data-group-toggle': x, onclick: () => setView({ collapsed_groups: toggled(v.collapsed_groups, x, !off), show_lanes: true }) }, off ? 'Split' : 'Merge')), off ? h('div', { class: 'small muted' }, 'Merged into one lane') : inGroup(x).map((r) => roleRow(r.id, r.name))); }),
    h('h3', {}, 'Subprocesses'), h('div', { class: 'row', style: 'margin-bottom:5px' }, h('button', { class: 'small', onclick: () => setView({ expanded: composite }) }, 'Expand all'), h('button', { class: 'small', onclick: () => setView({ expanded: [] }, { fit: true }) }, 'Collapse all')), tree(null));

  const note = h('div', { class: 'viewnote', 'data-testid': 'view-note' }, `Level ${g.level}. ${viewName()}.`, g.hidden_exception_count ? ` ${g.hidden_exception_count} exception steps hidden.` : '');
  holder.querySelectorAll('.viewnote,.pick').forEach((x) => x.remove());
  holder.append(note);
  if (S.connect) holder.append(h('div', { class: 'pick' }, `Choose where “${node(S.connect)?.label}” leads`, h('button', { onclick: () => { S.connect = null; rerender(); } }, 'Cancel')));
  insp = h('aside', { class: 'insp', 'aria-label': 'Inspector', 'data-testid': 'inspector' });
  queueMicrotask(() => { canvas.show(g, pending); pending = null; paintSide(); });
  return h('div', { class: 'map' }, side, h('div', { class: 'stage' }, bar, holder), insp);
}
const pillOk = () => h('span', { class: 'pill confirmed' }, 'Confirmed');
let insp;
function paintSide() {
  canvas.mark(S.sel, S.multi);
  const body = inspector();
  insp.replaceChildren(...[body].flat(9).filter(Boolean));
  insp.style.display = S.present ? 'none' : '';
}

export function present(on) {
  S.present = on; S.sel = null; S.multi = [];
  if (S.view) S.view.viewport = null;
  document.body.classList.toggle('present', on);
  if (on) document.documentElement.requestFullscreen?.().catch(() => {});
  else if (document.fullscreenElement) document.exitFullscreen();
  rerender();
}
