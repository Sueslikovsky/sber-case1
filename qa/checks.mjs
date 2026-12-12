import assert from 'node:assert/strict';
import { mkdir, rm } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const reports = fileURLToPath(new URL('./reports/', import.meta.url));
export const url = new URL(process.env.PULSE_URL || 'http://127.0.0.1:8784/');
assert(['localhost', '127.0.0.1', '[::1]'].includes(url.hostname), 'Use a local server only.');

export async function makeSession(browser, options) {
  const { width, height, mobile = false } = options;
  const out = join(reports, options.name || String(width));
  await mkdir(out, { recursive: true });
  const context = await browser.newContext({
    locale: 'ru-RU',
    reducedMotion: 'reduce',
    serviceWorkers: 'block',
    viewport: { width, height },
    isMobile: mobile && browser.browserType().name() === 'chromium',
    hasTouch: mobile,
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(7500);
  const errors = [];
  const calls = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('response', r => {
    if (r.status() >= 400 && new URL(r.url()).pathname !== '/favicon.ico') {
      errors.push(r.status() + ' ' + new URL(r.url()).pathname);
    }
  });
  await context.route('**/*', async route => {
    const request = route.request();
    const target = new URL(request.url());
    if (target.hostname && !['localhost', '127.0.0.1', '[::1]'].includes(target.hostname)) {
      errors.push('External request to ' + target.hostname);
      return route.abort();
    }
    if (target.pathname === '/api/interview' && request.method() === 'POST') {
      const body = request.postDataJSON();
      const invalid = Object.keys(body).filter(k => !['education', 'answers', 'tests', 'finish', 'minor'].includes(k));
      if (invalid.length) errors.push('Unexpected request fields: ' + invalid.join(', '));
      if (/passport|documentDemo|document_confirmed|surname|firstName|ФИО|@example\.com|Кинотестов|Злата|9918305149|документ №/i.test(JSON.stringify(body))) {
        errors.push('Personal information found in the interview request');
      }
      calls.push(body);
    }
    return route.continue();
  });

  async function capture(name) {
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    });
    const layout = await page.evaluate(() => {
      const root = document.documentElement;
      const clipped = [...document.querySelectorAll('button, input, textarea, select, h1, h2')].filter(el => {
        const r = el.getBoundingClientRect();
        return r.width && r.height && (r.left < -1 || r.right > root.clientWidth + 1);
      }).map(el => el.tagName + '.' + el.className);
      return { overflow: root.scrollWidth - root.clientWidth, clipped };
    });
    await page.screenshot({ path: join(out, name + '.png'), fullPage: true, animations: 'disabled' });
    if (layout.overflow > 1 || layout.clipped.length) {
      errors.push(name + ': ' + JSON.stringify(layout));
    }
  }

  async function checkResults({ cleanFailure = false } = {}) {
    assert.deepEqual(errors, [], width + ' px: ' + errors.join('; '));
    if (cleanFailure) await rm(join(out, 'error.png'), { force: true });
    console.log('PASS', width + 'x' + height, calls.length, 'interview requests.', out);
  }
  return { page, context, calls, errors, capture, checkResults };
}
