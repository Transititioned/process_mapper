// Inspector: view and edit whatever is selected. Edits go to the shared model as commands.
import { h, field, check, select, pill, promptBox, dialog, confirmBox } from './dom.js';
import { S, command, updateEl, node, kids, ancestors, roleName, labelOf, rerender, mutate } from './store.js';
import { expand, lane, open, reveal } from './map.js';
import { highlighted } from './pages.js';

const WORDS = { stated: 'Stated in the source', confirmed: 'Confirmed', inferred: 'Inferred, not confirmed', unresolved: 'Unresolved' };
const lines = (v) => v.split('\n').map((x) => x.trim()).filter(Boolean);
function input(value, save, attrs = {}) {
  const multi = attrs.rows, el = h(multi ? 'textarea' : 'input', { type: multi ? null : 'text', ...attrs, onchange: () => save(el.value.trim()), onkeydown: (e) => { if (e.key === 'Enter' && !multi) el.blur(); } });
  el.value = value ?? '';
  return el;
}

function evidence(el) {
  const items = el.evidence.map((e) => {
    const src = S.project.sources.find((x) => x.id === e.source_id);
    if (!src) return null;
    if (src.kind === 'workshop') return h('blockquote', {}, 'Entered or confirmed by a person in the workshop.');
    return h('blockquote', { 'data-testid': 'evidence' }, h('div', { class: 'small muted' }, src.title), `“${e.quote}”`, h('div', {}, h('button', { class: 'link small', onclick: () => dialog(src.title, highlighted(src, [e.start, e.end])) }, 'Show in source')));
  });
  return [h('h3', {}, 'Evidence'), items.length ? items : h('p', { class: 'muted small' }, 'No supporting text.')];
}
function status(kind, el) {
  return h('div', {}, h('div', { class: 'row', style: 'margin:6px 0' }, h('span', { class: `pill ${el.status}`, 'data-testid': 'status' }, WORDS[el.status]),
    el.status !== 'confirmed' ? h('button', { class: 'small', onclick: () => updateEl(kind, el.id, { status: 'confirmed' }) }, 'Confirm') : h('button', { class: 'small', onclick: () => updateEl(kind, el.id, { status: 'unresolved' }) }, 'Reopen')),
  el.note ? h('p', { class: 'small muted' }, el.note) : null);
}
function questions(ids) {
  const qs = S.project.questions.filter((q) => q.element_ids.some((i) => ids.includes(i)));
  return [h('h3', {}, 'Questions'), qs.map((q) => h('div', { style: 'margin-bottom:7px' }, pill(q.status), ' ', q.text)), h('button', { class: 'small', onclick: async () => { const t = await promptBox('Add a question', 'Question about this item'); if (t) command({ op: 'add_question', text: t, element_ids: [ids[0]] }); } }, 'Add question')];
}
const allNodes = (filter) => S.project.model.nodes.filter(filter).map((n) => [n.id, `${[...ancestors(n.id)].reverse().map((a) => node(a).label).slice(-1).join('')}${n.parent_id ? ': ' : ''}${n.label}`]);

function edgeEditor(e, compact) {
  const save = (f) => (v) => updateEl('edge', e.id, { [f]: v });
  const leaf = allNodes((n) => !kids(n.id).length);
  return h('div', { class: compact ? '' : 'card', style: 'padding:10px;margin-bottom:8px' }, h('div', { style: 'font-weight:600' }, labelOf(e.id)), status('edge', e),
    field(node(e.source).type === 'decision' ? 'Outcome' : 'Condition or label', input(e.label, save('label'), { maxlength: 120 })), field('What is handed over', input(e.payload, save('payload'), { maxlength: 120 })),
    field('From', select(leaf, e.source, save('source'))), field('To', select(leaf, e.target, save('target'))),
    check('Exception path', e.kind === 'exception', (on) => updateEl('edge', e.id, { kind: on ? 'exception' : 'flow' })),
    h('div', { class: 'row', style: 'margin-top:6px' }, h('button', { onclick: async () => { const t = await promptBox('Insert a step here', 'Step'); if (t) command({ op: 'add_step', label: t, edge_id: e.id }); } }, 'Insert step'),
      h('button', { class: 'danger', onclick: () => { S.sel = null; command({ op: 'delete', kind: 'edge', id: e.id }); } }, 'Delete connection')), evidence(e));
}

