// Isolated browser test. The Python child binds its own random loopback port and SQLite file.
// Use a built frontend and a Python with the backend dependencies. No existing HR credentials.
import {spawn} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {access,mkdtemp,readdir,unlink,rmdir} from 'node:fs/promises'
import {existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {launchBrowser} from './browser.mjs'
import assert from 'node:assert/strict'
const project=fileURLToPath(new URL('../',import.meta.url))
const venv=join(project, 'backend', '.venv', process.platform==='win32'?'Scripts/python.exe':'bin/python')
const py=process.env.PULSE_TEST_PYTHON||(existsSync(venv)?venv:'python')
const dist=resolve(process.env.PULSE_QA_DIST||join(project,'frontend','dist'))
await access(join(dist,'index.html'))
const temp=await mkdtemp(join(tmpdir(),'pulse-career-life-'))
const hr=randomBytes(32).toString('hex')
const env={...process.env,PULSE_HR_TOKEN:hr,PULSE_CABINET_PARTNER:'test-'+randomBytes(8).toString('hex'),
 PULSE_ECONOMY_DB:'',PULSE_CABINET_DB:join(temp,'local.sqlite3'),PULSE_CABINET_POSTGRES:'',PULSE_AUDIT_MEMORY:'1',PULSE_QA_DIST:dist,
 PULSE_SIGNING_KEY:randomBytes(32).toString('hex'),PULSE_PUBLIC_BASE_URL:'',PULSE_LLAMA_URL:'',
 PULSE_OPPORTUNITIES_PATH:'',GIGACHAT_CREDENTIALS:'',GIGACHAT_ACCESS_TOKEN:'',PYTHONIOENCODING:'utf-8'}
const app=spawn(py,['-B','-u','-c',[
 'import socket,uvicorn,main,threading,sys,os,pathlib',
 'import career_life_worker as worker',
 'worker.CHANNEL=pathlib.Path(os.environ["PULSE_CABINET_DB"]).with_name("mock-channel")',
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
].join('\n')],{cwd:join(project,'backend'),windowsHide:true,env,stdio:['pipe','pipe','inherit']})
let browser
try{
 app.on('error',()=>{})
 const lines=createInterface({input:app.stdout})
 const port=await new Promise((resolve,reject)=>{
  const timeout=setTimeout(()=>reject(new Error('QA startup timed out')),30000)
  app.once('error',err=>{clearTimeout(timeout);reject(err)})
  lines.on('line',line=>{
   if(/^HRQA \d+$/.test(line)){clearTimeout(timeout);resolve(Number(line.slice(5)))}
  })
  app.once('exit',()=>{clearTimeout(timeout);reject(new Error('QA server exited'))})
 })
 const base='http://127.0.0.1:'+port
 for(let n=0;n<100;n++){
   const health=await fetch(base+'/api/health',{redirect:'error'}).catch(()=>null)
   if(health?.ok){
     const result=await health.json()
     assert.equal(result.database,'sqlite')
     assert.equal(result.mode,'local')
     break
   }
   if(n===99)throw Error('QA server unavailable')
   await new Promise(resolve=>setTimeout(resolve,80))
 }
 browser=await launchBrowser()
for(const width of [1440,390]){
 const params={viewport:{width,height:width===1440?900:844},reducedMotion:'reduce'}
 const contexts=[],errors=[]
 async function page(){
  const c=await browser.newContext(params)
  contexts.push(c)
  await c.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort())
  const p=await c.newPage()
  p.setDefaultTimeout(7500)
  p.on('pageerror',err=>errors.push(err.message))
  p.on('response',r=>{if(r.status()>=400&&new URL(r.url()).pathname!=='/favicon.ico')errors.push(r.status()+' '+new URL(r.url()).pathname)})
  return p
 }
 const a=await page()
 const btn=(p,name)=>p.getByRole('button',{name,exact:true})
 const snap=async(p,name)=>{
   await p.evaluate(()=>document.fonts.ready)
   await p.waitForTimeout(210)
   const extra=await p.evaluate(()=>Math.max(document.documentElement.scrollWidth-document.documentElement.clientWidth,...[...document.querySelectorAll('dialog[open],.cbScope,.hrBody,.hrContent,.hrCards')].map(e=>e.scrollWidth-e.clientWidth)))
   if(process.env.PULSE_QA_PICTURES)await p.screenshot({path:join(process.env.PULSE_QA_PICTURES,'life-'+name+'-'+width+'.png')})
   assert(extra<=2,'overflows '+extra+' '+name)
 }
 try{
 await a.goto(base)
 const payload={minor:false,education:{year:'1',area:'Бизнес-информатика'},answers:[{id:'interest',text:'Анализ данных и SQL'}],finish:true}
 const plan=await (await a.request.post(base+'/api/v1/plan',{data:payload})).json()
 assert(!plan.portrait.minor)
 await a.evaluate(plan=>{
  const session={step:'results',restored:true,person:{minor:false,year:'1'},answers:[],draft:'',survey:null,forward:[],
   journey:{plan,selected:plan.tracks[0].id,done:{},played:{}}}
  sessionStorage.setItem('pulse.gallery.v1',JSON.stringify(session))
 },plan)
 await a.reload()
 const open=async()=>{await a.getByTestId('more').click();await a.getByTestId('life').click()}
 await open()
 await btn(a,'Войти или создать кабинет').click()
 await a.locator('.cbConsent input').first().check()
 await btn(a,'Создать кабинет и сохранить').click()
 await a.getByText('Карта сохранена.',{exact:false}).waitFor()
 await btn(a,'Закрыть кабинет').click()
 await a.getByTestId('outcome-interview').click()
 await a.getByText('Отметка сохранена.').waitFor()
 await snap(a,'results')
 await btn(a,'Подписки').click()
 await btn(a.getByTestId('career-life'),'Вакансии').click()
 await a.getByLabel('Что искать').fill('SQL')
 await a.getByPlaceholder('Все города').fill('Москва')
 await snap(a,'form')
 await btn(a,'Подписаться').click()
 await a.getByText('Подписка сохранена.').waitFor()
 const syntheticKey=await a.evaluate(()=>sessionStorage.getItem('pulse.cabinet.session'))
 assert(syntheticKey)
 const mini=await page()
 await mini.goto(base+'/tg')
 await mini.getByLabel('Ключ кабинета').fill(syntheticKey)
 await btn(mini,'Войти').click()
 await mini.locator('.lfRow').filter({hasText:'SQL'}).getByText('Москва').waitFor()
 await snap(mini,'mini')
 await btn(mini,'Выйти').click()
 assert.equal(await mini.getByLabel('Ключ кабинета').inputValue(),'')
 assert(await mini.evaluate(key=>![JSON.stringify(sessionStorage),JSON.stringify(localStorage),location.href].some(v=>v.includes(key)),syntheticKey))
 // Exercise the organizer editor too. The student filter requires the city
 // field to survive both the form submission and the catalogue projection.
 const h=await page()
 await h.goto(base+'/hr')
 await h.getByLabel('Ключ организатора').fill(hr)
 await btn(h,'Войти').click()
 await btn(h,'Каталог').click()
 await btn(h,'Добавить запись').click()
 await h.getByLabel('Название').fill('Работа аналитиком '+width)
 await h.getByLabel('Описание').fill('Обработка таблиц в SQL и Excel')
 await h.getByLabel('Город или формат').fill('Москва')
 await h.getByLabel('Ссылка на источник').fill('https://example.org/sql')
 await h.getByLabel('Заявки до').fill(new Date(Date.now()+60*86400000).toISOString().slice(0,10))
 await h.getByLabel('Убрать SQL').waitFor()
 await snap(h,'editor')
 await btn(h.locator('dialog[open]'),'Опубликовать').click()
 await h.getByText('Работа аналитиком '+width,{exact:true}).first().waitFor()
 await btn(a,'Обновить').click()
 await a.locator('.lfNews').first().waitFor()
 assert.equal(await a.locator('.lfNews').count(),1)
 assert((await a.locator('.lfNews').textContent()).includes('Москва · Работа аналитиком '+width))
 await snap(a,'publication')
 await a.getByTestId('cabinet-pending').waitFor({state:'attached'})
 await a.keyboard.press('Escape')
 await a.getByTestId('cabinet-open').click()
 await a.locator('.lfNews').first().waitFor()
 await btn(a,'Прочитать всё').click()
 await a.getByText('Прочитано.').waitFor()
 await btn(a,'Закрыть кабинет').click()
 await open()
 assert.equal(await a.getByTestId('outcome-interview').getAttribute('aria-pressed'),'true')
 await a.getByTestId('outcome-interview').click()
 await a.getByText('Отметка снята.').waitFor()
 await btn(a,'Подписки').click()
 await a.locator('.lfRow button').first().click()
 await a.getByText('Подписка отменена.').waitFor()
 assert.deepEqual(errors,[])
 console.log('PASS',width,'career outcomes, account creation, subscription, Mini App sign-in and exit, incoming publication, read receipt and removal')
 }catch(e){console.log(errors);await snap(a,'failed');throw e}
 finally{for(const context of contexts)await context.close()}
}
}finally{
 await browser?.close()
 if(app.pid&&app.exitCode===null){
  const done=once(app,'exit')
  app.stdin.end('stop\n')
  const grace=setTimeout(()=>app.kill(),5000)
  await done
  clearTimeout(grace)
 }
 // Delete only the newly created test database and its SQLite sidecars.
 for(const file of await readdir(temp)){
  if(/^local\.sqlite3(?:-journal|-wal|-shm)?$/.test(file))await unlink(join(temp,file))
 }
 await rmdir(temp)
}
