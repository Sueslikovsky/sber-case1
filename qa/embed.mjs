// Real browser test of the public widget, the built React app and its API.
// Both origins use the same isolated child. Do not write widget sessions to demo analytics.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createServer } from 'node:http'
import { once } from 'node:events'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { existsSync } from 'node:fs'
import { setTimeout as wait } from 'node:timers/promises'
import { launchBrowser } from './browser.mjs'

const backend=fileURLToPath(new URL('../backend/',import.meta.url))
const py=join(backend,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python')
const local='127.0.0.1'
const fixed={area:'Бизнес-информатика',year:'3',project:'Сводные таблицы в Excel для студенческого проекта',logic:8,numeric:9}
const sample={area:'Экономика',year:'2',project:'Анализ расходов в Excel',logic:7,numeric:11,minor:true}
const ignored={email:'private@example.invalid',firstName:'hidden-name',lastName:'hidden-surname',passport:'private-doc',documentDemo:true,health:'hidden-sensitive',guardian:true,sber:true,telephone:'hidden-phone',userId:'hidden-id',university:'hidden-college',notes:'private-notes'}
const localFetch=async (base,path)=>{
  const res=await fetch(new URL(path,base),{redirect:'error',signal:AbortSignal.timeout(3000)})
  assert.equal(res.status,200,path)
  return res
}
let widgetOrigin,partnerHTML
const host=createServer((req,res)=>{
  if(req.url!=='/partner.html'){res.writeHead(204);res.end();return}
  // Keep the real host page, changing only the script source and the example payload.
  const html=partnerHTML.replace('src="/pulse-widget.js"', 'src="'+widgetOrigin+'/pulse-widget.js"')
    .replace(/profile:\{[^}]*\}/,'profile:'+JSON.stringify({...sample,...ignored}))
    .replace(/onChoice:role=>([^\r\n]+)/,'onChoice:role=>{window.selected=role;$1}')
  res.writeHead(200,{'Content-Type':'text/html;charset=utf-8'});res.end(html)
})
host.listen(0,local)
await once(host,'listening')
const external='http://'+local+':'+host.address().port
// Let the OS choose an available port. Stdin EOF also stops uvicorn on Windows.
const script=`
import sys, socket, threading, uvicorn, os, secrets, tempfile
temp = tempfile.TemporaryDirectory()
os.environ.update(PULSE_CABINET_DB=temp.name+'/widget.db',PULSE_ECONOMY_DB=temp.name+'/usage.db',
                  PULSE_SIGNING_KEY=secrets.token_hex(32),PULSE_OPPORTUNITIES_PATH='')
sock=socket.socket()
sock.bind(("127.0.0.1",0))
print(sock.getsockname()[1],flush=True)
server=uvicorn.Server(uvicorn.Config("main:app",log_level="error",access_log=False))
def listen():
    sys.stdin.buffer.read(1)
    server.should_exit=True
threading.Thread(target=listen,daemon=True).start()
server.run(sockets=[sock])
`
const child=spawn(process.env.PULSE_TEST_PYTHON||(existsSync(py)?py:'python'),['-B','-c',script],{
  cwd:backend,windowsHide:true,stdio:['pipe','pipe','inherit'],
  env:{...process.env,PULSE_EMBED_ORIGINS:external,GIGACHAT_CREDENTIALS:'',GIGACHAT_ACCESS_TOKEN:'',PULSE_LLAMA_URL:'',PULSE_AUDIT_MEMORY:'1',PULSE_CABINET_POSTGRES:''}
})
let browser
try{
  const port=Number(await new Promise((resolve,reject)=>{
    child.stdout.once('data',line=>resolve(line.toString().trim()))
    child.once('error',reject);child.once('exit',()=>reject(Error('Widget server exited during startup')))
  }))
  assert(Number.isInteger(port)&&port>0)
  widgetOrigin='http://'+local+':'+port
  for(let n=0;n<60;n++){
    try{
      const {mode}=await (await localFetch(widgetOrigin,'/api/health')).json()
      assert.equal(mode,'local')
      break
    }catch(error){if(n===59||child.exitCode!==null)throw error;await wait(150)}
  }
  const policy=async path=>(await localFetch(widgetOrigin,path)).headers.get('content-security-policy')
  partnerHTML=await (await localFetch(widgetOrigin,'/partner.html')).text()
  assert((await policy('/embed')).includes(external))
  assert(!(await policy('/')).includes(external))
  assert(!(await policy('/partner.html')).includes(external))
  browser=await launchBrowser()
  await exercise(widgetOrigin,widgetOrigin,fixed,1440)
  await exercise(external,widgetOrigin,sample,390)
} finally {
  child.stdin.end()
  host.closeAllConnections();host.close()
  await browser?.close()
  if(child.exitCode===null){
    const timer=setTimeout(()=>child.kill(),3500)
    try{await once(child,'close')}finally{clearTimeout(timer)}
  }
}

