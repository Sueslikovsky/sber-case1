import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { launchBrowser } from './browser.mjs'
import { makeSession, url } from './checks.mjs'

const phrases = (await readFile(new URL('./voice-phrases.txt', import.meta.url), 'utf8'))
  .trim().toLowerCase().split(/\r?\n/)
assert.equal(phrases.length, 5)
const recordings = await Promise.all(phrases.map(async (_, i) =>
  (await readFile(new URL('./reports/voice/' + i + '.wav', import.meta.url))).toString('base64')
))

const browser = await launchBrowser()
try {
  const session = await makeSession(browser, { width:1280, height:800, name:'voice-flow' })
  try {
    await run(session)
    await session.checkResults({ cleanFailure: true })
  } catch (error) {
    await session.capture('error').catch(() => undefined)
    throw error
  } finally {
    await session.context.close()
  }
} finally {
  await browser.close()
}

async function run({ page, capture }) {
  // Replace only the microphone. No recognition results or interview responses are mocked.
  await page.addInitScript(files => {
    const sourceState = window.syntheticVoice = { count:0, ended:0 }
    Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
      value: async () => {
        const base64 = files[sourceState.count++]
        if (!base64) throw new Error('No more synthetic fixtures')
        const ctx = sourceState.ctx = new AudioContext()
        await ctx.resume()
        const source = ctx.createBufferSource()
        source.buffer = await ctx.decodeAudioData(Uint8Array.from(atob(base64), c => c.charCodeAt(0)).buffer)
        const dest = ctx.createMediaStreamDestination()
        source.connect(dest)
        source.onended = () => { sourceState.ended++ }
        source.start(ctx.currentTime + 0.25)
        sourceState.track = dest.stream.getAudioTracks()[0]
        return dest.stream
      }
    })
  }, recordings)

  const answer = page.locator('textarea[name=answer]')
  const review = page.getByTestId('review')
  const mic = page.getByTestId('voice')
  const heading = page.getByRole('heading', { level:1 }).first()
  const send = page.getByTestId('send')
  const posts = []
  page.on('request', request => {
    if (request.method() === 'POST' && /\/interview(?:\/|$)/.test(new URL(request.url()).pathname)) {
      posts.push(request.postDataJSON())
    }
  })
  await page.goto(url.href, { waitUntil:'domcontentloaded' })
  await page.getByTestId('stage-student').click()
  await page.getByRole('combobox').click()
  await page.getByRole('option',{name:'2 курс'}).click()
  await page.getByTestId('adult').click()
  await page.getByTestId('next').click()
  await mic.waitFor({ timeout:45000 })
  assert.equal(await page.evaluate(() => window.syntheticVoice.count), 0)
  assert.equal(posts.at(-1)?.answers?.length, 0, 'Expected a fresh interview.')
  assert.equal(posts.at(-1)?.minor,false)
  assert.equal(posts.at(-1)?.education?.year,'2')

  async function submit(text) {
    const question = await heading.innerText()
    assert.equal((await answer.inputValue()).trim().toLowerCase().replace(/[.!]$/, ''), text)
    const before = posts.length
    await send.click()
    await page.waitForFunction(previous => {
      if (document.querySelector('[data-testid=review]')) return true
      const next = document.querySelector('h1')?.innerText
      const field = document.querySelector('textarea[name=answer]')
      return next && next !== previous && field && !field.disabled && !field.value
    }, question, { timeout:60000 })
    assert.equal(posts.length, before + 1, 'Expected one submission per answer.')
    assert(JSON.stringify(posts.at(-1)).toLowerCase().includes(text), 'Submitted payload omitted the draft.')
    console.log('PASS', question, '→', text)
  }

  for (const [i, expected] of phrases.entries()) {
    await mic.waitFor()
    assert.equal(await answer.inputValue(), '')
    const before = posts.length
    await mic.click()
    await page.getByRole('button', { name:'Остановить запись' }).waitFor({ timeout:20000 })
    if (!i) await capture('00-recording')
    await page.waitForFunction(n => window.syntheticVoice.ended === n, i + 1, { timeout:12000 })
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/voice/transcribe') && r.request().method() === 'POST', { timeout:45000 }),
      mic.click()
    ])
    assert.equal(response.status(), 200)
    const { text } = await response.json()
    assert.equal(text.toLowerCase().replace(/[.!]$/, ''), expected, 'Unexpected transcript for synthetic WAV ' + i)
    await page.waitForFunction(value => document.querySelector('textarea[name=answer]')?.value.trim() === value, text)
    assert.equal(posts.length, before, 'Dictation submitted the answer without confirmation.')
    assert.equal(await page.evaluate(() => window.syntheticVoice.track.readyState), 'ended')
    await page.evaluate(() => window.syntheticVoice.ctx.close())
    await capture('0' + (i + 1) + '-draft')
    await submit(expected)
  }

  if (!(await review.isVisible())) {
    const clarification = 'мне важна обратная связь наставника и возможность совмещать работу с учёбой'
    await answer.fill(clarification)
    await submit(clarification)
  }
  await review.waitFor({ timeout:15000 })
  assert.equal(await page.evaluate(() => window.syntheticVoice.count), 5)
  await page.getByTestId('review-edit').click()
  const summary = (await review.innerText()).toLowerCase()
  for (const phrase of phrases) assert(summary.includes(phrase), 'Missing in review: ' + phrase)
  await capture('07-review')
  await page.getByTestId('edit-answer').first().click()
  await review.getByTestId('voice').waitFor()
  await review.getByRole('button',{name:'Отмена',exact:true}).click()
  await page.getByTestId('review-edit').click()
  await page.getByTestId('match-5').click()
    await page.getByTestId('confirm').click()
  await page.getByTestId('results').waitFor()
  assert((await page.getByTestId('choose').count()) >= 2)
  console.log('PASS five synthetic voice answers reached the review screen and produced career options.')
}
