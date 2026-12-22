// Discover, Clarify, Narrative and Register tabs.
import { h, field, pill, select, toast, dialog, promptBox, confirmBox } from './dom.js';
import { S, api, mutate, command, updateEl, openProject, take, rerender, labelOf, node, roleName, refreshGraph } from './store.js';
import { reveal } from './map.js';
import { exportMd } from './export.js';

const page = (...kids) => h('div', { class: 'page' }, h('div', { class: 'inner' }, kids));
const go = (tab) => { S.tab = tab; rerender(); };
const readFile = (accept, fn) => { const i = h('input', { type: 'file', accept, onchange: async () => { const f = i.files[0]; if (f) fn(await f.text(), f.name); } }); i.click(); };

// ---------- start
export async function startPage() {
  const list = await api('GET', '/projects');
  const name = h('input', { type: 'text', value: '', maxlength: 200, placeholder: 'For example, Order to payment', id: 'new-name' });
  const text = h('textarea', { rows: 9, id: 'new-text', placeholder: 'Paste notes, requirements, bullet points or a description. It does not need to be tidy.' });
  let title = 'Pasted text';
  let provider = S.info.providers.find((p) => p.id === 'anthropic' && p.ready)?.id || 'rules';
  const methods = () => S.info.providers.map((p) => h('label', { class: 'check' },
    h('input', { type: 'radio', name: 'provider', value: p.id, checked: p.id === provider, disabled: !p.ready, onchange: () => { provider = p.id; } }),
    h('span', {}, p.label, h('br'), h('span', { class: 'small muted' }, p.detail))));
  const box = h('div', {}, methods());
  const start = async (e) => {
    if (!text.value.trim()) return toast('Paste or import some text first.', true);
    e.target.disabled = true;
    try {
      const b = await api('POST', '/projects', { name: name.value.trim() || 'Untitled process', text: text.value, source_title: title });
      await openProject(b.project.id, 'discover');
      await runExtract(provider);
    } catch (err) { toast(err.message, true); } finally { e.target.disabled = false; }
  };
  return page(h('h1', {}, 'WorkFriend Process Mapper'), h('p', { class: 'muted' }, 'Turn a rough description into a process map people can question, correct and agree.'),
    h('div', { class: 'cols' },
      h('div', { class: 'card' }, h('h2', {}, 'New process'), h('div', { style: 'height:10px' }), field('Name', name), field('What happens now?', text),
        h('div', { class: 'row', style: 'margin-bottom:12px' },
          h('button', { onclick: () => readFile('.txt,.md,.markdown,text/plain,text/markdown', (t, n) => { text.value = t; title = n; if (!name.value) name.value = n.replace(/\.\w+$/, ''); }) }, 'Import a text or Markdown file'),
          h('button', { id: 'use-sample', onclick: () => { text.value = S.info.sample; title = 'Wholesale sample (fictional)'; name.value = 'Wholesale order to payment'; provider = 'fixture'; box.replaceChildren(...methods()); } }, 'Use the sample')),
        h('div', { class: 'field small muted' }, 'How to read the text'), box, h('div', { style: 'height:12px' }),
        h('button', { class: 'primary', id: 'start', onclick: start }, 'Find the process')),
      h('div', { class: 'card' }, h('div', { class: 'row' }, h('h2', { class: 'grow' }, 'Saved processes'),
        h('button', { onclick: () => readFile('.json,application/json', async (t) => { try { const b = await api('POST', '/import', JSON.parse(t)); await openProject(b.project.id); } catch (e) { toast(e instanceof SyntaxError ? 'That file is not valid JSON.' : e.message, true); } }) }, 'Open a JSON file')),
        list.length ? h('ul', { class: 'list' }, list.map((p) => h('li', { class: 'row' }, h('button', { class: 'link grow', onclick: () => openProject(p.id).catch((e) => toast(e.message, true)) }, p.name),
          h('span', { class: 'small muted' }, p.damaged ? 'cannot be read' : new Date(p.updated_at).toLocaleDateString()),
          h('button', { class: 'danger small', 'aria-label': `Delete ${p.name}`, onclick: async () => { if (await confirmBox('Delete this process?', `“${p.name}” and its history will be removed from this computer. This cannot be undone.`, 'Delete')) { await api('DELETE', `/projects/${p.id}`); rerender(); } } }, 'Delete'))))
          : h('p', { class: 'muted' }, 'Nothing saved yet. Projects are kept in a folder on this computer.'))));
}

