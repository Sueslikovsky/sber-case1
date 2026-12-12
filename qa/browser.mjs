import { createRequire } from 'node:module';
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const packaged = join(homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

function playwright() {
  try {
    return require('playwright');
  } catch (error) {
    if (error.code === 'MODULE_NOT_FOUND' && existsSync(packaged)) return require(packaged);
    throw error;
  }
}

export async function launchBrowser() {
  const { chromium, firefox } = playwright();
  const explicitBrowser = process.env.PULSE_BROWSER;
  const binaries = [
    [explicitBrowser?.toLowerCase().includes('firefox') ? firefox : chromium, explicitBrowser],
    [chromium, chromium.executablePath()],
    [chromium, 'C:/Program Files/Google/Chrome/Application/chrome.exe'],
    [chromium, 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'],
    [firefox, firefox.executablePath()],
    [firefox, join(homedir(), 'AppData/Local/ms-playwright/firefox-1538/firefox/firefox.exe')],
  ];
  const entry = binaries.find(([, binary]) => binary && existsSync(binary));
  if (!entry) throw Error('Playwright browsers missing. Run npx playwright install chromium in qa/.');
  const [engine, executablePath] = entry;
  return engine.launch({ headless: true, executablePath, timeout: 12_000 });
}

if (fileURLToPath(import.meta.url) === process.argv[1]) {
  const browser = await launchBrowser();
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.setContent('<title>QA</title><p>Проверка</p>');
    const png = await page.screenshot();
    console.log(await page.title(), browser.browserType().name(), browser.version(), png.length, 'bytes');
  } finally {
    await browser.close();
  }
}
