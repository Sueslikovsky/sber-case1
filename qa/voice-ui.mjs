import { readFile } from 'node:fs/promises'
import assert from 'node:assert/strict'
import { launchBrowser } from './browser.mjs'
import { makeSession, url } from './checks.mjs'

// A synthetic stream only. No permissions are granted to the browser or OS.
const wav = await readFile(new URL('./reports/voice/0.wav', import.meta.url))
const browser = await launchBrowser()
try {
  const { page, context, calls, capture, checkResults } = await makeSession(browser, {
    width: 1280, height: 720, name: 'voice'
  })
  await page.addInitScript(base64 => {
    window.fakeAudio = { count: 0, browserStarts: 0 }
    const audio = window.fakeAudio
    // Test the fallback prompt without ever invoking a real speech provider.
    Object.defineProperty(window, 'SpeechRecognition', { value: class {
      start() {
        audio.browserStarts++
        setTimeout(() => this.onresult({ results: [[{ transcript: 'запасной режим' }]] }), 50)
      }
      abort() {}
      stop() {}
    } })
    Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
      value: async () => {
        audio.count++
        if (audio.denied) throw new DOMException('Denied', 'NotAllowedError')
        const ctx = new AudioContext()
        audio.ctx = ctx
        await ctx.resume()
        const source = ctx.createBufferSource()
        source.buffer = await ctx.decodeAudioData(Uint8Array.from(atob(base64), c => c.charCodeAt(0)).buffer)
        const dest = ctx.createMediaStreamDestination()
        source.connect(dest)
        source.onended = () => { audio.ended = true }
        source.start(ctx.currentTime + 0.25)
        audio.track = dest.stream.getAudioTracks()[0]
        return dest.stream
      }
    })
  }, wav.toString('base64'))
  try {
    await page.goto(url.href, { waitUntil:'networkidle' })
    assert.equal(await page.locator('input[name=email],input[name=firstName],input[name=lastName]').count(), 0)
    await page.getByTestId('stage-student').click()
    await page.getByRole('combobox').press('1')
    await page.getByTestId('minor').click()
    assert.equal(await page.getByTestId('guardian').getAttribute('aria-checked'),'false')
    await page.getByTestId('next').click()
    const mic = page.getByTestId('voice')
    const note = page.getByTestId('voice-notice')
    const answer = page.locator('textarea[name=answer]')
    await mic.waitFor()
    assert.equal(calls.at(-1).minor,true)
    assert.equal(calls.at(-1).education.year,'1')
    assert(!Object.hasOwn(calls.at(-1),'guardian'))
    await answer.fill('Моя цель.')
    assert.equal(await page.evaluate(() => window.fakeAudio.count), 0)
    const before = calls.length
    await mic.click()
    await page.getByRole('button', { name:'Остановить запись' }).waitFor({ timeout:15000 })
    assert(await page.getByTestId('send').isDisabled())
    assert(await page.getByTestId('example').first().isDisabled(),'Quick answers must not submit during dictation')
    await answer.press('Enter')
    assert.equal(calls.length, before, 'Enter should not send while recording')
    await capture('recording')
    await page.waitForFunction(() => window.fakeAudio.ended)
    const [response]=await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/voice/transcribe'),{timeout:45000}),
      mic.click({timeout:5000})
    ]).catch(async e=>{console.error('Voice state',await note.innerText().catch(()=>''));throw e})
    assert.equal(response.status(), 200)
    const { text } = await response.json()
    assert.match(text, /^я хочу работать в команде[.!]?$/iu)
    await page.waitForFunction(text => document.querySelector('textarea[name=answer]')?.value.includes(text), text)
    assert((await answer.inputValue()).startsWith('Моя цель.'))
    assert(await page.getByTestId('send').isEnabled())
    assert.equal(await page.evaluate(() => window.fakeAudio.track.readyState), 'ended')
    assert.equal(calls.length, before, 'Dictation should not submit an interview answer.')
    await capture('inserted')
    await page.evaluate(async () => { await window.fakeAudio.ctx.close(); window.fakeAudio.denied = true })
    await page.setViewportSize({ width:390, height:844 })
    await mic.click()
    await note.getByText(/Нет доступа к микрофону/).waitFor()
    assert.equal(await page.evaluate(() => window.fakeAudio.count), 2)
    assert.equal(calls.length, before)
    await capture('permission-denied')
    await page.route('**/api/v1/voice/status', route => route.fulfill({ json:{ available:false } }))
    await mic.click()
    await note.getByText(/поставщику/).waitFor()
    assert.equal(await page.evaluate(() => window.fakeAudio.browserStarts), 0)
    await capture('fallback-consent')
    await note.getByRole('button', { name:'Разрешить диктовку через браузер' }).click()
    await page.waitForFunction(() => document.querySelector('textarea[name=answer]')?.value.includes('запасной режим'))
    assert.equal(await page.evaluate(() => window.fakeAudio.browserStarts), 1)
    assert.equal(calls.length, before)
    await page.getByTestId('send').click()
    await page.getByTestId('interest-deck').waitFor()
    assert.equal(calls.length,before+1)
    assert.equal(calls.at(-1).minor,true)
    assert(calls.at(-1).answers.at(-1).text.endsWith('запасной режим'))
    for(let i=0;i<8&&!(await page.getByTestId('review').isVisible());i++){
      const [next]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/api/interview')),
        page.getByTestId('example').first().click()
      ])
      assert.equal(next.status(),200)
      await page.locator('main[aria-busy="false"]').waitFor()
    }
    const posted=[]
    page.on('request',req=>{
      if(req.method()==='POST'&&/\/(?:interview|plan)(?:\/|$)/.test(new URL(req.url()).pathname))posted.push(req.url())
    })
    async function checkFallbackDraft(field){
      const previous=await field.inputValue()
      const starts=await page.evaluate(()=>window.fakeAudio.browserStarts)
      await mic.click()
      await note.getByText(/поставщику/).waitFor()
      assert.equal(await page.evaluate(()=>window.fakeAudio.browserStarts),starts)
      await note.getByRole('button',{name:'Разрешить диктовку через браузер'}).click()
      await page.waitForFunction(({before})=>{
        const field=document.querySelector('textarea[name=correction],textarea[data-testid=correction],textarea[aria-label="Вопрос наставнику"]')
        return field&&field.value.trim()===(before+' запасной режим').trim()
      },{before:previous})
      assert.equal(await page.evaluate(()=>window.fakeAudio.browserStarts),starts+1)
      assert.deepEqual(posted,[],'A voice draft must not submit or rescore automatically.')
    }
    await page.getByTestId('review-edit').click()
    await page.getByTestId('edit-answer').first().click()
    await checkFallbackDraft(page.locator('textarea[name=correction]'))
    await page.getByRole('button',{name:'Отмена',exact:true}).click()
    await page.getByTestId('match-5').click()
    await page.getByTestId('confirm').click()
    await page.getByTestId('tune').click()
    await checkFallbackDraft(page.getByTestId('correction'))
    await page.keyboard.press('Escape')
    await page.getByTestId('correction').waitFor({state:'detached'})
    await page.getByTestId('choose').first().click()
    await page.getByTestId('ask').click()
    await checkFallbackDraft(page.getByLabel('Вопрос наставнику'))
    await checkResults({cleanFailure:true})
    console.log('PASS synthetic dictation, stopped track, draft saved, no submission, denied microphone, explicit fallback')
  } catch (error) {
    await capture('error').catch(() => undefined)
    throw error
  } finally {
    await context.close()
  }
} finally {
  await browser.close()
}
