import assert from 'node:assert/strict';
import { launchBrowser } from './browser.mjs';
import { makeSession, url } from './checks.mjs';

const views = [
  { width: 1440, height: 900, demo: true, goal: 1 },
  { width: 390, height: 844, mobile: true, goal: 0 },
];

const browser = await launchBrowser();
try {
  const outcomes = await Promise.allSettled(views.map(run));
  const failures = outcomes.filter(r => r.status === 'rejected');
  if (failures.length) throw new AggregateError(failures.map(f => f.reason), 'Check qa/reports/');
  const [analyst, undecided] = outcomes.map(r => r.value);
  assert.notEqual(analyst, undecided, 'Different goals should change the follow-up question.');
  console.log('PASS adaptive dialogue');
} finally {
  await browser.close();
}

async function run(view) {
  const { page, context, calls, capture, checkResults } = await makeSession(browser, view);
  const test = id => page.getByTestId(id);
  const input = name => page.locator('input[name="' + name + '"]');
  const exampleProfile = page.getByRole('button', { name: 'Попробовать на примере' });
  const back = page.getByRole('button', { name: 'Назад', exact: true });
  const send = async () => {
    await test('send').scrollIntoViewIfNeeded();
    return view.mobile ? test('send').tap() : test('send').click();
  };
  const waitQuestion = text => page.getByRole('heading', { name: text, level: 1 }).waitFor();
  async function submit(action) {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/api/interview') && r.request().method() === 'POST'),
      action(),
    ]);
    assert(response.ok(), 'Non-2xx response ' + response.status());
    const payload = await response.json();
    assert(['local','qwen'].includes(payload.mode), 'Check in local or Qwen mode.');
    return payload;
  }
  try {
    await page.goto(url.href, { waitUntil: 'networkidle' });
    await input('firstName').waitFor();
    await capture('01-entry');
    const form = page.locator('form.profileForm');
    assert.equal(await form.evaluate(f => f.checkValidity()), false, 'Empty profile must be invalid.');
    await input('firstName').fill('Злата');
    await input('lastName').fill('Кинотестова');
    await input('email').fill('wrong');
    assert.equal(await form.evaluate(f => f.checkValidity()), false, 'Invalid email should block registration.');
    await input('email').fill('smoke-test@example.com');
    assert.equal(await form.evaluate(f => f.checkValidity()), true, 'Contact details are sufficient for step one.');
    assert.deepEqual(await form.locator('input').evaluateAll(fields=>fields.map(f=>f.name)), ['firstName','lastName','email']);
    assert.doesNotMatch(await form.innerText(), /паспорт|документ/i);
    if (view.demo) {
      await page.evaluate(()=>{
        const key='pulse.student.v3'
        const session=JSON.parse(sessionStorage.getItem(key))
        session.person.documentDemo=true
        sessionStorage.setItem(key,JSON.stringify(session))
      })
      await page.reload({waitUntil:'networkidle'})
      await input('firstName').waitFor()
      assert.equal(await input('firstName').inputValue(),'Злата')
      assert.equal(await page.evaluate(()=>Object.hasOwn(JSON.parse(sessionStorage.getItem('pulse.student.v3')).person,'documentDemo')),false)
      assert.equal(await test('document-toggle').count(),0)
    }
    await capture('02-profile');
    await test('next').click();
    await input('university').fill('УрФУ');
    await input('area').fill('Бизнес-информатика');
    await test('next').click();
    await page.getByRole('alert').getByText(/курс/).waitFor();
    await page.getByRole('combobox').click();
    await page.getByRole('option',{name:'3 курс'}).click();
    await capture('03-education');
    const first = await submit(() => test('next').click());
    assert.equal(first.question?.id, 'goal');
    assert.deepEqual(calls.at(-1).education, { area: 'Бизнес-информатика', year: '3' });
    await test('example').first().waitFor();
    assert(await test('send').isDisabled(), 'Empty answer should not be sent.');
    await capture('04-chat');
    const answer = page.locator('textarea[name=answer]');
    let response = first;
    let count = 0;
    let followup;
    let draft;
    while (response.question) {
      const current = response.question;
      assert(count < 8, 'The dialogue did not end after 8 answers.');
      await waitQuestion(current.text);
      if (count === 1) followup = current.text;
      if (count === 2 && view.demo) {
        // A round trip through two saved answers must not erase the second one.
        await back.click();
        await waitQuestion(followup);
        assert.equal(await answer.inputValue(), draft);
        await back.click();
        await waitQuestion(first.question.text);
        assert.equal(await answer.inputValue(), first.question.examples[view.goal]);
        await send();
        await waitQuestion(followup);
        assert.equal(await answer.inputValue(), draft, 'Second answer was lost on unchanged resubmission.');
        await send();
        await waitQuestion(current.text);
      }
      if (!count) {
        await test('example').nth(view.goal).click();
        assert.equal(await answer.inputValue(), current.examples[view.goal]);
      } else if (count === 1) {
        await answer.fill(view.demo
          ? 'Мне нравится искать причины в числах. Я строила сводные таблицы в Excel и писала запросы SQL.'
          : 'Я бы спросила студентов, где они запутались, и проверила форму регистрации вместе с ними.');
        draft = await answer.inputValue();
        await page.reload({ waitUntil: 'networkidle' });
        assert.equal(await answer.inputValue(), draft);
        await page.getByRole('navigation').getByRole('button', { name: /О тебе/ }).click();
        await input('firstName').waitFor();
        assert.equal(await input('firstName').inputValue(), 'Злата');
        assert(!(await exampleProfile.isVisible()), 'An existing interview could be overwritten by the demo profile.');
        await test('next').click();
        await input('university').waitFor();
        await test('next').click();
        await waitQuestion(current.text);
        assert.equal(await answer.inputValue(), draft, 'Returning through the profile erased the draft.');
        await page.getByRole('button', { name: 'Мои ответы' }).click();
        assert((await page.getByRole('dialog').innerText()).includes(first.question.examples[view.goal]));
        await page.keyboard.press('Escape');
        await capture('05-chat-answer');
      } else if (current.examples.length) {
        await test('example').first().click();
        assert((await answer.inputValue()).trim());
      } else {
        await answer.fill('В учебном проекте я сравнила отзывы, подготовила отчёт и объяснила результат команде.');
      }
      response = await submit(send);
      count += 1;
    }
    assert(count >= 3, 'Interview finished before gathering enough information.');
    assert(response.profile.length >= 2, 'No profile evidence to review.');
    await test('review').waitFor();
    await capture('06-review');
    const edit = test('review').getByTestId('edit-answer').last();
    await edit.click();
    const correction = page.locator('textarea[name=correction]');
    await correction.fill('Мне важны регулярная обратная связь наставника и гибкий график, чтобы совмещать работу с учёбой.');
    assert(await test('confirm').isDisabled(), 'An unsaved correction should prevent confirmation.');
    await capture('07-correction');
    const result = await submit(() => test('save-answer').click());
    assert.equal(result.question, null);
    const corrected = calls.at(-1);
    assert(corrected.finish && corrected.answers.some(a => a.text.includes('гибкий график')));
    await test('confirm').click();
    await test('results').waitFor();
    await capture('08-results');
    assert(result.roles.length >= 2 && result.roles.length <= 3);
    for (const role of result.roles) {
      assert((await test('results').innerText()).includes(role.title), 'Role missing: ' + role.title);
    }
    await page.getByRole('button', { name: 'Исправить ответы' }).click();
    await test('review').waitFor();
    await page.getByRole('button', { name: 'История ответов' }).click();
    assert((await page.getByRole('dialog').innerText()).includes('гибкий график'), 'History should show the correction.');
    await page.keyboard.press('Escape');
    await test('confirm').click();
    await page.getByRole('button', { name: 'Начать заново' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Очистить', exact: true }).click();
    await input('firstName').waitFor();
    await page.reload({ waitUntil: 'networkidle' });
    assert.equal(await input('firstName').inputValue(), '');
    assert.equal(await input('email').inputValue(), '');
    if (view.demo) {
      await exampleProfile.click();
      await submit(() => test('next').click());
      assert.deepEqual(calls.at(-1).tests, { logic: 8, numeric: 9 });
    }
    await checkResults({ cleanFailure: true });
    return followup;
  } catch (error) {
    await capture('error').catch(() => undefined);
    throw new Error(view.width + ' px: ' + error.message, { cause: error });
  } finally {
    await context.close();
  }
}