export async function runExtract(provider) {
  const b = await mutate('/extract', { provider }, { busy: provider === 'anthropic' ? 'Reading the text with AI. This can take a few minutes.' : 'Reading the text.' });
  if (b) { S.tab = 'discover'; S.view = await api('POST', `/projects/${S.project.id}/preset`, { preset: 'executive' }); await refreshGraph(); go('discover'); }
}

// ---------- discover
export function highlighted(source, focus) {
  const spans = [];
  for (const c of ['nodes', 'edges', 'roles', 'rules', 'systems']) for (const el of S.project.model[c]) for (const e of el.evidence) if (e.source_id === source.id && e.end) spans.push([e.start, e.end]);
  const cuts = [...new Set([0, source.text.length, ...spans.flat(), ...(focus || [])])].sort((a, b) => a - b);
  return h('div', { class: 'source' }, cuts.slice(1).map((end, i) => {
    const a = cuts[i], t = source.text.slice(a, end);
    const hot = focus && a >= focus[0] && end <= focus[1];
    return hot ? h('mark', { class: 'focus' }, t) : spans.some(([x, y]) => a >= x && end <= y) && !focus ? h('mark', {}, t) : t;
  }));
}

export function discoverPage() {
  const m = S.project.model, leafs = m.nodes.filter((n) => !m.nodes.some((k) => k.parent_id === n.id));
  const src = S.project.sources.filter((x) => x.kind === 'narrative');
  if (S.busy) return page(h('div', { class: 'notice', role: 'status' }, S.busy));
  const add = h('textarea', { rows: 4, placeholder: 'Paste more notes' });
  const method = select(S.info.providers.filter((p) => p.ready).map((p) => [p.id, p.label]), S.project.provider || 'rules', () => {});
  if (!m.nodes.length) {
    const text = h('textarea', { rows: 10 }); text.value = src[0]?.text || '';
    return page(h('h1', {}, 'Source text'), h('div', { class: 'notice warn' }, 'No process has been extracted yet.'), h('div', { class: 'card' }, field('Text', text), field('How to read the text', method),
      h('button', { class: 'primary', onclick: async () => { if (text.value.trim() !== src[0]?.text && !(await mutate('/source', { text: text.value, title: src[0]?.title || 'Pasted text' }))) return; runExtract(method.value); } }, 'Find the process')));
  }
  const group = (title, items) => items.length ? [h('h3', { style: 'margin-top:14px' }, `${title} (${items.length})`), h('ul', { class: 'list' }, items)] : [];
  const li = (el, text, extra) => h('li', { class: 'row' }, h('span', { class: 'grow' }, node(el.id) ? h('button', { class: 'link', onclick: () => reveal(el.id) }, text) : text, extra ? h('span', { class: 'small muted' }, ` ${extra}`) : ''), el.status === 'stated' ? null : pill(el.status));
  const byType = (...t) => leafs.filter((n) => t.includes(n.type) && !n.exception).map((n) => li(n, n.label, n.type === 'task' ? roleName(n.role_id) : ''));
  const handovers = m.edges.filter((e) => node(e.source).role_id !== node(e.target).role_id && node(e.source).role_id && node(e.target).role_id);
  const method_ = S.info.providers.find((p) => p.id === S.project.provider)?.label;
  return page(h('div', { class: 'row', style: 'margin-bottom:14px' }, h('h1', { class: 'grow' }, 'What was found'),
    h('button', { class: 'primary', id: 'to-clarify', onclick: () => go('clarify') }, S.gate.open ? `Answer ${S.gate.open} question${S.gate.open > 1 ? 's' : ''}` : 'Continue')),
  h('p', { class: 'muted' }, `Read with: ${method_ || 'unknown'}. Highlighted passages support at least one item in the model.`),
  h('div', { class: 'cols' },
    h('div', {}, src.map((x) => h('div', { class: 'card' }, h('h2', {}, x.title), h('div', { style: 'height:8px' }), highlighted(x))),
      h('details', { class: 'card' }, h('summary', {}, 'Add more source text'), h('div', { style: 'height:8px' }), add, h('div', { style: 'height:8px' }), field('How to read the text', method), h('p', { class: 'small muted' }, 'Existing items keep their IDs, edits and answers. New findings are added.'),
        h('button', { onclick: async () => { if (await mutate('/source', { text: add.value })) runExtract(method.value); } }, 'Add and read'))),
    h('div', { class: 'card' }, group('Roles', m.roles.map((r) => li(r, r.name, r.kind === 'external' ? 'external' : ''))), group('Triggers and outcomes', byType('start', 'end')), group('Activities', byType('task', 'subprocess')), group('Decisions', byType('decision')),
      group('Exception paths', leafs.filter((n) => n.exception).map((n) => li(n, n.label, roleName(n.role_id)))), group('Rules', m.rules.map((r) => li(r, r.text))), group('Handovers', handovers.map((e) => li(e, `${roleName(node(e.source).role_id)} → ${roleName(node(e.target).role_id)}`, e.payload || node(e.target).label))), group('Systems', m.systems.map((r) => li(r, r.name))))));
}

