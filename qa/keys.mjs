import assert from 'node:assert/strict'
import {launchBrowser} from './browser.mjs'
import {makeSession,url} from './checks.mjs'

// Real keyboard navigation. Do not repair focus via Playwright locator.press(), focus() or click().
const browser=await launchBrowser()
try{
 const results=await Promise.allSettled([[1366,768],[375,812]].map(([width,height])=>check(width,height)))
 for(const result of results)if(result.status==='rejected')throw result.reason
}finally{await browser.close()}

async function check(width,height){
 const {context,page,capture,errors,checkResults}=await makeSession(browser,{width,height,name:'keys-'+width})
 const key=k=>page.keyboard.press(k)
 const by=id=>page.getByTestId(id).first()
 const active=t=>t.evaluate(e=>document.activeElement===e)
 async function reach(id){
   const t=typeof id==='string'?by(id):id
   await t.waitFor()
   const target=await t.elementHandle()
   await page.waitForFunction(e=>!e.disabled,target)
   await target.dispose()
   for(let i=0;i<60;i++){
     if(await active(t)){
       const state=await t.evaluate(e=>{
         const r=e.getBoundingClientRect()
         return {focus:e.matches(':focus-visible'),visible:r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth}
       })
       if(!state.focus||!state.visible)errors.push('Focus '+id+' '+JSON.stringify(state))
       return
     }
     await key('Tab')
   }
   throw Error('Cannot reach '+id+' at '+width)
 }
 async function hit(id){await reach(id);await key('Enter')}
 async function dismiss(id){
   await key('Escape')
   await page.locator('dialog[open]').waitFor({state:'detached'})
   await page.waitForFunction(id=>document.activeElement?.dataset.testid===id,id,{timeout:1500})
     .catch(()=>errors.push('Esc did not return focus to '+id))
 }
 try{
   await page.goto(url.href)
   if(width===375){
     await hit('access');await hit('access-large');await dismiss('access')
     assert.equal(await page.locator('html[data-large]').count(),1)
   }
   await hit('stage-student')
   const course=page.getByRole('combobox')
   await hit(course);await key('Home');await key('ArrowDown');await key('Enter')
   assert.equal(await course.innerText(),'2 курс')
   await hit('adult')
   await capture('education')
   await hit('next')
   await by('interview').waitFor()
   await capture('chat')
   for(let i=0;i<10&&!(await by('review').isVisible());i++){
     const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/interview')),hit('example')])
     assert(response.ok())
     await page.locator('main[aria-busy=false]').waitFor()
   }
   await hit('match-5')
   await capture('profile')
   await hit('confirm');await by('results').waitFor()
   await capture('roles')
   await hit('play')
   await by('scene').waitFor()
   await capture('scene')
   await key('Escape')
   await by('results').waitFor()
   await hit('play')
   await by('scene').waitFor()
   for(let i=0;i<3;i++){
     if(i)await hit('scene-next')
     await page.locator('[data-testid=option]:enabled').first().waitFor()
     await hit('option')
     await by('verdict').waitFor()
     assert(await by('option').isDisabled())
   }
   await capture('score')
   await hit('choose')
   await by('map').waitFor()
   await capture('map')
   await hit('ask')
   await reach(page.getByLabel('Вопрос наставнику'))
   await page.keyboard.insertText('Что важно в этой профессии?')
   await capture('dialog')
   await key('Enter')
   await page.locator('dialog .mMessage.assistant').last().waitFor({timeout:30000})
   const chosen=await by('map').locator('h1').first().textContent()
   const reply=await page.locator('dialog .mMessage.assistant').last().innerText()
   assert.ok(reply.toLowerCase().includes(chosen.trim().toLowerCase()),'Mentor must refer to the current role: '+reply)
   await capture('reply')
   await dismiss('ask')
   await hit('exports');await by('pdf').waitFor()
   await capture('exports')
   await dismiss('exports')
   await checkResults({cleanFailure:true})
 }catch(e){
   await capture('error').catch(()=>undefined)
   console.error(width,e.message,errors)
   throw e
 }finally{await context.close()}
}
