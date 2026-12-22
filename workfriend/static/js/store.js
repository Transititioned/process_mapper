// Client state and every call to the server. The server owns the process; this only mirrors it.
import { toast } from './dom.js';

export const TABS = ['discover', 'clarify', 'map', 'narrative', 'register'];
export const S = {
  info: null, project: null, narrative: null, register: null, gate: null, canUndo: false,
  view: null, graph: null, tab: 'discover', sel: null, multi: [], present: false, changes: null, drafts: {}, busy: '',
};
export const apiUrl = (path) => `${new URL('../../api', import.meta.url).pathname}${path}`;
export let rerender = () => {};
export const onRender = (fn) => { rerender = fn; };

// Works wherever the app is mounted, for example under /workfriend inside a Gradio app.
const query = new URLSearchParams(location.search);
export const EMBED = query.has('embed');

export async function api(method, path, body) {
  let r;
  try {
    r = await fetch(apiUrl(path), { method, headers: body === undefined ? {} : { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch { throw new Error('The WorkFriend server is not responding. Check that it is still running.'); }
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = data.detail;
    const err = new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map((x) => `${x.loc?.slice(1).join('.')}: ${x.msg}`).join('; ') : `Request failed (${r.status})`);
    err.status = r.status;
    throw err;
  }
  return data;
}

export function take(b) {
  Object.assign(S, { project: b.project, narrative: b.narrative, register: b.register, gate: b.gate, canUndo: b.can_undo });
  if (b.view) S.view = b.view;
  if (b.changes) S.changes = b.changes;
}

// Runs a change on the server. On conflict or refusal nothing is lost: the server version is reloaded.
export async function mutate(path, body = {}, { quiet, busy } = {}) {
  await flushView();
  if (busy) { S.busy = busy; rerender(); }
  try {
    const b = await api('POST', `/projects/${S.project.id}${path}`, { ...body, base_revision: S.project.revision });
    take(b);
    if (b.warning) toast(b.warning, true);
    S.busy = '';
    await refreshGraph();
    return b;
  } catch (e) {
    S.busy = '';
    if (e.status === 409) { take(await api('GET', `/projects/${S.project.id}`)); await refreshGraph(); }
    if (!quiet) toast(e.message, true);
    return null;
  } finally { rerender(); }
}
export const command = (...commands) => mutate('/commands', { commands });
export const updateEl = (kind, id, fields) => command({ op: 'update', kind, id, fields });

export async function refreshGraph() {
  S.graph = S.project.model.nodes.length ? await api('POST', `/projects/${S.project.id}/graph`, S.view) : null;
}

let timer = null;
export function saveView() { clearTimeout(timer); timer = setTimeout(flushView, 400); }
export async function flushView() {
  if (!timer || !S.project) return;
  clearTimeout(timer); timer = null;
  await api('PUT', `/projects/${S.project.id}/view`, S.view).catch(() => {});
}
addEventListener('pagehide', () => {
  if (timer && S.project) fetch(apiUrl(`/projects/${S.project.id}/view`), { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(S.view) });
});

export async function openProject(id, tab) {
  const b = await api('GET', `/projects/${id}`);
  Object.assign(S, { sel: null, multi: [], changes: null, drafts: {} });
  take(b);
  S.tab = tab || (b.project.model.nodes.length && query.get('tab')) || (!b.project.model.nodes.length ? 'discover' : b.project.provisional_accepted ? 'map' : 'clarify');
  if (!TABS.includes(S.tab)) S.tab = 'discover';
  await refreshGraph();
  history.replaceState(null, '', `${location.search}#${id}`);
  rerender();
}

// Lookups
export const node = (id) => S.project.model.nodes.find((n) => n.id === id);
export const kids = (id) => S.project.model.nodes.filter((n) => (n.parent_id ?? null) === id).sort((a, b) => a.order - b.order);
export const roleName = (id) => S.project.model.roles.find((r) => r.id === id)?.name || 'Owner not known';
export function ancestors(id) { const out = []; let p = node(id)?.parent_id; while (p) { out.push(p); p = node(p)?.parent_id; } return out; }
export function labelOf(id) {
  const m = S.project.model, n = node(id);
  if (n) return n.label;
  const e = m.edges.find((x) => x.id === id);
  if (e) return `${node(e.source).label} → ${node(e.target).label}`;
  return m.roles.find((x) => x.id === id)?.name || m.rules.find((x) => x.id === id)?.text || m.systems.find((x) => x.id === id)?.name || id;
}