// ---------- clarify
const TITLES = { label: 'name', role_id: 'owner', parent_id: 'group', system_ids: 'systems', node_ids: 'linked activities' };
const isEdge = (id) => S.project.model.edges.some((e) => e.id === id);
const show = (v) => (v == null || v === '' ? 'none' : Array.isArray(v) ? v.map(labelOf).join(', ') || 'none' : typeof v === 'string' ? labelOf(v) : String(v));
export function changeList(changes) {
  const by = new Map();
  for (const c of changes) { if (!by.has(c.element_id)) by.set(c.element_id, []); by.get(c.element_id).push(c); }
  const verb = { added: 'Added', removed: 'Removed', changed: 'Changed', skipped: 'Not applied' };
  return h('ul', { class: 'list', 'data-testid': 'changes' }, [...by].map(([id, cs]) => h('li', {}, h('strong', {}, cs.some((c) => c.action === 'added') ? 'Added ' : `${verb[cs[0].action]} `),
    node(id) || isEdge(id) ? h('button', { class: 'link', onclick: () => reveal(id) }, (isEdge(id) ? 'connection ' : '') + labelOf(id)) : labelOf(id) === id ? cs[0].label : labelOf(id),
    cs.filter((c) => c.field && c.action !== 'added').map((c) => h('div', { class: 'small muted' }, `${isEdge(id) && c.field === 'label' ? 'label' : TITLES[c.field] || c.field}: ${show(c.before)} → ${show(c.after)}`)))));
}

