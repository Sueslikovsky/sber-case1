import { launchBrowser } from './browser.mjs';
import { makeSession, url } from './checks.mjs';

const browser = await launchBrowser();
try {
  const views = [
    { width: 1440, height: 900 },
    { width: 390, height: 844, mobile: true },
  ];
  await Promise.all(views.map(async view => {
    const s = await makeSession(browser, view);
    await s.page.goto(url.href, { waitUntil: 'networkidle' });
    await s.capture('entry');
    await s.checkResults();
    await s.context.close();
  }));
} finally {
  await browser.close();
}
