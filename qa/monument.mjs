import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {launchBrowser} from './browser.mjs'
import {url} from './checks.mjs'
const output=new URL('../output/',import.meta.url)
await mkdir(output,{recursive:true})
const browser=await launchBrowser()
try{
 const p=await browser.newPage({locale:'ru-RU',viewport:{width:1366,height:768},reducedMotion:'reduce'})
 p.setDefaultTimeout(9000)
 const errors=[]
 p.on('pageerror',e=>errors.push(String(e)))
 const by=id=>p.getByTestId(id)
 const state=()=>p.evaluate(()=>JSON.parse(sessionStorage.getItem('pulse.gallery.v1')))
 const ready=()=>p.locator('main[aria-busy=false]').waitFor()
 const submit=async(el,endpoint='/api/interview')=>{
   const [r]=await Promise.all([p.waitForResponse(r=>r.url().endsWith(endpoint)),el.click()])
   assert.equal(r.status(),200)
   await ready()
 }
 const shot=async n=>p.screenshot({path:fileURLToPath(new URL(n+'.png',output)),animations:'disabled'})
 const issues=[]
 const sizes=[[1440,900],[1366,768],[1024,768],[934,750],[747,600],[700,728],[390,844],[320,640]]
 const scan=async(name,options={})=>{
   for(const [width,height] of sizes){
     await p.setViewportSize({width,height})
     await p.evaluate(async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})
     const dim=await p.evaluate(()=>{
       const root=document.documentElement
       const rect=sel=>document.querySelector(sel)?.getBoundingClientRect()
       const art=rect('dialog[open] .heroArt')||rect('.heroArt')
       const header=rect('.gHeader')
       const foot=rect('.gChat .gFoot')
       const composer=rect('.gChat .gComposer')
       const dialog=document.querySelector('dialog[open]')
       const collision=[...document.querySelectorAll('.gHeader button,.gHeader .gLogo')].some(b=>b.scrollWidth>b.clientWidth+3&&b.offsetWidth)
       return {horizontal:root.scrollWidth-innerWidth,vertical:root.scrollHeight-innerHeight,
        center:art?Math.round(art.x+art.width/2-innerWidth/2):undefined,
        header:header?.height,footGap:foot&&composer?foot.y-composer.bottom:undefined,
        collision,outline:dialog?getComputedStyle(dialog).outlineStyle:'none'}
     })
     if(dim.horizontal>1||dim.collision||dim.outline!=='none'||Math.abs(dim.center)>1||dim.footGap<6||
         (options.short&&(width>=700||width>=390&&['confirmation','profile','interest'].includes(name))&&dim.vertical>1)||(width>=920&&dim.header>100)){
        issues.push({name,width,dim});await shot('layout-'+name+'-'+width)
     }
     if(width===934&&['interest','dialog','materials','profile','map','tuning','details'].includes(name))await shot('monument-'+name)
   }
   await p.setViewportSize({width:1366,height:768})
 }
 await p.goto(url.href);await by('stage-school').waitFor()
 await scan('start',{short:true})
 await by('stage-school').click()
 const c=p.getByRole('combobox')
 for(const key of ['Enter','End','ArrowUp','Enter'])await c.press(key)
 await by('minor').click();await scan('education',{short:true});await submit(by('next'))
 let interest=false
 for(let i=0;i<9;i++){
   await p.locator('[data-testid=review],[data-testid=example]:enabled').first().waitFor()
   if(await by('review').count())break
   const id=(await state()).survey.question.id
   if(id==='interest'){
     interest=true
     await by('interest-deck').waitFor()
     await scan('interest',{short:true})
     const input=p.locator('textarea[name=answer]')
     for(const bad of ['Идиот, люблю математику','Люблю математику. Фыва','Я хочу. Люблю математику']){
       await input.fill(bad)
       const [r]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/api/interview')),by('send').click()])
       assert.equal(r.status(),422)
       await p.getByRole('alert').waitFor()
       assert.equal(await input.inputValue(),bad)
       assert.equal((await state()).survey.question.id,id)
     }
   }else if(!i)await scan('goal',{short:true})
   await submit(by('example').first())
 }
 assert(interest)
 await by('review').waitFor()
 await scan('profile',{short:true})
 const seed=(await state()).journey.plan.portrait.artSeed
 assert.match(seed,/^[0-9a-f]{24}$/)
 await by('match-5').click()
 await scan('confirmation',{short:true})
 await by('confirm').click()
 await by('results').waitFor()
 await scan('compare',{short:true})
 await by('tune').click()
 await by('axis-system').click()
 await scan('tuning')
 assert.equal(await by('correction').inputValue(),'')
 assert(await by('confirm-axis').isEnabled())
 await submit(by('confirm-axis'),'/api/v1/plan/adjust')
 await by('confirm-axis').waitFor({state:'hidden'})
 const portrait=(await state()).journey.plan.portrait
 assert.equal(portrait.artSeed,seed)
 assert.equal(portrait.axes.find(x=>x.id==='system').source,'Твой выбор')
 await p.reload();await by('results').waitFor()
 assert.equal((await state()).journey.plan.portrait.artSeed,seed)
 await by('play').first().click();await by('scene').waitFor()
 await scan('scene',{short:true})
 await submit(by('option').first(),'/api/v1/plan/adjust');await by('verdict').waitFor()
 await scan('verdict')
 await by('leave').click();await by('choose').first().click();await by('map').waitFor()
 await scan('map')
 await by('portrait').click()
 await scan('details')
 await p.keyboard.press('Escape')
 await by('exports').click();await by('tg-link').waitFor()
 await p.keyboard.press('Escape')
 // Pin a real signed design plan to reproduce the second and third screenshots.
 const plan=await p.evaluate(async()=>{
    const res=await fetch('/api/v1/plan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({answers:[{id:'interest',text:'Хочу создавать баннеры и иллюстрации'}]})})
    const plan=await res.json()
    const s=JSON.parse(sessionStorage.getItem('pulse.gallery.v1'))
    s.journey={plan,done:{},played:{},selected:plan.tracks[0].id}
    sessionStorage.setItem('pulse.gallery.v1',JSON.stringify(s))
    return plan
 })
 assert.equal(plan.tracks[0].title,'Графический дизайнер')
 await p.reload();await by('map').waitFor()
 await by('ask').click()
 const input=p.getByLabel('Вопрос наставнику')
 async function send(text){
   await input.fill(text)
   const [r]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/api/v1/plan/ask')),input.press('Enter')])
   assert.equal(r.status(),200)
   await p.locator('.mMessage.assistant').last().waitFor()
   return r.json()
 }
 const response=await send('Как мне попасть на собеседование')
 assert.match(response.answer,/баннер/i)
 assert.match(response.answer,/резюме|портфолио/i)
 await scan('dialog')
 await p.getByRole('button',{name:'Да, давай'}).waitFor()
 assert((await p.locator('.mCompose').boundingBox()).height<88)
 assert.match((await send('Да, давай')).answer,/Здравствуйте|отклик/i)
 assert.equal(await p.locator('.mMessage.user').count(),2)
 await p.route('**/api/v1/plan/ask',route=>route.fulfill({status:503,json:{detail:'Повтори запрос'}}),{times:1})
 await input.fill('Хочу узнать больше об этой роли')
 await input.press('Enter')
 await p.getByRole('alert').waitFor()
 assert.equal(await input.inputValue(),'Хочу узнать больше об этой роли')
 await p.keyboard.press('Escape')
 await submit(by('feed'),'/api/v1/plan/feed')
 await p.locator('.mDialog .mLink').first().waitFor()
 await scan('materials')
 const summary=p.locator('.mDialog summary').last()
 if(await summary.count()){
   assert.equal(await summary.evaluate(el=>getComputedStyle(el).listStyleType),'none')
   assert.equal(await summary.locator('svg').count(),1)
 }
 assert.doesNotMatch(await p.locator('.mScroll').innerText(),/Джарвис|ансамбли моделей/i)
 assert.deepEqual(errors,[])
 assert.deepEqual(issues,[])
 console.log('PASS profile, 3 rejected fragments, positive confirmation, chat follow-up and retry, feed, 8 viewport sizes')
}finally{await browser.close()}