export function clarifyPage() {
  const { questions } = S.project, g = S.gate;
  if (S.busy) return page(h('div', { class: 'notice', role: 'status' }, S.busy));
  const open = questions.filter((q) => q.status === 'open'), done = questions.filter((q) => q.status !== 'open');
  const rank = { high: 0, medium: 1, low: 2 };
  open.sort((a, b) => rank[a.priority] - rank[b.priority]);
  const d = S.drafts;
  const counter = h('span', { class: 'muted' });
  const submit = h('button', { class: 'primary', id: 'submit-answers', onclick: async () => {
    const answers = open.filter((q) => ready(q)).map((q) => ({ question_id: q.id, action: d[q.id].action, text: d[q.id].text || '' }));
    const b = await mutate('/clarify', { answers }, { busy: S.project.provider === 'anthropic' ? 'Applying your answers with AI. This can take a few minutes.' : 'Applying your answers.' });
    if (b) { S.drafts = {}; rerender(); document.querySelector('.page')?.scrollTo(0, 0); }
  } }, 'Apply responses');
  const ready = (q) => d[q.id] && (d[q.id].action !== 'answer' || d[q.id].text?.trim());
  const count = () => { const n = open.filter(ready).length; counter.textContent = `${n} of ${open.length} dealt with. The rest stay open.`; submit.disabled = !n; };
  const card = (q) => {
    const area = h('textarea', { rows: 2, 'aria-label': `Answer to: ${q.text}`, placeholder: 'Type an answer', oninput: () => { d[q.id] = { action: 'answer', text: area.value }; paint(); } });
    area.value = d[q.id]?.text || '';
    const b = (action, label) => h('button', { 'data-action': action, onclick: () => { d[q.id] = d[q.id]?.action === action && action !== 'answer' ? { action: 'answer', text: area.value } : { ...d[q.id], action, text: area.value }; paint(); if (action === 'answer') area.focus(); } }, label);
    const btns = [b('answer', 'Answer'), b('defer', 'Defer'), b('unknown', 'Nobody here knows')];
    const paint = () => { for (const x of btns) x.classList.toggle('on', d[q.id]?.action === x.dataset.action && (x.dataset.action !== 'answer' || !!area.value.trim())); area.style.display = ['defer', 'unknown'].includes(d[q.id]?.action) ? 'none' : ''; count(); };
    const el = h('div', { class: `card q ${q.priority}`, 'data-question': q.id }, h('div', { class: 'row' }, h('h2', { class: 'grow' }, q.text), pill(q.priority, `${q.priority} priority`)),
      h('p', { class: 'muted', style: 'margin-top:4px' }, q.why, q.element_ids.length ? ' Affects ' : '', q.element_ids.slice(0, 3).map((i, k) => [k ? ', ' : '', node(i) || isEdge(i) ? h('button', { class: 'link', onclick: () => reveal(i) }, labelOf(i)) : labelOf(i)]), q.element_ids.length ? '.' : ''),
      q.options.length ? h('div', { class: 'small muted' }, 'Prepared demo answers (fictional):') : null,
      q.options.map((o) => h('button', { class: 'suggest', onclick: () => { area.value = o; d[q.id] = { action: 'answer', text: o }; paint(); } }, o)), area, h('div', { class: 'seg' }, btns));
    paint();
    return el;
  };
  const cards = open.map(card);
  count();
  const proceed = async () => { if (await mutate('/proceed')) go('map'); };
  const gaps = [g.open && `${g.open} open`, g.deferred && `${g.deferred} deferred or unknown`, g.not_in_map && `${g.not_in_map} answered but not in the map`].filter(Boolean).join(', ');
  const changes = S.changes;
  return page(h('div', { class: 'row', style: 'margin-bottom:12px' }, h('h1', { class: 'grow' }, open.length ? 'Questions that change the map' : 'Questions'),
    h('button', { class: open.length ? '' : 'primary', id: 'proceed', onclick: proceed }, g.provisional ? 'Go to provisional map' : 'Go to map')),
  h('div', { class: `notice ${g.provisional ? 'warn' : 'ok'}`, 'data-testid': 'gate' }, g.provisional ? `The map will be marked provisional: ${gaps || 'some items are still inferred'}.` : 'Every question is answered and every item is stated or confirmed.'),
  changes?.length && done.length ? h('details', { class: 'card', open: true }, h('summary', {}, h('strong', {}, `What changed in the model (${new Set(changes.map((c) => c.element_id)).size} items)`)), changeList(changes)) : null,
  cards, open.length ? h('div', { class: 'row card' }, submit, counter) : null,
  done.length ? [h('h2', { style: 'margin:22px 0 8px' }, 'Dealt with'), h('div', { class: 'card' }, questionTable(done))] : null);
}

