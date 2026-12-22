// Editing controls, own text without AI, and refusals.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boot, loadSample, toMap, settle, gone, shown } from './harness.mjs';

const N = (id) => `.world .node[data-id="${id}"]`;
const ok = async (page, value) => { await page.locator('dialog input').first().fill(value); await page.locator('dialog .primary').click(); };

test('own text, no AI configured', async () => {
  const { page, errors, stop } = await boot();
  try {
    assert.ok(await page.locator('input[value=anthropic]').isDisabled());
    await page.click('#start');
    await page.getByText('Paste or import some text first.').waitFor();
    await page.fill('#new-text', 'Nothing useful here.'); await page.click('#start');
    await page.getByText(/No steps were recognised/).waitFor(); // and the text is still there to correct
    await page.locator('textarea').fill('Reception logs the call. <img src=x onerror=alert(1)> If the fault is urgent, the engineer visits the site. We never charge for visits.');
    await page.getByText('Find the process').click();
    await page.waitForSelector('#to-clarify');
    const text = await page.locator('.page').textContent();
    assert.match(text, /Rule-based draft \(no AI\)/); assert.match(text, /We never charge for visits/); assert.match(text, /<img src=x/);
    assert.equal(await page.locator('.page img').count(), 0);
    await page.click('#to-clarify');
    const q = page.locator('[data-question]').first();
    await q.locator('textarea').fill('The planner books it for next week.'); await page.click('#submit-answers');
    await page.getByText(/saved but not applied/).waitFor();
    assert.match(await page.locator('.page').textContent(), /Not in the map yet/);
    assert.deepEqual(errors.filter((e) => !e.includes('422')), []);
  } finally { await stop(); }
});

test('editing controls', async () => {
  const { page, errors, stop } = await boot();
  try {
    await loadSample(page); await toMap(page);
    await page.click('[data-preset=detailed]'); await settle(page, N('pick-items'));
    // role
    await page.locator(N('credit-decision')).press('Enter');
    await page.getByTestId('edit-role').selectOption('finance');
    await page.waitForFunction(() => document.querySelector('[data-testid=saved]').textContent.includes('revision 3'));
    // connect on the map, with an outcome label
    await page.locator(N('customer-consent')).press('Enter');
    await page.getByText('Connect to…').click();
    await page.locator(N('shortage-option')).press('Enter');
    await ok(page, 'Declined');
    await page.waitForFunction(() => [...document.querySelectorAll('.world .elabel')].some((e) => e.textContent.includes('Declined')));
    // connection: relabel and delete
    await page.locator('.world .edge[data-edge="e-customer-consent-shortage-option"]').press('Enter');
    const outcome = page.getByLabel('Outcome'); await outcome.fill('Not agreed'); await outcome.press('Enter');
    await page.waitForFunction(() => [...document.querySelectorAll('.world .elabel')].some((e) => e.textContent.includes('Not agreed')));
    await page.getByText('Delete connection').click(); await gone(page, '.world .edge[data-edge="e-customer-consent-shortage-option"]');
    // group two steps, by shift-click
    await page.getByText('Fit', { exact: true }).click();
    const centre = async (id) => { const b = await page.locator(`${N(id)} .shape`).boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
    await page.mouse.click(...await centre('pick-items'));
    await page.keyboard.down('Shift'); await page.mouse.click(...await centre('verify-items')); await page.keyboard.up('Shift');
    await page.getByText('2 selected').waitFor();
    await page.getByRole('button', { name: 'Group into a subprocess' }).click(); await ok(page, 'Pick and verify');
    await settle(page, N('sp-pick-and-verify'));
    // a refused edit says why and changes nothing
    const rev = await page.getByTestId('saved').textContent();
    await page.locator(N('sp-pick-and-verify')).press('Enter');
    await page.getByTestId('delete-node').click(); await page.locator('dialog button', { hasText: 'Cancel' }).click();
    assert.equal(await page.getByTestId('saved').textContent(), rev);
    // delete and undo
    const before = await shown(page);
    await page.locator(N('allocate-stock')).press('Enter'); await page.getByTestId('delete-node').click(); await gone(page, N('allocate-stock'));
    await page.getByTestId('undo').click(); await settle(page, N('allocate-stock'));
    assert.deepEqual(await shown(page), before);
    // merge a role group
    await page.locator('[data-group-toggle=Office]').click(); await settle(page, N('lane:group:Office'));
    // accept a finding
    await page.click('[data-tab=register]');
    const f = page.locator('[data-finding^=dead_end]').first(); await f.getByText('Accept as intended').click(); await ok(page, 'Finance handles it outside this process');
    await page.getByText('Finance handles it outside this process').waitFor();
    assert.deepEqual(errors, []);
  } finally { await stop(); }
});
