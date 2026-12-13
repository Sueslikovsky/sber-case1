// Offline end-to-end checks for student, methodologist and operator. Never target a real tenant.
import {mkdir} from 'node:fs/promises'
import {join} from 'node:path'
import {launchBrowser} from './browser.mjs'
import assert from 'node:assert/strict'
const base=process.env.PULSE_URL, out='qa/reports/advantages'
assert(process.env.PULSE_QA_DISPOSABLE==='1'&&/^http:\/\/127\.0\.0\.1:\d+\/$/.test(base))
await mkdir(out,{recursive:true})
const browser=await launchBrowser()
try{
 for(const [width,height] of [[1440,880],[390,844],[1024,720]]){
  const p=await browser.newPage({viewport:{width,height},locale:'ru-RU',reducedMotion:'reduce'})
  const errors=[], sent=[]
  p.setDefaultTimeout(7500)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('response',r=>{if(r.status()>=400&&r.url().includes('/api'))errors.push([r.status(),new URL(r.url()).pathname])})
  p.on('request',r=>{if(r.url().endsWith('/plan/ask'))sent.push(r.postDataJSON())})
  const by=id=>p.getByTestId(id), btn=name=>p.getByRole('button',{name,exact:true})
  const shot=async n=>{
    await p.waitForTimeout(170)
    const dimensions=await p.evaluate(()=>[document.documentElement.scrollWidth,
      ...Array.from(document.querySelectorAll('dialog[open],dialog[open] .mScroll,dialog[open] .cbContent')).map(e=>e.scrollWidth-e.clientWidth)])
    await p.screenshot({path:join(out,n+'-'+width+'.png')})
    assert.equal(dimensions.shift(),width,n)
    assert(!dimensions.some(x=>x>2),n+' inner overflow '+dimensions.join(','))
  }
  const close=async()=>{await p.keyboard.press('Escape');await p.locator('dialog[open]').waitFor({state:'hidden'})}
  const submit=async text=>{
    const input=p.getByLabel('Вопрос наставнику')
    await input.fill(text)
    const [r]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/plan/ask')),input.press('Enter')])
    assert.equal(r.status(),200)
    await p.locator('.mMessage.assistant').last().waitFor()
    return r.json()
  }
  try{
   await p.goto(base)
   await by('demo').click();await by('next').click();await by('example').first().waitFor()
   for(let i=0;i<8;i++){
     if(await by('review').count())break
     await Promise.all([p.waitForResponse(r=>r.url().endsWith('/api/interview')),by('example').first().click()])
     await p.locator('[data-testid="review"],[data-testid="example"]:not(:disabled)').first().waitFor()
     if(i===1){await by('last-fact').waitFor();await shot('interview')}
   }
   await by('review').waitFor();await by('match-5').click();await by('confirm').click()
   await by('compare-roles').click();await p.locator('.roleCompare').waitFor();await shot('compare');await close()
   await by('choose').first().click();await by('map').waitFor();await shot('map')
   const title=await by('step-open').nth(1).locator('strong').innerText()
   await by('step-open').nth(1).click();await by('step-discuss').click()
   await by('dialog-topic').waitFor();assert.equal(sent.length,0)
   assert((await by('dialog-topic').innerText()).includes(title))
   await shot('draft')
   const answer=await submit('Как проверить результат?')
   assert.equal(sent[0].context_type,'material')
   assert.equal(answer.items[0].id,sent[0].context_id)
   assert.equal(sent[0].message,'Как проверить результат?')
   await shot('context')
   await close()
   await by('ask').click()
   await by('dialog-topic').waitFor({state:'hidden'})
   const track=sent[0].plan.tracks.find(t=>t.id===sent[0].track_id)
   const skill=track.skills.find(s=>s.name==='SQL')??track.skills[0]
   const reply=await submit('Хочу изучить '+skill.name+', пока не умею')
   assert.equal(reply.signal?.level,'beginner',skill.name+' '+reply.answer)
   await by('chat-clarify').waitFor();await shot('signal')
   await by('chat-clarify').click();await by('clarify-preview').waitFor();await shot('confirm')
   await by('level-example').click();await by('confirm-clarify').click()
   await p.locator('dialog[open]').waitFor({state:'hidden'})
   if(!await by('jobs').count())await by('more').click()
   await by('jobs').click();await by('vacancy-paste').click()
   await p.getByLabel('Требования вакансии').fill('SQL обязателен, Python будет плюсом. Желательно знать Git.')
   await btn('Сравнить с картой').click();await by('vacancy-review').waitFor()
   assert.match(await by('vacancy-review').innerText(),/Обязательно/)
   await shot('vacancy');await close()
   await by('cabinet-open').click()
   await p.locator('.cbConsent input').first().check()
   await btn('Создать кабинет и сохранить').click()
   await btn('Портфолио').click()
   await by('work-add').click()
   await by('work-title').fill('Анализ поездок')
   await by('work-summary').fill('Собрал отчёт по поездкам на SQL и показал его команде.')
   await btn('+ SQL').click()
   await p.locator('.cbStudent input[type=date]').fill('2026-01-19')
   await shot('portfolio')
   await by('work-save').click();await by('work-entry').waitFor()
   await shot('work')
   await btn('Карта').click()
   await by('chat-archive').locator('summary').click()
   await by('chat-archive').locator('input[type=checkbox]').check()
   await btn('Сохранить диалог').click();await btn('Продолжить беседу').click()
   await p.locator('.mMessage.assistant').last().waitFor()
   assert.equal(await p.locator('.mMessage.assistant').count(),2)
   await close()
   console.log(width,'student passed')
   await p.goto(base+'method')
   await p.getByLabel('Ключ методиста').fill(process.env.PULSE_METHOD_TOKEN)
   await btn('Войти').click()
   await by('method-first').selectOption({index:2})
   await by('method-note').fill('Сохрани пример для обсуждения на занятии '+width+'.')
   await by('method-check').click();await by('method-publish').waitFor();await shot('method')
   const [published]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/method/publish')),by('method-publish').click()])
   assert.equal(published.status(),200)
   await p.goto(base+'admin')
   await p.getByLabel('Ключ организатора').fill(process.env.PULSE_HR_TOKEN)
   await btn('Войти').click();await by('map-count').waitFor();await by('eco-model').click()
   await by('budget-open').click();await by('budget-rate').fill('12,3');await by('budget-reserve').fill(String(width))
   await shot('budget')
   const [changed]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/economy/policy')),by('budget-save').click()])
   assert.equal(changed.status(),200)
   assert.equal((await changed.json()).reserve,width)
   await by('build-count').waitFor()
   assert.deepEqual(errors,[])
   console.log('PASS',width,'context, clarification, vacancy, portfolio, saved chat, methodology, tariff')
  }catch(err){
   console.error('Browser errors',errors)
   // Exclude any transient login secret from diagnostic images.
   if(!await p.locator('input[type=password],.cbStudent').count())
     await p.screenshot({path:join(out,'debug-'+width+'.png')})
   throw err
  }finally{await p.close()}
 }
}finally{await browser.close()}
