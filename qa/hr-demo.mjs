// Run with node qa/hr-demo.mjs after building the frontend. No running stack needed.
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {once} from 'node:events'
import {existsSync} from 'node:fs'
import {access,mkdtemp,readdir,rmdir,unlink,writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {createInterface} from 'node:readline'
import {fileURLToPath} from 'node:url'
import {launchBrowser} from './browser.mjs'

const project=fileURLToPath(new URL('../',import.meta.url))
const backend=join(project,'backend')
const venv=join(backend,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python')
const python=process.env.PULSE_TEST_PYTHON||(existsSync(venv)?venv:'python')
const dist=resolve(process.env.PULSE_QA_DIST||join(project,'frontend','dist'))
await access(join(dist,'index.html'))
const sandbox=await mkdtemp(join(tmpdir(),'pulse-hr-demo-'))
const secret=()=>randomBytes(32).toString('hex')
const regular=secret(),demo='test-'+secret()
const env=Object.fromEntries(Object.entries(process.env)
 .filter(([name])=>!/^(PULSE_|GIGACHAT_|TELEGRAM_|BOT_TOKEN)/i.test(name)))
Object.assign(env,{
 PULSE_QA_DIST:dist,PULSE_CABINET_DB:join(sandbox,'local.sqlite3'),PULSE_AUDIT_MEMORY:'1',
 PULSE_CABINET_PARTNER:'demo-qa-'+secret().slice(0,12),PULSE_HR_TOKEN:regular,
 PULSE_SIGNING_KEY:secret(),PYTHONIOENCODING:'utf-8'
})
const button=(page,name)=>page.getByRole('button',{name,exact:true})
const pathOf=r=>new URL(r.url()).pathname
const cabinet='/api/v1/cabinet'
const search=r=>pathOf(r)===cabinet+'/hr/search'&&r.ok()
let app,browser

async function start(){
 await writeFile(join(sandbox,'hr-test.txt'),demo,{flag:'wx',mode:0o600})
 // Point the backend at temporary key storage before loading any application modules.
 app=spawn(python,['-B','-u','-c',[
  'import os, pathlib, socket, sys, threading, uvicorn, cabinet_store',
  'cabinet_store.HOME=pathlib.Path(os.environ["PULSE_CABINET_DB"]).parent',
  'import main',
  'main.DIST=pathlib.Path(os.environ["PULSE_QA_DIST"]).resolve()',
  'sock=socket.socket()',
  'sock.bind(("127.0.0.1",0))',
  'server=uvicorn.Server(uvicorn.Config(main.app,log_level="error",access_log=False))',
  'def stop():',
  '    sys.stdin.readline()',
  '    server.should_exit=True',
  'threading.Thread(target=stop,daemon=True).start()',
  'print("HRQA",sock.getsockname()[1])',
  'server.run(sockets=[sock])',
 ].join('\n')],{cwd:backend,env,windowsHide:true,stdio:['pipe','pipe','inherit']})
 const port=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>reject(Error('Local HR QA server timed out')),30000)
  app.once('error',e=>{clearTimeout(timer);reject(e)})
  app.once('exit',()=>{clearTimeout(timer);reject(Error('Local HR QA server exited'))})
  createInterface({input:app.stdout}).on('line',line=>{
   if(/^HRQA \d+$/.test(line)){clearTimeout(timer);resolve(Number(line.slice(5)))}
  })
 })
 const base='http://127.0.0.1:'+port
 for(let i=0;i<100;i++){
  const response=await fetch(base+'/api/health',{redirect:'error'}).catch(()=>null)
  if(response?.ok){
   const health=await response.json()
   assert.equal(health.database,'sqlite')
   assert.equal(health.mode,'local')
   return base
  }
  await new Promise(resolve=>setTimeout(resolve,80))
 }
 throw Error('Local HR QA server unavailable')
}

