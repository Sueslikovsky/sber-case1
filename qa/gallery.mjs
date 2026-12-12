import assert from 'node:assert/strict'
import {makeSession,url} from './checks.mjs'
import {launchBrowser} from './browser.mjs'
import {mkdir,readFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'

const output=fileURLToPath(new URL('../output/',import.meta.url))
await mkdir(output,{recursive:true})
const browser=await launchBrowser()
try{
 for(const width of [1440,390]){
  const school=width===390
  const {page,context,capture,checkResults,calls}=await makeSession(browser,{width,height:school?844:900,name:'gallery-'+width})
  const by=id=>page.getByTestId(id)
  const sess=()=>page.evaluate(()=>JSON.parse(sessionStorage.getItem('pulse.gallery.v1')))
  const escape=async()=>{await page.keyboard.press('Escape');await page.locator('dialog[open]').waitFor({state:'hidden'})}
  const submit=async (locator,path='/api/interview')=>{
   const [r]=await Promise.all([page.waitForResponse(r=>r.url().endsWith(path)),locator.click()])
   assert.equal(r.status(),200,path)
  }
  async function save(id,filename,prefix){
   const [file]=await Promise.all([page.waitForEvent('download'),by(id).click()])
   assert.equal(file.suggestedFilename(),filename)
   if(!school)await file.saveAs(output+filename)
   const buf=await readFile(await file.path())
   assert.ok(buf.toString('utf8',0,prefix.length)===prefix&&buf.length>500)
   return buf
  }
  page.setDefaultTimeout(9500)
  try{
   await page.goto(url.href);await by('stage-student').waitFor();await capture('welcome')
   await by('menu').click();await by('sber').click()
   await by('sber-toggle').click();assert.equal(await by('sber-toggle').getAttribute('aria-pressed'),'true');await escape()
   await by('access').click()
   await by('access-all').click()
   for(const id of ['large','still','contrast'])assert.equal(await by('access-'+id).getAttribute('aria-checked'),'true')
   await escape();await capture('large')
   if(!school){
    await by('access').click()
    for(const id of ['large','still','contrast'])await by('access-'+id).click()
    await escape()
   }
   if(school){
    await by('stage-school').click()
    const c=page.getByRole('combobox')
    for(const key of ['Enter','End','ArrowUp','Enter'])await c.press(key)
    assert.equal(await c.innerText(),'10 класс')
    await page.locator('[name=area]').fill('Математика, веду блог')
    await by('minor').click();assert.equal(await by('guardian').getAttribute('aria-checked'),'false')
   }else await by('demo').click()
   await capture('education')
   await submit(by('next'))
   for(let i=0;i<8;i++){
    await page.locator('[data-testid="review"],[data-testid="example"]:not(:disabled)').first().waitFor()
    if(await by('review').count())break
    if(!i){
      await capture('chat')
      const field=page.locator('textarea[name=answer]')
      await field.fill('Я изучаю математику, мой телефон 9001234567')
      await by('send').click()
      await page.getByText(/Убери личные сведения/).waitFor()
      assert.equal(calls.length,1)
      assert.ok(!JSON.stringify(await sess()).includes('9001234567'))
      await field.fill('')
    }
    const q=(await sess()).survey.question.id
    if(school&&q==='interest'){
      await page.locator('textarea[name=answer]').fill('Люблю математику, веду блог и сравниваю просмотры')
      await submit(by('send'))
    } else await submit(by('example').first())
   }
   await by('review').waitFor();await capture('review')
   assert.equal(calls.at(-1).minor,school)
   const version=async()=>(await sess()).journey.plan.signature
   const before=await version()
   await page.locator('.gAxisHead').first().click()
   await page.getByText('Уточнить вывод',{exact:true}).click()
   await by('correction').fill('Посты пишет друг, я анализирую статистику и сравниваю просмотры')
   await submit(by('preview-change'),'/api/v1/plan/adjust')
   await by('profile-proposal').waitFor();await capture('proposal')
   assert.equal(await version(),before)
   await page.getByRole('button',{name:'Применить изменения'}).click()
   await page.getByText('Отменить правку').waitFor()
   assert.notEqual(await version(),before)
   assert.ok(!(await sess()).journey.plan.tracks.some(t=>/Копирайтер/i.test(t.title)))
   if(!school){
     await page.getByText('Отменить правку').click()
     assert.equal(await version(),before)
   }
   await by('match-3').click()
   await by('match-slider').press('Home')
   assert.equal(await by('match-1').getAttribute('aria-pressed'),'true')
   await by('correction').fill('Смотрю статистику просмотров блога')
   await capture('partial')
   await by('match-slider').press('End')
   assert.equal(await by('match-5').getAttribute('aria-pressed'),'true')
   await by('confirm').click();await by('results').waitFor();await capture('compare')
   assert.ok(await by('play').count()>=2)
   const role=(await sess()).journey.plan.tracks[0]
   await by('play').first().click()
   await capture('scene')
   for(const [i,m] of role.scene.entries()){
    if(i===1){
      await by('leave').click();await page.reload();await by('play').first().click()
    }else if(i>1)await by('scene-next').click()
    await page.locator('[data-testid="option"]:not(:disabled)').first().waitFor()
    assert.equal(await by('option').count(),3)
    assert.equal(m.choices.filter(x=>x.correct).length,1)
    const pick=m.choices.findIndex(x=>x.correct===(i>0))
    if(i===1){
      await by('own-answer').click()
      await by('scene-text').fill('Вариант '+'АБВ'[pick])
      await submit(by('interpret'),'/api/v1/plan/interpret')
      await by('commit-answer').waitFor()
      assert.equal(await by('verdict').count(),0)
      await capture('free')
      await submit(by('commit-answer'),'/api/v1/plan/adjust')
    }else await submit(by('option').nth(pick),'/api/v1/plan/adjust')
    await by('verdict').waitFor()
    await page.locator('[data-testid="leave"]:not(:disabled)').waitFor()
    assert.equal(await by('verdict').innerText(),i?'Верно':'Неверно')
    assert.equal(await page.locator('[data-testid="option"]:disabled').count(),3)
    const {journey:j}=await sess()
    assert.deepEqual(j.plan.tracks.find(x=>x.id===role.id).attempt,j.played[role.id])
    if(!i)await capture('feedback')
   }
   await by('score').waitFor();await by('choose').click();await by('map').waitFor();await capture('map')
   await by('step-open').first().click();await by('material').waitFor()
   const href=new URL(await by('material').getAttribute('href'),url)
   assert.equal(href.origin,url.origin)
   assert.equal((await context.request.get(href.href,{maxRedirects:0})).status(),200)
   await escape()
   const check=page.locator('.gRoad [role=checkbox]').first()
   await check.press('Space');await page.reload();await by('map').waitFor()
   assert.equal(await check.getAttribute('aria-checked'),'true')
   for(const [id,file,signature] of [['pdf','pulse-map.pdf','%PDF'],['map-pptx','pulse-map.pptx','PK'],['map-resume','pulse-resume.pdf','%PDF']]){
     await by('exports').click();await save(id,file,signature)
   }
   const ics=(await save('ics','pulse-next.ics','BEGIN:VCALENDAR')).toString().replace(/\r\n /g,'')
   assert.ok(ics.includes('[x]')&&ics.includes(url.host))
   for(const id of ['google','outlook','office']){
    const h=new URL(await by('calendar-'+id).getAttribute('href'))
    assert.equal(h.protocol,'https:');assert.ok(h.search.length>40)
   }
   await by('preview-ics').click();await by('event-read').waitFor()
   assert.equal(await page.locator('dialog[open] li a').count(),3)
   await capture('calendar');await escape()
   await by('ask').click()
   await page.getByLabel('Вопрос наставнику').fill('Какой первый шаг?')
   await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/v1/plan/ask')),page.getByLabel('Вопрос наставнику').press('Enter')])
   await capture('mentor');await escape()
   for(const action of ['feed','jobs']){
     if(!(await by(action).count()))await by('more').click()
     await submit(by(action),'/api/v1/plan/feed');await capture(action);await escape()
   }
   for(const action of ['pace','test','consult']){
     await by('more').click();await by(action).click()
     await page.locator('.mDialog[open]').waitFor()
     if(action==='test')await page.locator('.mChoice').first().waitFor()
     await capture(action);await escape()
   }
   await by('tab-skills').click();await by('lab-open').click()
   await by('lab-option').first().click()
   await page.getByText('Следующая задача').waitFor()
   await capture('lab');await escape()
   await by('menu').click();await page.getByRole('dialog').getByText('Данные и ИИ').click()
   await page.getByText(/Журнал ИИ ·/).waitFor();await capture('audit');await escape()
   await by('tab-extra').click();await by('play').click()
   await by('verdict').waitFor()
   assert.equal(await page.locator('[data-testid="option"]:disabled').count(),3)
   await page.keyboard.press('Escape');await by('map').waitFor()
   await checkResults({cleanFailure:true})
  }catch(e){await capture('error').catch(()=>{});console.error(await page.locator('body').innerText().then(x=>x.slice(-275)).catch(()=>''));throw e}
  finally{await context.close()}
 }
}finally{await browser.close()}