export function inspector() {
  const m = S.project.model, sel = S.sel;
  if (S.multi.length) {
    return [h('h2', {}, `${S.multi.length} selected`), h('ul', { class: 'list' }, S.multi.map((i) => h('li', {}, labelOf(i)))), h('div', { style: 'height:10px' }),
      h('button', { class: 'primary', onclick: async () => { const t = await promptBox('Group into a subprocess', 'Name of the subprocess'); if (!t) return; const b = await command({ op: 'group', node_ids: S.multi, label: t }); if (b) { S.multi = []; rerender(); } } }, 'Group into a subprocess')];
  }
  if (sel?.kind === 'edge') {
    const ge = S.graph.edges.find((e) => e.edge_ids.includes(sel.id));
    const es = m.edges.filter((e) => (ge ? ge.edge_ids.includes(e.id) : e.id === sel.id));
    if (es.length) return [h('h2', {}, es.length > 1 ? `${es.length} connections shown as one` : 'Connection'), h('div', { style: 'height:8px' }), es.map((e) => edgeEditor(e, es.length === 1))];
  }
  if (sel?.kind === 'lane') {
    const box = S.graph.nodes.find((n) => n.id === sel.id);
    if (box) {
      const role = box.role_ids.length === 1 ? m.roles.find((r) => r.id === box.role_ids[0]) : null;
      return [h('h2', {}, box.label), h('p', { class: 'muted' }, `${box.count ? `${box.count} step${box.count > 1 ? 's' : ''} hidden. ` : ''}The connections in and out are kept.`), h('button', { class: 'primary', onclick: () => lane(box.lane_id) }, 'Expand this lane'),
        h('h3', {}, 'Comes in'), h('ul', { class: 'list' }, box.inputs.map((x) => h('li', {}, x))), h('h3', {}, 'Goes out'), h('ul', { class: 'list' }, box.outputs.map((x) => h('li', {}, x))),
        role ? field('Summary note', input(role.summary, (v) => updateEl('role', role.id, { summary: v || null }), { rows: 3 })) : null];
    }
  }
  const n = sel?.kind === 'node' && node(sel.id);
  if (!n) return overview();
  const comp = kids(n.id).length > 0, save = (f, map = (x) => x) => (v) => updateEl('node', n.id, { [f]: map(v) });
  const below = new Set(); (function walk(i) { for (const k of kids(i)) { below.add(k.id); walk(k.id); } })(n.id);
  const outs = m.edges.filter((e) => e.source === n.id), ins = m.edges.filter((e) => e.target === n.id);
  const gnode = S.graph.nodes.find((x) => x.id === n.id);
  const rules = m.rules.filter((r) => r.node_ids.includes(n.id));
  const link = (e, other) => h('li', { class: 'row' }, h('span', { class: 'grow' }, e.label ? `${e.label}: ` : '', h('button', { class: 'link', onclick: () => reveal(other) }, labelOf(other))), h('button', { class: 'small', onclick: () => { S.sel = { kind: 'edge', id: e.id }; rerender(); } }, 'Edit'));
  const add = async (title, extra) => { const t = await promptBox(title, 'Name'); if (t) command({ op: 'add_step', label: t, ...extra }); };
  return [
    h('div', { class: 'small muted' }, [...ancestors(n.id)].reverse().map((a) => node(a).label).join(' › '), ` ${n.id}`),
    field('Name', input(n.label, (v) => v && updateEl('node', n.id, { label: v }), { maxlength: 200, 'data-testid': 'edit-label' })), status('node', n),
    comp ? h('div', { class: 'row', style: 'margin-bottom:10px' }, h('button', { class: 'primary', onclick: () => expand(n.id, !S.view.expanded.includes(n.id)) }, S.view.expanded.includes(n.id) ? 'Collapse' : 'Expand here'), h('button', { onclick: () => open(n.id) }, 'Open on its own')) : null,
    field(comp ? 'Lead' : 'Responsible', select([['', 'Not known'], ...m.roles.map((r) => [r.id, r.name]), ['+', 'Add a role…']], n.role_id, async (v) => { if (v === '+') { const t = await promptBox('Add a role', 'Role or team'); if (!t) return rerender(); const b = await command({ op: 'add_role', name: t }); if (b) await updateEl('node', n.id, { role_id: b.project.model.roles.at(-1).id }); } else save('role_id', (x) => x || null)(v); }, { 'data-testid': 'edit-role' })),
    field('Description', input(n.description, save('description'), { rows: 2 })),
    comp ? field(n.summary ? 'Summary when collapsed (written by hand)' : 'Summary when collapsed (automatic; type to replace)', input(n.summary, save('summary', (x) => x || null), { rows: 2, placeholder: gnode?.auto_summary || kids(n.id).map((k) => k.label).join(' → ') }))
      : [field('Type', select([['task', 'Activity'], ['decision', 'Decision'], ['subprocess', 'Subprocess'], ['start', 'Start'], ['end', 'End']], n.type, save('type'))),
        field('Inputs, one per line', input(n.inputs.join('\n'), save('inputs', lines), { rows: 2 })), field('Outputs, one per line', input(n.outputs.join('\n'), save('outputs', lines), { rows: 2 }))],
    field('Inside', select([['', 'Top level'], ...allNodes((x) => x.type === 'subprocess' && x.id !== n.id && !below.has(x.id))], n.parent_id, save('parent_id', (x) => x || null))),
    check('Exception path', n.exception, save('exception')), comp ? null : check('Work leaves this process here', n.external_handover, save('external_handover')),
    comp ? null : [h('h3', {}, 'Systems'), m.systems.map((x) => check(x.name, n.system_ids.includes(x.id), (on) => updateEl('node', n.id, { system_ids: on ? [...n.system_ids, x.id] : n.system_ids.filter((i) => i !== x.id) }))), h('button', { class: 'small', onclick: async () => { const t = await promptBox('Add a system', 'System'); if (t) command({ op: 'add_system', name: t, node_id: n.id }); } }, 'Add system')],
    h('h3', {}, 'Rules'), rules.map((r) => h('div', { style: 'margin-bottom:6px' }, r.text, ' ', pill(r.status))), h('button', { class: 'small', onclick: async () => { const t = await promptBox('Add a rule', 'Rule'); if (t) command({ op: 'add_rule', text: t, node_ids: [n.id] }); } }, 'Add rule'),
    comp ? null : [h('h3', {}, 'Leads to'), h('ul', { class: 'list' }, outs.map((e) => link(e, e.target))), h('button', { class: 'small', onclick: () => { S.connect = n.id; rerender(); } }, 'Connect to…'), ins.length ? [h('h3', {}, 'Comes from'), h('ul', { class: 'list' }, ins.map((e) => link(e, e.source)))] : null],
    questions([n.id, ...outs.map((e) => e.id)]), evidence(n),
    h('h3', {}, 'Change the flow'), h('div', { class: 'row' },
      n.type !== 'end' ? h('button', { onclick: () => add(n.type === 'decision' ? 'Add an outcome that leads to' : 'Add a step after this', { after_id: n.id }) }, n.type === 'decision' ? 'Add outcome' : 'Add step after') : null,
      n.type !== 'end' && !comp ? h('button', { onclick: () => add('Add an exception path to', { after_id: n.id, exception: true }) }, 'Add exception path') : null,
      comp || n.type === 'subprocess' ? h('button', { onclick: () => add(`Add a step inside ${n.label}`, { parent_id: n.id }) }, 'Add step inside') : null,
      comp ? h('button', { onclick: () => { S.sel = null; command({ op: 'ungroup', id: n.id }); } }, 'Ungroup') : null,
      h('button', { class: 'danger', 'data-testid': 'delete-node', onclick: async () => { if (comp && !(await confirmBox(`Delete “${n.label}”?`, `This also deletes the ${below.size} items inside it. You can undo it.`, 'Delete'))) return; S.sel = null; command({ op: 'delete_node', id: n.id }); } }, 'Delete')),
    !comp && n.type === 'task' ? h('div', { style: 'margin-top:10px' }, field('Move to after', select([['', 'Choose a step'], ...allNodes((x) => !kids(x.id).length && x.type !== 'end' && x.id !== n.id)], '', (v) => v && command({ op: 'move_after', id: n.id, after_id: v })))) : null,
  ];
}