async function exercise(origin,server,seed,width){
  const ctx=await browser.newContext({locale:'ru-RU',viewport:{width,height:900},reducedMotion:'reduce',serviceWorkers:'block'})
  try{
    const page=await ctx.newPage(),violations=[],bodies=[],requests=[]
    page.setDefaultTimeout(origin===server?35000:7000)
    page.on('pageerror',err=>violations.push(err.message))
    await ctx.route('**/*',async r=>{
      const req=r.request(),u=new URL(req.url())
      if(![origin,server].includes(u.origin)){violations.push('nonlocal request');return r.abort()}
      requests.push(req.url())
      if(req.method()==='POST'){
        if(u.origin!==server)violations.push('POST sent to partner')
        bodies.push({path:u.pathname,value:req.postDataJSON()})
      }
      await r.continue()
    })
    await ctx.addInitScript(()=>{
      window.received=[]
      window.addEventListener('message',e=>{
        if(e.data?.type?.startsWith('pulse:'))window.received.push({origin:e.origin,data:e.data})
      })
    })
    const first=page.waitForResponse(r=>r.url()===server+'/api/interview')
    await page.goto(origin+'/partner.html')
    const frame=page.frameLocator('#helper iframe'),get=id=>frame.getByTestId(id)
    let response=await (await first).json()
    await frame.locator('textarea[name=answer]').waitFor()
    const childFrame=page.frames().find(f=>f.url().startsWith(server+'/embed?'))
    assert(childFrame)
    assert.equal(new URL(childFrame.url()).searchParams.get('origin'),origin)
    assert.deepEqual(await childFrame.evaluate(()=>window.received),[{origin,data:{type:'pulse:init',profile:seed}}])
    assert.deepEqual(await page.evaluate(()=>window.received),[{origin:server,data:{type:'pulse:ready',version:1}}])
    const check=async ()=>{
      assert.equal(await frame.locator('input[name=firstName],input[name=email],.profileForm').count(),0)
      for(const f of [page,childFrame]){
        const w=await f.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth])
        assert(w[0]<=w[1]+1,'Horizontal overflow '+w.join('/'))
      }
    }
    await check()
    assert.equal(await get('voice').count(),1)
    assert.equal(await get('stage-student').count(),0)
    const generated=page.waitForResponse(r=>r.url()===server+'/api/v1/plan',{timeout:45000})
    const asked=[]
    for(let i=0;i<12&&response.question;i++){
      const q=response.question
      asked.push(q.id)
      await frame.getByRole('heading',{name:q.text,exact:true}).waitFor()
      const sampleAnswer=get('example').first()
      await sampleAnswer.scrollIntoViewIfNeeded()
      assert.equal((await sampleAnswer.innerText()).trim(),q.examples[0])
      const [next]=await Promise.all([page.waitForResponse(r=>r.url()===server+'/api/interview'),sampleAnswer.click()])
      const answer=next.request().postDataJSON().answers.find(a=>a.id===q.id)
      assert.equal(answer?.text,q.examples[0])
      assert(next.ok())
      response=await next.json()
    }
    assert.equal(asked[0],'goal')
    assert(!asked.includes('experience'),'Prior project must be reused')
    const plan=await generated
    assert(plan.ok())
    const snapshot=await plan.json()
    const {tracks}=snapshot
    await get('review').waitFor()
    await get('review-edit').click()
    assert((await get('review').innerText()).includes(seed.project))
    if(seed.minor!==undefined)assert.equal(snapshot.portrait.minor,seed.minor)
    await get('review-edit').click()
    await check()
    await get('match-5').click()
    await get('confirm').click()
    assert(tracks.length>=2)
    const index=origin===server?0:1,track=tracks[index]
    await get('results').waitFor();await check()
    await get('choose').nth(index).click()
    await get('map').waitFor();await check()
    const choice={roleId:track.id,title:track.title,materialIds:track.steps.map(s=>s.id)}
    assert.equal(choice.materialIds.length,3)
    await page.waitForFunction(()=>document.querySelector('#choice').textContent.startsWith('Выбрано'))
    assert((await page.locator('#choice').innerText()).includes(track.title))
    const outward=await page.evaluate(()=>window.received)
    assert.deepEqual(outward,[{origin:server,data:{type:'pulse:ready',version:1}},{origin:server,data:{type:'pulse:chosen',version:1,...choice}}])
    if(origin!==server)assert.deepEqual(await page.evaluate(()=>window.selected),choice)
    assert.deepEqual(await childFrame.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('pulse.'))),[])
    const primary=bodies.filter(x=>['/api/interview','/api/v1/plan'].includes(x.path))
    assert.equal(primary.length,asked.length+2)
    assert.equal(primary.filter(x=>x.path==='/api/v1/plan').length,1)
    for(const {path,value} of bodies){
      if(path==='/api/v1/economy/choices'||path==='/api/v1/economy/map'){
        assert.deepEqual(Object.keys(value).sort(),['plan','track_id'])
        assert.deepEqual(value.plan,snapshot)
        assert.equal(value.track_id,path.endsWith('/map')?track.id:tracks[0].id)
        continue
      }
      if(path==='/api/v1/exports/calendar-links'){
        assert.deepEqual(Object.keys(value).sort(),['done','plan','track_id'])
        assert.deepEqual(value.plan,snapshot)
        assert.equal(value.track_id,track.id)
        assert.deepEqual(value.done,[])
        continue
      }
      assert(['/api/interview','/api/v1/plan'].includes(path),'Unexpected POST to '+path)
      const allowed=['answers','education','finish','tests']
      if(seed.minor!==undefined)allowed.push('minor')
      assert.deepEqual(Object.keys(value).sort(),allowed.sort())
      assert.equal(value.minor,seed.minor)
      assert.deepEqual(value.education,{area:seed.area,year:seed.year})
      assert.deepEqual(value.tests,{logic:seed.logic,numeric:seed.numeric})
      for(const a of value.answers)assert.deepEqual(Object.keys(a).sort(),['id','question','text'])
    }
    assert(primary.at(-1).value.answers.some(a=>a.id==='experience'&&a.text===seed.project))
    const sent=JSON.stringify({requests,bodies,outward})
    for(const val of Object.values(ignored))if(typeof val==='string')assert(!sent.includes(val),'Unexpected profile field transmitted')
    assert.deepEqual(violations,[])
    console.log('PASS',width,origin===server?'same origin':'cross-origin',asked.length,'questions →',track.title,'→',choice.materialIds.length,'materials; profile, callback, requests, no registration, no overflow')
  }finally{await ctx.close()}
}

