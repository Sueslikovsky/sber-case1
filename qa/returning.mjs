import assert from 'node:assert/strict';
import { launchBrowser } from './browser.mjs';
import { makeSession, url } from './checks.mjs';

const browser = await launchBrowser();
try {
  const session = await makeSession(browser, { width: 1280, height: 720 });
  try {
    await returningStudent(session);
    await session.checkResults({ cleanFailure: true });
  } catch (error) {
    await session.capture('error').catch(() => undefined);
    throw error;
  } finally {
    await session.context.close();
  }
} finally {
  await browser.close();
}

async function returningStudent({ page, calls, capture }) {
  const test = id => page.getByTestId(id);
  const form = page.locator('form');
  const review = test('review');
  const replacement = 'Презентации в Figma';
  const goal = 'Подходит ли мне аналитика';

  async function submit(button) {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/api/interview') && r.request().method() === 'POST'),
      button.click(),
    ]);
    assert(response.ok(), 'Interview HTTP ' + response.status());
    const payload = await response.json();
    assert(['local','qwen'].includes(payload.mode));
    assert.deepEqual(calls.at(-1).tests, { logic: 8, numeric: 9 });
    return payload;
  }
  function experience(answers) {
    const saved = answers.filter(a => a.id === 'experience');
    assert.equal(saved.length, 1, 'Expected exactly one saved project.');
    return saved[0].text;
  }
  async function checkCorrection(result) {
    assert.equal(result.question, null);
    assert.equal(experience(calls.at(-1).answers), replacement);
    assert.deepEqual(result.profile.filter(f => f.id === 'experience').map(f => f.value), [replacement]);
    await review.getByText(replacement, { exact: true }).waitFor();
    assert.equal(await review.getByTestId('edit-answer').count(), 5);
  }

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await page.getByRole('button', { name: 'Попробовать на примере' }).click();
  await page.locator('input[name=university]').waitFor();
  const education = await form.innerText();
  assert.match(education, /Excel/i);
  assert.match(education, /8/, 'Logic score should be visible.');
  assert.match(education, /9/, 'Numeric score should be visible.');
  await capture('01-education');

  let result = await submit(page.getByRole('button', { name: 'Начать беседу' }));
  assert.deepEqual(calls.at(-1).answers, [], 'Wait for independent interests before including the previous project.');
  const asked = [];
  while (result.question) {
    const { id, text, examples } = result.question;
    assert.notEqual(id, 'experience', 'A known project must not be requested again.');
    assert(asked.length < 4, 'Expected a shorter interview for a returning student.');
    await page.getByRole('heading', { name: text, level: 1 }).waitFor();
    const choice = asked.length ? examples[0] : goal;
    assert(choice && examples.includes(choice), 'Expected a selectable example.');
    await test('example').filter({ hasText: choice }).first().click();
    assert.equal(await page.locator('textarea[name=answer]').inputValue(), choice);
    asked.push(id);
    result = await submit(test('send'));
  }
  assert.equal(asked.length, 4);
  const original = experience(calls.at(-1).answers);
  assert.match(original, /Excel/i);
  assert.equal(calls.findIndex(c=>c.answers.some(a=>a.id==='experience')), 2);
  assert.equal(new Set(asked).size, 4, 'Unexpected repeated question.');
  await review.waitFor();
  assert.equal(await review.getByTestId('edit-answer').count(), 5);
  await capture('02-review');
  await review.locator('.fact').filter({ hasText: original }).getByTestId('edit-answer').click();
  const correction = page.locator('textarea[name=correction]');
  assert.equal(await correction.inputValue(), original);
  await correction.fill(replacement);
  await checkCorrection(await submit(test('save-answer')));
  await capture('03-corrected');

  await page.getByRole('navigation').getByRole('button', { name: /Учёба/ }).click();
  await page.locator('input[name=university]').waitFor();
  for (const refresh of [false, true]) {
    if (refresh) await page.reload({ waitUntil: 'networkidle' });
    const visible = await form.innerText();
    assert(visible.includes(replacement), 'The updated project is missing on the education screen.');
    assert.doesNotMatch(visible, /Excel/i, 'The original project came back on the education screen.');
  }
  await capture('04-education-updated');
  await checkCorrection(await submit(test('next')));
  console.log('PASS returning student:', asked.join(' → '), 'and one updated project.');
}