async function run(base,width,height){
 const context=await browser.newContext({viewport:{width,height},locale:'ru-RU',reducedMotion:'reduce'})
 context.setDefaultTimeout(15000)
 const errors=[]
 context.on('page',p=>p.on('pageerror',err=>errors.push(err.message)))
 context.on('response',r=>{
  if(r.status()>=400&&pathOf(r).startsWith('/api/'))errors.push(r.status()+' '+pathOf(r))
 })
 await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort())
 async function list(token){
  const r=await context.request.get(base+cabinet+'/hr',{headers:{Authorization:'Bearer '+token}})
  assert.equal(r.status(),200)
  return (await r.json()).candidates
 }
 try{
  const hr=await context.newPage()
  await hr.goto(base+'/?hr-demo=1')
  await hr.getByRole('heading',{name:'Нужна новая тестовая анкета'}).waitFor()
  await hr.goto(base+'/hr')
  await hr.getByLabel('Ключ организатора').fill(demo)
  await Promise.all([hr.waitForResponse(search),button(hr,'Войти').click()])
  await hr.getByText('Нет открытых профилей').waitFor()
  await hr.evaluate(()=>sessionStorage.setItem('pulse.cabinet.session','qa-parent-tab'))
  const [student]=await Promise.all([
   context.waitForEvent('page'),button(hr,'Добавить тестового студента').click()
  ])
  await student.waitForURL(base+'/?hr-demo=1')
  await student.getByText('Тестовый студент',{exact:true}).waitFor()
  const by=id=>student.getByTestId(id)
  assert(await student.evaluate(()=>window.opener===null&&!sessionStorage.getItem('pulse.cabinet.session')))
  assert.equal(await hr.evaluate(()=>sessionStorage.getItem('pulse.cabinet.session')),'qa-parent-tab')
  student.on('request',req=>{
   const path=pathOf(req)
   if(!/^\/api\/(?:interview|v1\/(?:interview|plan|cabinet)(?:\/|$))/.test(path))return
   const headers=req.headers()
   if(!headers['x-pulse-demo-student']||headers.authorization==='Bearer '+demo)errors.push('Wrong student credentials at '+path)
  })

  // Use the real interview, ability to save a comparison, and subsequent role choice.
  await by('demo').click()
  await by('next').click()
  for(let n=0;n<10;n++){
   await student.locator('[data-testid="review"],[data-testid="example"]:not(:disabled)').first().waitFor()
   if(await by('review').isVisible())break
   await Promise.all([student.waitForResponse(r=>pathOf(r).endsWith('/interview')),by('example').first().click()])
  }
  await by('match-5').click()
  await by('confirm').click()
  await by('choose').first().waitFor()
  await by('cabinet-open').click()
  await student.locator('.cbConsent input').check()
  await button(student,'Создать кабинет и сохранить').click()
  await student.getByText('Карта сохранена.',{exact:false}).waitFor()
  await by('profile-visibility').click()
  await button(student,'К выбору направления').waitFor()
  assert.equal(await by('share-profile').count(),0)
  assert(await student.evaluate(()=>!!sessionStorage.getItem('pulse.demo.cabinet.session')&&
   !!sessionStorage.getItem('pulse.demo.gallery.v1')&&!sessionStorage.getItem('pulse.gallery.v1')))
  await button(student,'К выбору направления').click()
  await by('choose').first().click()
  await by('map').waitFor()
  await by('cabinet-open').click()
  await button(student,'Доступ').click()
  await by('share-profile').waitFor()
  assert.equal((await list(demo)).length,0)
  const [publication]=await Promise.all([
   student.waitForResponse(r=>pathOf(r)===cabinet+'/preferences'),by('share-profile').click()
  ])
  assert.equal(publication.status(),200)
  const profile=await publication.json()
  assert(profile.demo&&profile.share&&profile.selected)
  await student.getByText('Профиль виден тестовому HR',{exact:true}).waitFor()
  assert.equal((await list(regular)).length,0,'Demo student appeared in the normal workspace')

  // A focus change or the periodic refresh must work without the manual refresh button.
  const card=hr.locator('.hrPerson').filter({hasText:'Профиль '+profile.id.slice(0,6)})
  await Promise.all([hr.waitForResponse(search),hr.bringToFront()])
  await card.getByText(profile.versions[0].role,{exact:true}).waitFor()
  assert.equal(await hr.locator('.hrPerson').count(),1)
  await student.bringToFront()
  await button(student,'Скрыть профиль и закрыть приглашения').click()
  await by('share-profile').waitFor()
  await Promise.all([hr.waitForResponse(search),hr.bringToFront()])
  await card.waitFor({state:'detached'})
  await hr.getByText('Нет открытых профилей').waitFor()
  assert.equal((await list(demo)).length,0)
  assert.deepEqual(errors,[])
  console.log('PASS',width,'demo popup, interview, comparison, role choice, consent, isolation, live list, withdrawal')
 }finally{await context.close()}
}

try{
 const base=await start()
 browser=await launchBrowser()
 for(const [width,height] of [[1440,900],[390,844]])await run(base,width,height)
}finally{
 await browser?.close()
 if(app?.pid&&app.exitCode===null){
  const exit=once(app,'exit')
  app.stdin.end('stop\n')
  const timeout=setTimeout(()=>app.kill(),5000)
  await exit
  clearTimeout(timeout)
 }
 for(const file of await readdir(sandbox)){
  if(/^(?:hr-test\.txt|local\.sqlite3(?:-journal|-wal|-shm)?)$/.test(file))await unlink(join(sandbox,file))
 }
 await rmdir(sandbox)
}
