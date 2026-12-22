import { S, api, apiUrl } from './store.js';
import { download, toast } from './dom.js';
import { L } from './canvas.js';
import { C, draw, legend, s } from './render.js';
import { FONT } from './layout.js';

const PRESETS = { executive: 'Executive view', operational: 'Cross-functional view', department: 'Department view', detailed: 'Detailed view' };
export function viewName() {
  const g = S.graph, v = S.view;
  let name = PRESETS[v.base_preset] || 'Custom view';
  if (v.base_preset === 'department') name += `: ${S.project.model.roles.find((r) => r.id === v.focus_role_id)?.name || ''}`;
  if (v.preset === 'custom') name += ', adjusted';
  return (g.scope_id ? `${g.scope_label}. ` : '') + name;
}

export function buildSvg() {
  const g = S.graph, head = 66, foot = 40, m = 20;
  const lg = legend(m, 0);
  const inner = Math.max(L.width - L.minX, lg.width, 620), W = inner + m * 2, H = L.height - L.minY + head + foot + m;
  const svg = s('svg', { xmlns: 'http://www.w3.org/2000/svg', width: Math.ceil(W), height: Math.ceil(H), viewBox: `0 0 ${Math.ceil(W)} ${Math.ceil(H)}` });
  const t = (txt, y, size, weight, fill = C.ink) => s('text', { x: m, y, 'font-family': FONT, 'font-size': size, 'font-weight': weight, fill }, document.createTextNode(txt));
  const flags = [viewName(), g.provisional ? `PROVISIONAL${g.unresolved_questions ? `, ${g.unresolved_questions} question${g.unresolved_questions > 1 ? 's' : ''} unresolved` : ', includes unconfirmed items'}` : 'Confirmed',
    g.hidden_exception_count ? 'exception paths hidden' : '', `Revision ${g.revision}`, new Date().toISOString().slice(0, 10)].filter(Boolean).join('  ·  ');
  const world = draw(L);
  world.setAttribute('transform', `translate(${m - L.minX} ${head - L.minY})`);
  // A picture has no working buttons and must not carry the names of hidden steps. "+" stays: it marks collapsed work.
  world.querySelectorAll('title, .ctl:not([data-act="expand"]), .ctl [fill="transparent"]').forEach((e) => e.remove());
  world.querySelectorAll('*').forEach((e) => { for (const a of [...e.attributes]) if (/^(data-|aria-|tabindex$|role$)/.test(a.name)) e.removeAttribute(a.name); });
  lg.g.setAttribute('transform', `translate(0 ${H - 20})`);
  svg.append(s('title', {}, document.createTextNode(`${g.title}: ${viewName()}`)), s('rect', { width: '100%', height: '100%', fill: '#fff' }), t(g.title, 30, 20, 600), t(flags, 51, 12.5, 400, g.provisional ? C.warn : C.muted), world, lg.g);
  return { text: new XMLSerializer().serializeToString(svg), W, H };
}
const base = () => `${S.project.id}-${S.view.base_preset}${S.graph.scope_id ? '-' + S.graph.scope_id : ''}`;
export const exportSvg = () => download(`${base()}.svg`, new Blob([buildSvg().text], { type: 'image/svg+xml' }));
export async function exportPng() {
  const { text, W, H } = buildSvg();
  const k = Math.min(2, 16000 / W, 16000 / H, Math.sqrt(1.2e8 / (W * H))); // stay inside browser canvas limits
  const img = new Image();
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(text)}`;
  try { await img.decode(); } catch { toast('The image could not be created. Export SVG instead.', true); return; }
  const c = document.createElement('canvas');
  c.width = Math.round(W * k); c.height = Math.round(H * k);
  const x = c.getContext('2d'); x.scale(k, k); x.drawImage(img, 0, 0);
  const blob = await new Promise((r) => c.toBlob(r, 'image/png'));
  if (blob) download(`${base()}.png`, blob); else toast('The image is too large for this browser. Export SVG instead.', true);
}
export async function exportJson() {
  const data = await api('GET', `/projects/${S.project.id}/export.json`);
  data.view = { ...S.view };
  download(`${S.project.id}.json`, new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' }));
}
export async function exportMd() {
  const r = await fetch(apiUrl(`/projects/${S.project.id}/narrative.md`));
  download(`${S.project.id}.md`, await r.blob());
}