async function answerDialog(q) {
  const area = h('textarea', { rows: 4 }); area.value = q.answer || '';
  const v = await dialog(q.text, h('div', {}, field('Answer', area), q.options.map((o) => h('button', { class: 'suggest', onclick: () => { area.value = o; } }, o))), [{ label: 'Apply answer', value: () => area.value.trim() || false }]);
  if (v) await mutate('/clarify', { answers: [{ question_id: q.id, action: 'answer', text: v }] });
}

function questionTable(qs) {
  return h('table', {}, h('thead', {}, h('tr', {}, ['Question', 'Status', 'Linked to', ''].map((x) => h('th', {}, x)))), h('tbody', {}, qs.map((q) => h('tr', { 'data-q-row': q.id },
    h('td', { style: 'width:48%' }, q.text, q.answer ? h('blockquote', {}, q.answer) : null),
    h('td', {}, pill(q.status), q.status === 'answered' && !q.incorporated ? h('div', { class: 'small', style: 'color:var(--warn);margin-top:4px' }, 'Not in the map yet') : null),
    h('td', { class: 'small' }, links(q.element_ids)),
    h('td', {}, h('div', { class: 'row' }, h('button', { onclick: () => answerDialog(q) }, q.status === 'answered' ? 'Change' : 'Answer'),
      q.status === 'open' ? h('button', { onclick: () => mutate('/clarify', { answers: [{ question_id: q.id, action: 'defer' }] }) }, 'Defer') : null,
      q.status === 'answered' && !q.incorporated ? [h('button', { onclick: () => updateEl('question', q.id, { incorporated: true }) }, 'Map is updated'), S.project.provider === 'anthropic' ? h('button', { onclick: () => mutate('/retry-answers') }, 'Retry') : null] : null,
      h('button', { onclick: async () => { const t = await promptBox('Edit question', 'Question', q.text); if (t) updateEl('question', q.id, { text: t }); } }, 'Edit')))))));
}
const links = (ids) => ids.map((i) => h('div', {}, node(i) || S.project.model.edges.some((e) => e.id === i) ? h('button', { class: 'link', onclick: () => reveal(i) }, labelOf(i)) : labelOf(i), h('span', { class: 'muted' }, ` ${i}`)));

// ---------- narrative
export function narrativePage() {
  const n = S.narrative;
  const rule = (r) => h('div', { class: 'rule' }, `Rule: ${r.text} `, r.status === 'confirmed' ? null : pill(r.status));
  return page(h('div', { class: 'row' }, h('h1', { class: 'grow' }, n.title), n.provisional ? pill('provisional', 'Provisional') : pill('confirmed', 'Confirmed'), h('button', { onclick: exportMd }, 'Export Markdown')),
    h('p', { class: 'muted', style: 'margin-top:6px' }, n.purpose), h('p', { class: 'small muted' }, 'Generated from the same model as the map. Select a step to edit it.'),
    h('div', { class: 'nar', 'data-testid': 'narrative' }, n.sections.map((x) => x.heading
      ? [h(x.depth === 1 ? 'h2' : 'h3', { 'data-node-ref': x.node_id }, `${x.number} `, h('button', { class: 'link', style: 'font:inherit;color:inherit;text-decoration:none', onclick: () => reveal(x.node_id) }, x.label)), x.text ? h('p', { class: 'muted' }, x.text) : null]
      : h('div', { class: `step ${x.exception ? 'exception' : ''}`, 'data-node-ref': x.node_id }, h('button', { class: 'link', title: x.node_id, onclick: () => reveal(x.node_id) }, x.number), ' ', x.text, ' ', x.status === 'confirmed' || x.status === 'stated' ? null : pill(x.status), x.question_ids.length ? pill('open', `${x.question_ids.length} open`) : null, x.rules.map(rule)))),
    n.general_rules.length ? [h('h2', { style: 'margin:22px 0 6px' }, 'General rules'), n.general_rules.map(rule)] : null);
}

