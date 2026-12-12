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
const temp=await mkdtemp(join(tmpdir(),'pulse-hr-local-'))
const hr=randomBytes(32).toString('hex')
const env={...process.env,PULSE_HR_TOKEN:hr,PULSE_CABINET_PARTNER:'test-'+randomBytes(8).toString('hex'),
 PULSE_CABINET_DB:join(temp,'local.sqlite3'),PULSE_CABINET_POSTGRES:'',PULSE_AUDIT_MEMORY:'1',PULSE_QA_DIST:dist,
 PULSE_SIGNING_KEY:randomBytes(32).toString('hex'),PULSE_PUBLIC_BASE_URL:'',PULSE_LLAMA_URL:'',
 PULSE_OPPORTUNITIES_PATH:'',GIGACHAT_CREDENTIALS:'',GIGACHAT_ACCESS_TOKEN:'',PYTHONIOENCODING:'utf-8'}
const app=spawn(py,['-B','-u','-c',[
 'import socket,uvicorn,main,threading,sys,os,pathlib',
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
 const a=await page(),h=await page()
 const btn=(p,name)=>p.getByRole('button',{name,exact:true})
 const snap=async(p,name)=>{
   await p.evaluate(()=>document.fonts.ready)
   await p.waitForTimeout(210)
   const extra=await p.evaluate(()=>Math.max(document.documentElement.scrollWidth-document.documentElement.clientWidth,...[...document.querySelectorAll('dialog[open],.cbScope,.hrBody,.hrContent,.hrCards')].map(e=>e.scrollWidth-e.clientWidth)))
   if(process.env.PULSE_QA_PICTURES)await p.screenshot({path:join(process.env.PULSE_QA_PICTURES,'hr-'+name+'-'+width+'.png')})
   assert(extra<=2,'overflows '+extra+' '+name)
 }
 try{
 await h.goto(base+'/hr'); await h.getByLabel('Ключ организатора').waitFor()
 await snap(h,'login')
 await h.getByLabel('Ключ организатора').evaluate((input,token)=>{
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,token)
  input.dispatchEvent(new Event('input',{bubbles:true}))
 },hr)
 await btn(h,'Войти').click()
 await btn(h,'Каталог').click();await btn(h,'Добавить запись').click()
 await h.getByLabel('Название').fill('Работа аналитиком '+width)
 await h.getByLabel('Описание').fill('Обработка таблиц в SQL и Excel')
 await h.getByLabel('Ссылка на источник').fill('https://example.org/sql')
 await h.getByLabel('Заявки до').fill(new Date(Date.now()+60*86400000).toISOString().slice(0,10))
 await h.getByLabel('Убрать SQL').waitFor()
 await snap(h,'create')
 await btn(h.locator('dialog[open]'),'Опубликовать').click();await btn(h,'Подобрать кандидатов').first().waitFor()
 await snap(h,'catalog')
 await a.goto(base)
 const payload={minor:true,education:{year:'1',area:'Бизнес-информатика'},answers:[{id:'interest',text:'Анализ данных и SQL'}],finish:true}
 const plan=await (await a.request.post(base+'/api/v1/plan',{data:payload})).json()
 assert.equal(plan.portrait.minor,true)
 await a.evaluate(plan=>{
  const session={step:'results',restored:true,person:{minor:true,year:'1'},answers:[],draft:'',survey:null,forward:[],
   journey:{plan,selected:plan.tracks[0].id,done:{},played:{}}}
  sessionStorage.setItem('pulse.gallery.v1',JSON.stringify(session))
 },plan)
 await a.reload()
 await a.getByTestId('cabinet-open').click()
 await a.locator('.cbConsent input').first().check()
 assert(await btn(a,'Создать кабинет и сохранить').isDisabled())
 await a.locator('.cbConsent input').last().check()
 await snap(a,'first')
 await btn(a,'Создать кабинет и сохранить').click()
 await a.getByText('Карта сохранена.',{exact:false}).waitFor()
 await btn(a,'Доступ').click()
 await Promise.all([a.waitForResponse(r=>r.url().endsWith('/preferences')),a.getByLabel('Желаемый формат работы').selectOption({label:'Гибрид'})])
 await snap(a,'privacy')
 await btn(a,'Разрешить просмотр и приглашения').click()
 await btn(a,'Скрыть профиль и закрыть приглашения').waitFor()
 const num=(await a.locator('.cbScope .cbLine small').first().innerText()).match(/Профиль ([\da-f]{6})/)[1]
 await btn(h,'Подобрать кандидатов').first().click()
 const candidate=h.locator('article').filter({hasText:'Профиль '+num})
 await candidate.waitFor()
 await candidate.getByText('Гибрид').waitFor()
 await h.getByTestId('practice-filter').click()
 await candidate.waitFor({state:'detached'})
 await h.getByTestId('practice-filter').click()
 await candidate.waitFor()
 await snap(h,'profiles')
 await h.getByTestId('access').click()
 for(const setting of ['large','still','contrast'])await h.getByTestId('access-'+setting).click()
 await btn(h,'Закрыть').click()
 assert.equal(await h.locator('html').getAttribute('data-theme'),'a11y-high-contrast')
 await snap(h,'contrast')
 await candidate.locator('.hrName').click()
 await snap(h,'drawer')
 await btn(h.locator('dialog'),'Собеседование').click()
 await h.getByText('Приглашение отправлено в Пульсе.').waitFor()
 await btn(h,'Закрыть').click()
 await btn(a,'Обновить').click()
 await a.getByTestId('cabinet-pending').waitFor({state:'attached'})
 await a.locator('.cbTabs').getByText(/Входящие/).click()
 await btn(a,'Принять').click()
 await btn(a,'Подключить Сбер ID · Демо').click()
 await btn(a,'Разрешить показ демо-контакта').click()
 await btn(a,'Скрыть контакт').waitFor()
 await snap(a,'accepted')
 await btn(h,'Приглашения').click()
 await h.getByText(/example.invalid/).first().waitFor()
 await btn(a,'Доступ').click()
 await btn(a,'Отозвать согласие').click()
 await btn(a,'Подтверждаю отзыв согласия').click()
 await a.getByText('Кабинет приостановлен').waitFor()
 await Promise.all([h.waitForResponse(r=>r.url().endsWith('/hr/search')),btn(h,'Обновить').click()])
 await candidate.waitFor({state:'detached'})
 await btn(h,'Каталог').click()
 await btn(h,'Снять с публикации').first().click()
 await h.getByText('Запись снята с публикации.').waitFor()
 await btn(a,'Удалить кабинет').click()
 await btn(a,'Удалить все сохранения навсегда').click()
 await a.getByText('Кабинет удалён.').waitFor()
 assert.deepEqual(errors,[])
 console.log('PASS',width,'consent, catalog, search, invite, Sber demo, privacy, withdrawal')
 }finally{for(const context of contexts)await context.close()}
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
