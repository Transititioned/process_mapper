// Starts a real server on a spare port with an empty data folder, and a real browser.
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
export const ROOT = path.resolve(import.meta.dirname, '../..');

export async function boot(viewport = { width: 1440, height: 900 }) {
  const port = await new Promise((res) => { const s = net.createServer().listen(0, '127.0.0.1', () => { const { port: p } = s.address(); s.close(() => res(p)); }); });
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'workfriend-'));
  const env = { ...process.env }; delete env.ANTHROPIC_API_KEY; delete env.ANTHROPIC_AUTH_TOKEN; // always the no-API path
  const server = spawn(process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3'), ['-m', 'workfriend', '--port', port, '--data', dir], { cwd: ROOT, env, stdio: 'ignore' });
  const url = `http://127.0.0.1:${port}/`;
  for (let i = 0; ; i++) { try { await fetch(url); break; } catch { if (i > 80) throw new Error('server did not start'); await new Promise((r) => setTimeout(r, 100)); } }
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport, acceptDownloads: true, deviceScaleFactor: Number(process.env.SCALE || 1) });
  const page = await context.newPage();
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto(url);
  return { page, url, errors, dir, stop: async () => { await browser.close(); server.kill(); fs.rmSync(dir, { recursive: true, force: true }); } };
}

export async function loadSample(page) {
  await page.click('#use-sample'); await page.click('#start'); await page.waitForSelector('#to-clarify');
}
export async function answerAll(page) {
  await page.click('[data-tab=clarify]');
  while (await page.locator('[data-question]').count()) {
    for (const c of await page.locator('[data-question]').all()) await c.locator('.suggest').first().click();
    const rev = await page.getByTestId('saved').textContent();
    await page.click('#submit-answers');
    await page.waitForFunction((x) => document.querySelector('[data-testid=saved]')?.textContent !== x, rev);
  }
}
export async function toMap(page) { await page.click('[data-tab=clarify]'); await page.click('#proceed'); await page.waitForSelector('.world .node'); }
export const shown = (page) => page.$$eval('.world .node', (ns) => ns.map((n) => n.dataset.id).sort());
export const settle = (page, sel) => page.waitForSelector(sel, { state: 'attached' });
export const gone = (page, sel) => page.waitForSelector(sel, { state: 'detached' });
