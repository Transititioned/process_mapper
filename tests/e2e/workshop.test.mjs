// The acceptance journey from the brief, in a real browser.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { boot, loadSample, toMap, shown, settle, gone, answerAll } from './harness.mjs';

const N = (id) => `.world .node[data-id="${id}"]`;
const act = (page, a, t) => page.locator(`.world [data-act="${a}"][data-target="${t}"]`).press('Enter');
const zoom = (page) => page.getByTestId('zoom-level').textContent();
const transform = (page) => page.$eval('.world', (e) => e.getAttribute('transform'));

test('workshop journey', async (t) => {
  const { page, errors, stop } = await boot();
  let broken = false; // each step builds on the last, so stop at the first failure
  const step = (name, fn) => t.test(name, { skip: broken }, async () => { broken = true; await fn(); broken = false; });
  try {
    await step('1. extract, answer one question, defer another', async () => {
      await loadSample(page);
      assert.ok(await page.locator('.source mark').count() > 3);
      await page.click('#to-clarify');
      await page.locator('[data-question=q-discrepancy] .suggest').click();
      await page.locator('[data-question=q-credit-release] [data-action=defer]').click();
      await page.click('#submit-answers');
      await page.waitForSelector('[data-q-row=q-credit-release]');
      assert.match(await page.locator('[data-q-row=q-credit-release]').textContent(), /deferred/);
      assert.match(await page.getByTestId('changes').textContent(), /Resolve discrepancy/);
      assert.match(await page.getByTestId('gate').textContent(), /provisional/);
    });
    await step('2. provisional map, narrative, register and traceability', async () => {
      await toMap(page);
      assert.match(await page.getByTestId('provisional').textContent(), /unresolved/);
      await page.click('[data-tab=register]');
      assert.match(await page.locator('[data-q-row=q-credit-release]').textContent(), /deferred/);
      assert.ok(await page.locator('[data-finding^=missing_owner]').count() >= 1);
      await page.click('[data-tab=narrative]');
      assert.match(await page.getByTestId('narrative').textContent(), /Owner not yet known/);
      await page.locator('[data-node-ref=resolve-discrepancy] button').click(); // narrative -> map -> evidence -> source
      await settle(page, `${N('resolve-discrepancy')}.sel`);
      const insp = page.getByTestId('inspector');
      assert.match(await insp.textContent(), /the warehouse resolves the discrepancy/);
      assert.match(await insp.textContent(), /Warehouse Supervisor owns it/);
      await insp.getByText('Show in source').first().click();
      assert.match(await page.locator('dialog mark.focus').textContent(), /quantities do not match/);
      await page.keyboard.press('Escape');
      await page.click('[data-preset=detailed]');
      await settle(page, N('stock-transfer'));
      await page.locator(N('stock-transfer')).press('Enter');
      assert.match(await page.getByTestId('status').textContent(), /Inferred, not confirmed/);
    });
    await step('3. executive, operational, detailed and back by breadcrumb; one expansion', async () => {
      await answerAll(page);
      const late = page.locator('[data-q-row=q-credit-release]'); // the deferred question is still answerable
      await late.getByText('Answer', { exact: true }).click();
      await page.locator('dialog .suggest').click(); await page.locator('dialog .primary').click();
      await page.waitForFunction(() => /answered/.test(document.querySelector('[data-q-row=q-credit-release]')?.textContent));
      await toMap(page);
      await page.click('[data-preset=executive]'); await settle(page, N('fulfil-order'));
      assert.deepEqual(await shown(page), ['fulfil-order', 'receive-order', 'receive-payment']);
      await page.locator(N('fulfil-order')).dblclick(); await settle(page, N('pick-and-pack'));
      await page.locator(N('pick-and-pack')).dblclick(); await settle(page, N('pick-items'));
      assert.match(await page.getByTestId('crumbs').textContent(), /Order to payment›Fulfil order›Pick and pack/);
      await page.getByTestId('crumbs').getByText('Fulfil order').click(); await settle(page, N('pick-and-pack'));
      await page.getByTestId('crumbs').getByText('Order to payment').click(); await settle(page, N('receive-payment'));
      await page.click('[data-preset=operational]'); await settle(page, N('pick-and-pack'));
      const before = await shown(page);
      await act(page, 'expand', 'pick-and-pack'); await settle(page, N('pick-items'));
      const after = await shown(page);
      assert.deepEqual(before.filter((x) => !after.includes(x)), ['pick-and-pack']);
      for (const id of ['check-credit', 'resolve-shortage', 'dispatch-order']) assert.ok(after.includes(id), id);
    });
    await step('4. black-box Finance, keep its handovers, restore it; cross-lane subprocess', async () => {
      await act(page, 'expand', 'check-credit'); await settle(page, N('credit-decision'));
      const before = await shown(page);
      await act(page, 'lane', 'finance'); await gone(page, N('credit-decision'));
      const now = await shown(page);
      assert.ok(now.includes('lane:finance') && now.includes('pick-items'));
      const labels = await page.$$eval('.world .elabel', (e) => e.map((x) => [...x.querySelectorAll('text')].map((y) => y.textContent).join(' ')));
      for (const l of ['Credit released', 'Fulfilled order']) assert.ok(labels.some((x) => x.includes(l)), `${l} in ${labels}`);
      await page.locator(`${N('lane:finance')}`).first().press('Enter');
      assert.match(await page.getByTestId('inspector').textContent(), /11 steps hidden[\s\S]*Comes in[\s\S]*Fulfilled order[\s\S]*Goes out[\s\S]*Credit released/);
      await act(page, 'lane', 'finance'); await settle(page, N('credit-decision'));
      assert.deepEqual(await shown(page), before);
      await act(page, 'expand', 'resolve-shortage'); await settle(page, N('customer-consent'));
      const spans = await page.evaluate(async () => { const { L } = await import('/static/js/canvas.js'); const f = L.frames.find((x) => x.id === 'resolve-shortage'); return [f.l0, f.l1]; });
      assert.ok(spans[1] - spans[0] >= 2, 'frame spans customer to warehouse');
      await act(page, 'collapse', 'resolve-shortage'); await gone(page, N('customer-consent'));
    });
    await step('5. visual zoom never changes what is shown', async () => {
      const before = await shown(page), note = await page.getByTestId('view-note').textContent();
      await page.getByText('Reset', { exact: true }).click();
      assert.equal(await zoom(page), '100%');
      await page.getByLabel('Zoom in').click(); await page.getByLabel('Zoom in').click();
      assert.equal(await zoom(page), '156%');
      const box = await page.getByTestId('canvas').boundingBox(), t0 = await transform(page);
      await page.mouse.move(box.x + 420, box.y + 300); await page.mouse.down(); await page.mouse.move(box.x + 260, box.y + 240, { steps: 4 }); await page.mouse.up();
      assert.notEqual(await transform(page), t0);
      await page.mouse.wheel(0, 120);
      await page.getByText('Fit', { exact: true }).click();
      const fits = await page.evaluate(() => { const c = document.querySelector('.canvas').getBoundingClientRect(), w = document.querySelector('.world').getBoundingClientRect(); return w.left >= c.left - 1 && w.right <= c.right + 1 && w.top >= c.top - 1 && w.bottom <= c.bottom + 1; });
      assert.ok(fits, 'whole view visible after Fit');
      assert.deepEqual(await shown(page), before);
      assert.equal(await page.getByTestId('view-note').textContent(), note);
    });
    await step('6. a detailed edit shows in broader views', async () => {
      await page.locator(N('pick-items')).press('Enter');
      const label = page.getByTestId('edit-label');
      await label.fill('Pick items by zone'); await label.press('Enter');
      await page.waitForFunction(() => document.querySelector('.node[data-id="pick-items"]')?.textContent.includes('by zone'));
      await page.getByText('Add step after').click();
      await page.locator('dialog input').fill('Label the crate'); await page.locator('dialog .primary').click();
      await settle(page, '.world .node[data-id="n-label-the-crate"]');
      await page.click('[data-preset=operational]'); await gone(page, N('pick-items'));
      assert.match(await page.locator(N('pick-and-pack')).textContent(), /Pick items by\s*zone/);
      await page.click('[data-tab=register]');
      assert.match(await page.locator('.page').textContent(), /Model checks \(0 to review\)/);
      await page.click('[data-tab=narrative]');
      assert.match(await page.getByTestId('narrative').textContent(), /pick items by zone[\s\S]*label the crate/i);
      assert.match(await page.getByTestId('narrative').textContent(), /£5,000/); // unrelated facts intact
      await page.click('[data-tab=map]'); await settle(page, N('pick-and-pack'));
    });
    await step('7. reload restores process and view; exports match the screen', async () => {
      await act(page, 'lane', 'finance'); await gone(page, N('invoice-order'));
      await page.getByLabel('Zoom out').click();
      const before = await shown(page), tr = await transform(page);
      await page.waitForTimeout(600); // debounced view save
      await page.reload(); await settle(page, N('lane:finance'));
      assert.deepEqual(await shown(page), before);
      assert.equal(await transform(page), tr);
      const grab = async (label) => { await page.getByTestId('export').click(); const [d] = await Promise.all([page.waitForEvent('download'), page.getByText(label).click()]); return { name: d.suggestedFilename(), data: fs.readFileSync(await d.path()) }; };
      const svg = (await grab('Current view as SVG')).data.toString();
      assert.match(svg, /^<svg/); assert.match(svg, /Finance/); assert.match(svg, /PROVISIONAL/); assert.match(svg, /Label the/);
      assert.ok(!/invoice-order|Invoice fulfilled/.test(svg), 'hidden steps are not in the picture');
      const png = await grab('Current view as PNG');
      assert.equal(png.data.subarray(1, 4).toString(), 'PNG');
      assert.ok(png.data.readUInt32BE(16) > 3000, 'exported at double size');
      const json = JSON.parse((await grab('Full model as JSON')).data);
      assert.ok(json.project.model.nodes.some((n) => n.id === 'invoice-order'), 'the JSON is the whole model');
      assert.ok(json.project.model.nodes.some((n) => n.label === 'Label the crate'));
      assert.deepEqual(json.view.collapsed_roles, ['finance']);
    });
    await step('8. presentation mode', async () => {
      await page.getByText('Present', { exact: true }).click(); await gone(page, '.top');
      assert.equal(await page.locator('.side').isVisible(), false);
      await act(page, 'lane', 'finance'); await settle(page, N('invoice-order')); // still interactive
      await page.getByText('Exit presentation').click(); await settle(page, '.top');
    });
    assert.deepEqual(errors, []);
  } finally { await stop(); }
});
