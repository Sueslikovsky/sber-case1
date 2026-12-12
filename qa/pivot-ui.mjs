// Isolated browser test. The Python child binds its own random loopback port and SQLite file.
// Use a built frontend and a Python with the backend dependencies. No existing HR credentials.
import {spawn} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {access,mkdir,mkdtemp,readdir,unlink,rmdir} from 'node:fs/promises'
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
const temp=await mkdtemp(join(tmpdir(),'pulse-pivot-'))
const hr=randomBytes(32).toString('hex')
const env={...process.env,PULSE_HR_TOKEN:hr,PULSE_CABINET_PARTNER:'test-'+randomBytes(8).toString('hex'),
 PULSE_CABINET_DB:join(temp,'local.sqlite3'),PULSE_CABINET_POSTGRES:'',PULSE_AUDIT_MEMORY:'1',PULSE_QA_DIST:dist,
 PULSE_SIGNING_KEY:randomBytes(32).toString('hex'),PULSE_PUBLIC_BASE_URL:'',PULSE_LLAMA_URL:'',
 PULSE_OPPORTUNITIES_PATH:'',PULSE_EVENTS_PATH:join(temp,'no-static-events.json'),GIGACHAT_CREDENTIALS:'',GIGACHAT_ACCESS_TOKEN:'',PYTHONIOENCODING:'utf-8'}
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
 await mkdir(join(project,'output'),{recursive:true})
 const url=base+'/'
 const today=new Date(Date.now()+5*3600*1000).toISOString().slice(0,10)
 const pub=await fetch(url+'api/v1/cabinet/hr/catalog',{method:'POST',headers:{Authorization:'Bearer '+hr,'Content-Type':'application/json'},
   body:JSON.stringify({kind:'event',title:'Практикум для аналитиков',description:'Исследуем данные и строим диаграммы на Python.',url:'https://example.org/lab',start:today,end:today})})
 assert.equal(pub.status,200)