function overview() {
  const m = S.project.model;
  const last = S.project.history.at(-1);
  const loose = m.nodes.filter((n) => !kids(n.id).length && !m.edges.some((e) => e.source === n.id || e.target === n.id));
  return [h('h2', {}, m.title), h('p', { class: 'muted', style: 'margin-top:4px' }, m.purpose),
    h('p', {}, 'Select a step, connection or lane to inspect and edit it. Shift-click several steps to group them.'),
    h('p', {}, 'Use + and − to show or hide detail in place. Double-click a subprocess to open it on its own.'),
    h('h3', {}, 'Teams'), m.roles.map((r) => h('div', { class: 'row', style: 'padding:3px 0' }, h('span', { class: 'grow' }, r.name, r.group ? h('span', { class: 'small muted' }, ` ${r.group}`) : ''), r.status === 'stated' ? null : pill(r.status), h('button', { class: 'small', onclick: () => roleDialog(r) }, 'Edit'))),
    h('button', { class: 'small', style: 'margin-top:6px', onclick: async () => { const t = await promptBox('Add a role', 'Role or team'); if (t) command({ op: 'add_role', name: t }); } }, 'Add role'),
    loose.length ? h('h3', {}, 'Steps with no connections') : h('div', { style: 'height:12px' }), loose.map((n) => h('div', {}, h('button', { class: 'link', onclick: () => reveal(n.id) }, n.label))),
    h('button', { class: 'small', onclick: async () => { const t = await promptBox('Add a step', 'Name'); if (t) command({ op: 'add_step', label: t, parent_id: S.graph.scope_id || null }); } }, 'Add unconnected step'),
    last ? [h('h3', {}, 'Last change'), h('p', { class: 'small' }, last.summary)] : null];
}
async function roleDialog(r) {
  const name = h('input', { type: 'text', value: r.name }), group = h('input', { type: 'text', value: r.group || '', placeholder: 'For example, Office' });
  const kind = select([['internal', 'Inside the organisation'], ['external', 'Outside the organisation']], r.kind, () => {});
  const v = await dialog('Edit role', h('div', {}, field('Name', name), field('Group (lanes in a group can be merged)', group), field('Kind', kind)), [
    { label: 'Delete role', cls: 'danger', value: () => 'delete' }, { label: 'Save', value: () => (name.value.trim() ? { name: name.value.trim(), group: group.value.trim() || null, kind: kind.value } : false) }]);
  if (v === 'delete') command({ op: 'delete', kind: 'role', id: r.id }); else if (v) updateEl('role', r.id, v);
}
