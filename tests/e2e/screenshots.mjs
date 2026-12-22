// Regenerates docs/screenshots:  SCALE=2 node tests/e2e/screenshots.mjs
import path from 'node:path';
import fs from 'node:fs';
import { ROOT, boot, loadSample, answerAll, toMap, settle, gone } from './harness.mjs';

const { page, stop } = await boot({ width: 1600, height: 900 });
const shot = async (name) => { await page.waitForTimeout(150); await page.screenshot({ path: path.join(ROOT, 'docs/screenshots', `${name}.png`) }); };
const exported = async (name) => {
  await page.getByTestId('export').click();
  const [d] = await Promise.all([page.waitForEvent('download'), page.getByText('Current view as PNG').click()]);
  fs.copyFileSync(await d.path(), path.join(ROOT, 'docs/screenshots', `${name}.png`));
};
const fit = () => page.getByText('Fit', { exact: true }).click();
const act = (a, t) => page.locator(`.world [data-act="${a}"][data-target="${t}"]`).press('Enter');
const node = (id) => `.world .node[data-id="${id}"]`;
try {
  await loadSample(page); await page.click('#to-clarify');
  await page.locator('[data-question] .suggest').first().click(); await shot('1-clarify');
  await toMap(page); await page.click('[data-preset=operational]'); await settle(page, node('check-stock')); await fit(); await shot('2-provisional-map');
  await answerAll(page); await toMap(page);
  await page.click('[data-preset=executive]'); await settle(page, node('receive-payment')); await shot('3-executive');
  await page.click('[data-preset=operational]'); await settle(page, node('pick-and-pack')); await fit(); await shot('4-operational'); await exported('4b-operational-exported');
  await page.locator(node('pick-and-pack')).press('Enter'); await page.getByText('Open on its own').click(); await settle(page, node('pick-items'));
  await page.locator(node('resolve-discrepancy')).press('Enter'); await shot('5-detailed-pick-and-pack');
  await page.getByTestId('crumbs').getByText('Order to payment').click(); await settle(page, node('receive-payment')).catch(() => {});
  await page.click('[data-preset=operational]'); await settle(page, node('pick-and-pack'));
  await act('expand', 'pick-and-pack'); await settle(page, node('pick-items'));
  await act('lane', 'sales'); await settle(page, node('lane:sales')); await act('lane', 'finance'); await gone(page, node('check-credit'));
  await fit(); await shot('6-sales-and-finance-collapsed');
  await exported('7-exported-collapsed');
  await page.click('[data-tab=register]'); await shot('8-register');
} finally { await stop(); }
