import {strict as assert} from 'node:assert'
import {mkdir,readFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {launchBrowser} from './browser.mjs'
import {makeSession,url} from './checks.mjs'
const output=fileURLToPath(new URL('../output/',import.meta.url))
await mkdir(output,{recursive:true})
const browser=await launchBrowser()
try{
 for(const width of [1440,390]){
  const {page,capture,checkResults,context}=await makeSession(browser,{width,height:width===1440?900:844,name:'career-'+width})
  const by=id=>page.getByTestId(id)
  page.setDefaultTimeout(20000)
  try {
   await page.goto(url.href)
   await by('next').click()
   await page.getByRole('alert').waitFor()
   await page.getByRole('button',{name:'Попробовать на примере'}).click()
   await page.getByRole('combobox').click()
   await capture('01-course')
   await page.keyboard.press('Escape')
   await by('next').click()
   await by('example').first().waitFor()
   await capture('02-chat')
   for(let i=0;i<4;i++){
    await by('example').nth(i?0:1).click()
    await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/interview')),by('send').click()])
    await page.locator('[data-testid="review"],[data-testid="example"]').first().waitFor()
   }
   const [resp]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/v1/plan')),by('confirm').click()])
   const plan=await resp.json()
   assert.equal(plan.tracks.length,2)
   if(process.env.EXPECT_QWEN)assert.equal(plan.engine,'qwen')
   console.log(width,'engine',plan.engine)
   await by('play').first().waitFor()
   await capture('03-results')
   for(let i=0;i<2;i++){
    await by('play').nth(i).click()
    const t=plan.tracks[i]
    for(let n=0;n<3;n++){
      const scene=by('scene')
      assert((await scene.innerText()).includes(t.scene[n].prompt))
      const correct=(i+n)%2===1
      const chosen=t.scene[n].choices.findIndex(c=>c.correct===correct)
      assert(chosen>=0)
      await by('option').nth(chosen).click()
      await page.getByText(t.scene[n].choices[chosen].feedback,{exact:true}).waitFor()
      assert.equal(await by('verdict').innerText(),correct?'Верно':'Неверно')
      assert.equal(await page.locator('.decisions button:disabled').count(),2)
      assert.equal(await page.locator('.decisions button.right').count(),1)
      await by('option').nth(1-chosen).evaluate(el=>el.click())
      assert.equal(await by('option').nth(chosen).getAttribute('aria-pressed'),'true')
      if(i===0&&n===0){
        await page.getByRole('button',{name:'К направлениям'}).click()
        await page.reload()
        await by('play').first().click()
        assert.equal(await by('verdict').innerText(),'Неверно')
        assert.equal(await by('option').nth(chosen).getAttribute('aria-pressed'),'true')
        assert.equal(await page.locator('.decisions button:disabled').count(),2)
      }
      if(!n)await capture('04-scene-'+i)
      if(n<2)await by('scene-next').click()
    }
    assert.equal(await by('score').innerText(),'Верных решений — '+(i+1)+' из 3')
    await page.getByRole('button',{name:'Сравнить с другим'}).click()
    await by('play').nth(i).click()
    await by('verdict').waitFor()
    assert.equal(await page.locator('.decisions button:disabled').count(),2)
    await page.getByRole('button',{name:'К направлениям'}).click()
   }
   await by('choose').first().click()
   await by('map').waitFor()
   const checks=page.getByRole('checkbox')
   assert.equal(await checks.count(),3)
   await checks.first().click()
   await page.reload()
   assert(await checks.first().isChecked())
   await capture('05-map')
   async function verifyCalendars(track,completed){
     const ev=track.event===undefined?plan.event:track.event
     assert(ev)
     for(const [id,host] of [['outlook','outlook.live.com'],['office','outlook.office.com'],['google','calendar.google.com']]){
       const link=by('calendar-'+id)
       await link.waitFor()
       const dest=new URL(await link.getAttribute('href'))
       assert.equal(dest.origin,'https://'+host)
       assert.equal(await link.getAttribute('target'),'_blank')
       assert.match(await link.getAttribute('rel'),/noreferrer/)
       const params=dest.searchParams
       assert.equal(params.get(id==='google'?'text':'subject'),ev.title)
       if(id==='google')assert.equal(params.get('dates'),(ev.start+'/'+ev.end).replaceAll('-',''))
       else{
         assert.equal(params.get('startdt'),ev.start)
         assert.equal(params.get('enddt'),ev.end)
         assert.equal(params.get('allday'),'true')
       }
       const body=params.get(id==='google'?'details':'body')
       assert(body.includes(ev.url)&&body.includes(track.title))
       assert.equal(body.match(/\[x\]/g)?.length||0,completed)
       for(const [n,step] of track.steps.entries()){
         assert(body.includes((n+1)+'. '+(n<completed?'[x]':'[ ]')))
         assert(body.includes(step.url))
       }
       assert(!decodeURIComponent(dest.href).includes(plan.signature))
       if(completed===1){
         // Exercise the real target=_blank click, intercepting it before any outbound request.
         await context.route(dest.href,r=>r.fulfill({contentType:'text/html',body:'<p>Local calendar test</p>'}),{times:1})
         const [popup]=await Promise.all([page.waitForEvent('popup'),link.click()])
         await popup.waitForLoadState()
         assert.equal(popup.url(),dest.href)
         assert.equal(await popup.locator('p').textContent(),'Local calendar test')
         await popup.close()
       }
     }
   }
   await verifyCalendars(plan.tracks[0],1)
   await page.locator('.calendar').screenshot({path:output+'calendar-options-'+width+'.png'})
   await by('preview-ics').click()
   await by('event-read').waitFor({timeout:8000})
   const chosenEvent=plan.tracks[0].event===undefined?plan.event:plan.tracks[0].event
   assert(chosenEvent)
   assert.equal(await by('event-read').locator('h2').innerText(),chosenEvent.title)
   assert.equal(await by('event-read').locator('li:first-child .icsChecked').count(),1)
   assert.deepEqual(await by('event-read').locator('li a').allTextContents(),plan.tracks[0].steps.map(s=>s.title))
   await capture('05-calendar')
   await page.getByRole('button',{name:'Закрыть календарь'}).click()
   for(let i=0;i<3;i++){
    const s=plan.tracks[0].steps[i]
    assert.equal(await by('material').nth(i).getAttribute('href'),s.url)
    const [pop]=await Promise.all([page.waitForEvent('popup'),by('material').nth(i).click()])
    await pop.waitForLoadState()
    assert.equal(await pop.locator('h1').innerText(),s.title)
    assert.match(await pop.locator('footer').innerText(),/строка/)
    await pop.close()
   }
   if(width===1440){
     for(const [id,name] of [['pdf','pulse-map.pdf'],['ics','pulse-next.ics']]){
       const [download]=await Promise.all([page.waitForEvent('download'),by(id).click()])
       await download.saveAs(output+name)
       assert.equal(await download.failure(),null)
       const raw=await readFile(output+name)
       if(id==='pdf')assert.equal(raw.toString('ascii',0,4),'%PDF')
       else{
          const calendar=raw.toString('utf8').replace(/\r\n /g,'')
          await by('ics-help').waitFor()
          assert.equal(calendar.match(/\[x\]/g)?.length,1)
          assert.equal(calendar.match(/\[ \]/g)?.length,2)
          assert(calendar.includes('DTSTART;VALUE=DATE:'+chosenEvent.start.replaceAll('-','')))
          for(const s of plan.tracks[0].steps)assert(calendar.includes(s.url))
       }
     }
   }
   await page.locator('.map details').first().locator('summary').click()
   await checks.nth(1).click()
   await checks.nth(2).click()
   await page.locator('.finish').waitFor()
   await verifyCalendars(plan.tracks[0],3)
   await capture('06-finished')
   await page.getByRole('button',{name:'Все направления'}).click()
   await by('choose').last().click()
   assert.equal(await checks.first().isChecked(),false)
   await verifyCalendars(plan.tracks.at(-1),0)
   await checkResults({cleanFailure:true})
  }catch(e){await capture('error').catch(()=>{});throw e}
  finally{await context.close()}
 }
}finally{await browser.close()}
