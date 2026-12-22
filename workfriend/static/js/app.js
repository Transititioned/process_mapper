import { h, toast, promptBox } from './dom.js';
import { EMBED, S, api, onRender, openProject, mutate, command, flushView } from './store.js';
import { loadRouter } from './layout.js';
import { startPage, discoverPage, clarifyPage, narrativePage, registerPage } from './pages.js';
import { mapPage, present } from './map.js';
import { exportJson, exportMd, exportPng, exportSvg } from './export.js';

const app = document.getElementById('app');
const PAGES = { discover: discoverPage, clarify: clarifyPage, map: mapPage, narrative: narrativePage, register: registerPage };

function top() {
  const g = S.gate, has = S.project.model.nodes.length > 0;
  const tab = (id, label, n) => h('button', { role: 'tab', 'aria-selected': S.tab === id, disabled: id !== 'discover' && !has, 'data-tab': id, onclick: () => { S.tab = id; render(); } }, label, n ? h('span', { class: 'pill open', style: 'margin-left:6px' }, String(n)) : null);
  const menu = h('div', { class: 'menu' }, h('button', { 'aria-haspopup': true, 'data-testid': 'export', disabled: !has, onclick: () => {
    if (menu.children[1]) return menu.children[1].remove();
    const item = (label, fn) => h('button', { onclick: () => { menu.children[1].remove(); fn(); } }, label);
    const onMap = S.tab === 'map';
    menu.append(h('div', {}, onMap ? [item('Current view as PNG', exportPng), item('Current view as SVG', exportSvg)] : h('div', { class: 'small muted', style: 'padding:6px 11px' }, 'Open the map to export its current view as an image.'), item('Full model as JSON', exportJson), item('Narrative as Markdown', exportMd)));
  } }, 'Export'));
  return h('header', { class: 'top' }, EMBED ? null : h('button', { class: 'link', onclick: async () => { await flushView(); S.project = null; history.replaceState(null, '', `${location.search}#`); render(); } }, 'All processes'),
    h('span', { class: 'name', title: S.project.name }, S.project.name), h('button', { class: 'small', onclick: async () => { const t = await promptBox('Rename', 'Name', S.project.name); if (t) command({ op: 'rename_project', name: t }); } }, 'Rename'),
    h('div', { class: 'tabs grow', role: 'tablist' }, tab('discover', 'Source'), tab('clarify', 'Clarify', g.open), tab('map', 'Map'), tab('narrative', 'Narrative'), tab('register', 'Register', S.register.findings.filter((f) => !f.reviewed).length)),
    h('span', { class: 'small muted', 'data-testid': 'saved' }, `Saved, revision ${S.project.revision}`),
    h('button', { disabled: !S.canUndo, 'data-testid': 'undo', onclick: () => mutate('/undo') }, 'Undo'), menu,
    S.tab === 'map' && has ? h('button', { onclick: () => present(true) }, 'Present') : null);
}

let turn = 0;
async function render() {
  const mine = ++turn;
  if (!S.project) {
    const p = await startPage();
    if (mine === turn) app.replaceChildren(p);
    document.title = 'WorkFriend Process Mapper';
    return;
  }
  document.title = `${S.project.name} · WorkFriend`;
  const scroll = document.querySelector('.page')?.scrollTop, side = document.querySelector('.side')?.scrollTop, same = app.dataset.page === S.tab;
  app.dataset.page = S.tab;
  app.replaceChildren(...[S.present ? null : top(), PAGES[S.tab]()].filter(Boolean));
  if (same) { if (scroll) document.querySelector('.page')?.scrollTo(0, scroll); if (side) document.querySelector('.side')?.scrollTo(0, side); }
}
onRender(render);

addEventListener('click', (e) => { if (!e.target.closest?.('.menu')) document.querySelectorAll('.menu>div').forEach((x) => x.remove()); });
addEventListener('keydown', (e) => {
  const typing = e.target.closest?.('input,textarea,select,dialog');
  if (e.key === 'Escape' && S.present) present(false);
  if ((e.ctrlKey || e.metaKey) && e.key === 'z' && !typing && S.project && S.canUndo) { e.preventDefault(); mutate('/undo'); }
});
document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement && S.present) present(false); });

try {
  await loadRouter(new URL('../vendor/libavoid.wasm', import.meta.url).href);
  S.info = await api('GET', '/info');
  const id = location.hash.slice(1);
  if (id) await openProject(id).catch((e) => { toast(e.message, true); history.replaceState(null, '', `${location.search}#`); render(); });
  else await render();
} catch (e) { app.replaceChildren(h('div', { class: 'page' }, h('div', { class: 'inner notice warn' }, `The app could not start. ${e.message}`))); }
