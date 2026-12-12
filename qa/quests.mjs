import assert from 'node:assert/strict'
import {launchBrowser} from './browser.mjs'
import {makeSession,url} from './checks.mjs'
import {fileURLToPath} from 'node:url'
import {existsSync} from 'node:fs'
const browser=await launchBrowser()
try{
 for(const width of [1440,390]){
  const {context,page,capture,checkResults}=await makeSession(browser,{width,height:width===1440?860:844,name:'quests-'+width})
  page.on('pageerror',e=>console.log('Page error',e.message))
  page.on('console',e=>{if(['error','warning'].includes(e.type()))console.log(e.text().slice(0,200))})
  try{
   await page.goto(new URL('/demo.html',url).href)
   assert.equal(await page.locator('article').count(),5)
   for(const a of await page.locator('a').all()){
    const href=await a.getAttribute('href')
    const r=await context.request.get(new URL(href,url).href)
    assert.equal(r.status(),200,href)
    if(href.endsWith('.png'))assert.equal(r.headers()['content-type'],'image/png')
    if(href.endsWith('.ics')){
      assert.match(r.headers()['content-type'],/^text\/calendar.*utf-8/i)
      assert.match(r.headers()['content-disposition'],/attachment.*pulse-next\.ics/)
    }
    if(href.endsWith('.pdf'))assert.equal((await r.body()).subarray(0,4).toString(),'%PDF')
   }
   await capture('demo')
   await page.goto(new URL('/calendar.html',url).href)
   await page.getByTestId('event-read').waitFor()
   const calendar=page.locator('.fc-event').first()
   await calendar.waitFor()
   await page.waitForTimeout(300)
   assert.match(await page.locator('aside small').innerText(),/15.*25 декабря 2026/)
   assert.equal(await page.locator('aside li:first-child .icsChecked').count(),1)
   assert.equal(await page.locator('aside .icsChecked').count(),1)
   assert.equal(await page.locator('aside li a').count(),3)
   assert.equal(await calendar.locator('.fc-event-title').first().textContent(),await page.locator('aside h2').innerText())
   await capture('calendar')
   await page.locator('.fc-next-button').click()
   await page.locator('.fc-prev-button').click()
   await calendar.waitFor()
   const pick=page.getByTestId('choose-file')
   const invalid={name:'wrong.ics',mimeType:'text/calendar',buffer:Buffer.from('No events')}
   await pick.setInputFiles(invalid)
   await page.getByRole('alert').waitFor()
   const files=process.argv.slice(2)
   if(!files.length){
     const lastDownload=fileURLToPath(new URL('../output/pulse-next.ics',import.meta.url))
     files.push(existsSync(lastDownload)?lastDownload:fileURLToPath(new URL('../frontend/public/demo/pulse-next.ics',import.meta.url)))
   }
   for(const [index,path] of files.entries()){
     await pick.setInputFiles(path)
     await page.getByTestId('event-read').waitFor()
     await calendar.waitFor()
     const header=await page.locator('aside h3').innerText()
     assert.equal(await page.locator('aside li a').count(),3)
     console.log('FullCalendar',header,await page.locator('aside small').innerText())
     await capture('ics-'+index)
   }
   await page.getByRole('button',{name:'Вернуть пример'}).click()
   await page.getByTestId('event-read').waitFor()
   await page.goto(new URL('/?study=1',url).href)
   await page.getByTestId('ux-report').click()
   await page.getByTestId('ux-export').waitFor()
   assert(await page.getByTestId('ux-export').isDisabled())
   await capture('study')
   await checkResults({cleanFailure:true})
  }catch(e){await capture('error').catch(()=>{});throw e}
  finally{await context.close()}
 }
}finally{await browser.close()}