for(const [width,height] of [[1440,900],[390,844]]){
 const p=await browser.newPage({viewport:{width,height},locale:'ru-RU',reducedMotion:'reduce'})
 const issues=[]
 p.on('pageerror',e=>issues.push(e.message));p.on('response',r=>{if(r.status()>=400&&r.url().includes('/api'))console.log('HTTP',r.status(),r.url())})
 const by=id=>p.getByTestId(id);p.setDefaultTimeout(7500)
 const shot=async n=>{await p.waitForTimeout(300);await p.screenshot({path:join(project,'output','next-'+n+'-'+width+'.png'),fullPage:!(await p.locator('dialog[open]').count())});const metrics=await p.evaluate(()=>[document.documentElement.scrollWidth,document.documentElement.scrollHeight]);assert.equal(metrics[0],width,n);console.log(width,n,metrics)}
 await p.goto(url);await by('stage-student').waitFor()
 await by('demo').click();await by('next').click();await by('example').first().waitFor()
 for(let i=0;i<8;i++){
   if(await by('review').count())break
   await Promise.all([p.waitForResponse(r=>r.url().endsWith('/api/interview')),by('example').first().click()])
   await p.locator('[data-testid="review"],[data-testid="example"]:not(:disabled)').first().waitFor()
 }
 await by('review').waitFor();await by('match-5').click();await by('confirm').click()
 const [m]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/economy/map')),by('choose').first().click()])
 assert.equal(m.status(),200)
 await by('map').waitFor();await shot('map')
 await by('ask').click();await shot('chat')
 const input=p.getByLabel('Вопрос наставнику')
 await input.fill('Как мне попасть на собеседование?')
 await input.press('Enter');await p.locator('.mMessage.assistant').waitFor();await shot('reply')
 await input.fill('Проведи пробное собеседование');await input.press('Enter')
 await by('interview-question').waitFor()
 await shot('practice')
 for(let i=0;i<6;i++){
   await by('interview-question').waitFor()
   const reply=p.getByLabel('Ответ на собеседовании')
   await reply.fill(['На учебном проекте я сравнил три варианта таблицы и сэкономил команде два часа.','На хакатоне мне понравилось искать закономерности в данных.','Сначала я сверю исходные данные с примером и проверю их на ошибки.','Я проверю число ошибок и сравню с результатами коллег.','Обсудим с коллегами и проверим оба способа на время и качество.','На проекте я изменил таблицу и время работы сократилось вдвое.'][i])
   await p.getByRole('button',{name:'Получить разбор'}).click()
   await by('interview-feedback').waitFor()
   if(!i)await shot('feedback')
   await by('interview-next').click()
 }
 await by('interview-summary').waitFor();await shot('summary')
 await p.keyboard.press('Escape')
 await by('ask').click()
 await input.fill('Примерить вторую роль');await input.press('Enter')
 await by('scene').waitFor()
 await by('leave').click()
 await by('more').click();await by('life').click()
 await p.getByRole('dialog').last().waitFor();await shot('life')
 await p.keyboard.press('Escape')
 await by('menu').click();await p.getByRole('button',{name:'Данные и ИИ'}).click()
 await by('token-meter').waitFor()
 await p.keyboard.press('Escape')
 await by('cabinet-open').click()
 const btn=name=>p.getByRole('button',{name,exact:true})
 await p.locator('.cbConsent input').first().check()
 await btn('Создать кабинет и сохранить').click()
 await btn('Доступ').click()
 await p.getByText('Исследование напоминаний',{exact:true}).click()
 await btn('Согласен участвовать').click()
 await btn('Выйти из исследования').waitFor()
 await btn('События').click()
 await btn('Записаться в Пульсе').click()
 await btn('Пропуск').waitFor()
 await btn('Закрыть кабинет').click()
 const hrpage=await browser.newPage({viewport:{width,height},locale:'ru-RU',reducedMotion:'reduce'})
 hrpage.setDefaultTimeout(7500)
 await hrpage.goto(url+'hr')
 await hrpage.getByLabel('Ключ организатора').fill(hr)
 await hrpage.getByRole('button',{name:'Войти'}).click()
 await hrpage.getByRole('button',{name:'Каталог',exact:true}).click()
 await hrpage.getByTestId('room-qr').click()
 const code=await hrpage.getByTestId('room-code').textContent()
 assert.match(code,/^[A-Z2-7]{10}$/)
 if(width>480){
   await by('cabinet-open').click()
   await btn('События').click()
   await btn('Ввести код мероприятия').click()
   await by('room-input').fill(code)
   await by('room-preview').click()
 }else{
   await p.goto(url+'#attend='+code)
 }
 await by('room-confirm').waitFor().catch(async err=>{
   console.log('QR diagnostics',issues,await p.evaluate(()=>({hash:!!location.hash,loggedIn:!!sessionStorage.getItem('pulse.cabinet.session'),controls:[...document.querySelectorAll('dialog[open] button')].map(b=>b.textContent),alert:document.querySelector('[role=alert]')?.textContent})))
   throw err
 })
 assert.equal(new URL(p.url()).hash,'')
 await by('room-confirm').click()
 await p.getByText('Посещение отмечено',{exact:true}).waitFor()
 await shot('visit')
 await hrpage.close()
 await p.goto(new URL('/admin',url).href)
 await p.getByLabel('Ключ организатора').fill(hr)
 await p.getByRole('button',{name:'Войти'}).click();await by('map-count').waitFor()
 await shot('economy')
 await p.getByLabel('Период отчёта').selectOption('0')
 await p.getByLabel('Начало периода').fill(today)
 const [query]=await Promise.all([p.waitForResponse(r=>r.url().includes('/hr/economy?start=')),btn('Показать').click()])
 assert.equal(query.status(),200)
 const summary=await query.json()
 assert.equal(summary.days,1)
 assert.ok(summary.maps>0)
 await by('map-count').waitFor()
 await p.getByLabel('Период отчёта').selectOption('7')
 await by('map-count').waitFor()
 await p.getByLabel('Рубли за 1 000 токенов').fill('0,93')
 await p.getByRole('button',{name:'100 000',exact:true}).click()
 await by('eco-model').click();await by('benchmark').waitFor();await shot('benchmark');assert.equal(await p.locator('.ecoHourGrid button').count(),24);await p.locator('.ecoHourGrid button').first().click()
 await by('eco-results').click();await shot('results')
 await p.getByText('Исследование напоминаний',{exact:true}).click()
 await p.getByText('A · Без подсказки',{exact:true}).waitFor()
 assert.deepEqual(issues,[]);await p.close()
}
 console.log('Pivot UI passed')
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
