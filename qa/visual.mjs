import assert from 'node:assert/strict'
import {launchBrowser} from './browser.mjs'
import {makeSession,url} from './checks.mjs'

// Check the actual viewport. Full-page screenshots alone miss controls clipped by
// a scrollable dialog and actions below the bottom edge after a UI transition.
const browser=await launchBrowser()
try{
 const {page:p,checkResults}=await makeSession(browser,{width:320,height:568,name:'visual'})
 const by=id=>p.getByTestId(id)
 const settle=()=>p.evaluate(async()=>{
   await document.fonts.ready
   await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
 })
 async function visible(target){
   await target.waitFor()
   await settle()
   const hidden=await target.evaluate(el=>{
     const r=el.getBoundingClientRect()
     const x=r.left+r.width/2,y=r.top+r.height/2
     const edges=[[x,r.top+3],[x,r.bottom-3],[r.left+3,y],[r.right-3,y]]
     return edges.some(([x,y])=>!el.contains(document.elementFromPoint(x,y)))?el.outerHTML.slice(0,120):''
   })
   assert.equal(hidden,'','Clipped or covered control: '+hidden)
 }
 await p.goto(url.href)
 await visible(by('demo'))
 await by('demo').click()
 await visible(by('next'))
 await by('next').click()
 const choice=by('example').first()
 await visible(choice)
 const rect=await choice.boundingBox()
 await p.mouse.move(rect.x+rect.width/2,rect.y+rect.height-1)
 const positions=await choice.evaluate(async el=>{
   const y=[]
   for(let i=0;i<8;i++){
     await new Promise(resolve=>requestAnimationFrame(resolve))
     y.push(el.getBoundingClientRect().top)
   }
   return y
 })
 assert.equal(new Set(positions).size,1,'Answer moves at the lower hover edge')

 const response=await p.request.post(new URL('/api/v1/plan',url).href,{
   data:{answers:[{id:'interest',text:'Анализ данных и SQL'}]}
 })
 assert.equal(response.status(),200)
 const plan=await response.json()
 await p.evaluate(plan=>sessionStorage.setItem('pulse.gallery.v1',JSON.stringify({
   step:'results',restored:true,person:{minor:false,year:'1'},answers:[],
   journey:{plan,selected:plan.tracks[0].id,done:{},played:{}}
 })),plan)
 await p.reload()
 await by('map').waitFor()
 for(const large of [true,false]){
   await by('access').click()
   await by('access-large').click()
   await p.keyboard.press('Escape')
   for(const width of [320,390,690,768,919,920,981,1051,1200,1260,1366]){
     await p.setViewportSize({width,height:768})
     await settle()
     const layout=await p.evaluate(()=>{
       const rows=new Set([...document.querySelectorAll('.gNav button')].map(b=>b.offsetTop))
       return {large:document.documentElement.hasAttribute('data-large'),rows:rows.size,
         overflow:document.documentElement.scrollWidth>innerWidth}
     })
     assert.deepEqual(layout,{large,rows:1,overflow:false},'Map navigation at '+width)
   }
 }
 await p.setViewportSize({width:844,height:390})
 await by('ask').click()
 await visible(p.locator('.chatPrompts button').last())
 await p.setViewportSize({width:320,height:568})
 const input=p.getByLabel('Вопрос наставнику')
 await input.fill('Как мне попасть на собеседование?')
 await input.press('Enter')
 await visible(p.locator('.chatNext button').last())
 await visible(input)
 await p.keyboard.press('Escape')
 await by('tab-extra').click()
 await by('practice-interview').click()
 await p.getByLabel('Ответ на собеседовании').fill('Сравнил заявки за два месяца в SQL. Показал команде график. Число заявок выросло в два раза.')
 await p.getByLabel('Получить разбор').click()
 await visible(by('interview-next'))
 await p.keyboard.press('Escape')
 await by('play').click()
 await by('own-answer').click()
 await visible(by('scene-text'))
 await by('scene-text').fill('Вариант А')
 await by('interpret').click()
 await visible(by('commit-answer'))
 await by('commit-answer').click()
 await visible(by('scene-next'))
 await by('leave').click()
 await by('tab-skills').click()
 await by('lab-open').click()
 await by('lab-option').first().click()
 await visible(p.locator('.labFooter button'))
 await p.keyboard.press('Escape')
 await by('tab-event').click()
 await by('preview-ics').click()
 await by('event-read').waitFor()
 for(const width of [1280,768,320]){
   await p.setViewportSize({width,height:720})
   await settle()
   const days=p.locator('dialog[open] .fc-daygrid-day-number')
   assert.ok(await days.count()>=28)
   const ok=await days.evaluateAll(nodes=>nodes.every(el=>{
     const r=el.getBoundingClientRect()
     const range=document.createRange()
     range.selectNodeContents(el)
     return range.getClientRects().length===1&&r.left>=0&&r.right<=innerWidth
   }))
   assert.ok(ok,'Calendar day wraps or leaves viewport at '+width)
 }
 await checkResults()
 console.log('PASS hover, navigation, landscape chat, replies, rehearsal, role, lab and calendar resizes')
}finally{await browser.close()}