// ---------- register
export function registerPage() {
  const r = S.register;
  const addQ = async () => { const t = await promptBox('Add a question', 'Question'); if (t) command({ op: 'add_question', text: t }); };
  const addI = async () => { const t = await promptBox('Add an issue', 'Issue'); if (t) command({ op: 'add_issue', title: t }); };
  const act = r.findings.filter((f) => !f.reviewed), seen = r.findings.filter((f) => f.reviewed);
  const finding = (f) => h('tr', { 'data-finding': f.key }, h('td', {}, pill(f.severity)), h('td', {}, f.message, f.reviewed ? h('div', { class: 'small muted' }, f.reviewed) : null), h('td', { class: 'small' }, links(f.element_ids)),
    h('td', {}, f.reviewed ? h('button', { onclick: () => command({ op: 'review_finding', key: f.key, reviewed: false }) }, 'Reopen')
      : h('button', { onclick: async () => { const t = await promptBox('Accept as intended', 'Why is this right?', 'Intended'); if (t) command({ op: 'review_finding', key: f.key, note: t }); } }, 'Accept as intended')));
  return page(h('h1', { style: 'margin-bottom:14px' }, 'Issues and questions'),
    h('div', { class: 'card' }, h('div', { class: 'row' }, h('h2', { class: 'grow' }, `Questions (${r.questions.filter((q) => q.status !== 'answered').length} unresolved)`), h('button', { onclick: addQ }, 'Add question')), r.questions.length ? questionTable([...r.questions].sort((a, b) => (a.status === 'answered') - (b.status === 'answered'))) : h('p', { class: 'muted' }, 'No questions.')),
    h('div', { class: 'card' }, h('div', { class: 'row' }, h('h2', { class: 'grow' }, 'Issues'), h('button', { onclick: addI }, 'Add issue')),
      r.issues.length ? h('table', {}, h('tbody', {}, r.issues.map((i) => h('tr', { 'data-issue': i.id }, h('td', {}, pill(i.kind)), h('td', { style: 'width:46%' }, i.title, h('div', { class: 'small muted' }, i.detail)), h('td', { class: 'small' }, links(i.element_ids)),
        h('td', {}, select([['open', 'Open'], ['accepted', 'Accepted'], ['resolved', 'Resolved']], i.status, (v) => updateEl('issue', i.id, { status: v }), { 'aria-label': 'Issue status', style: 'width:auto' }),
          h('button', { style: 'margin-left:6px', onclick: async () => { const t = await promptBox('Edit issue', 'Issue', i.title); if (t) updateEl('issue', i.id, { title: t }); } }, 'Edit')))))) : h('p', { class: 'muted' }, 'No issues recorded.')),
    h('div', { class: 'card' }, h('h2', {}, `Model checks (${act.length} to review)`), h('p', { class: 'small muted' }, 'Checks point at possible gaps. They never change the map.'), r.findings.length ? h('table', {}, h('tbody', {}, [...act, ...seen].map(finding))) : h('p', { class: 'muted' }, 'Nothing to review: every step has an owner, a way in and a way out.')),
    h('details', { class: 'card' }, h('summary', {}, 'Revision history'), h('ul', { class: 'list' }, [...S.project.history].reverse().map((x) => h('li', {}, h('strong', {}, `${x.revision} `), x.summary, h('span', { class: 'small muted' }, ` ${x.actor}, ${new Date(x.at).toLocaleString()}`))))));
}
