// Start a disposable offline site and run the requested Playwright scenarios on it.
import {spawn} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {access,mkdtemp,mkdir} from 'node:fs/promises'
import {existsSync} from 'node:fs'
import {join,resolve,basename} from 'node:path'
import {fileURLToPath} from 'node:url'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import assert from 'node:assert/strict'

const root=fileURLToPath(new URL('../',import.meta.url))
const venv=join(root,'backend','.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python')
const py=process.env.PULSE_TEST_PYTHON||(existsSync(venv)?venv:'python')
const dist=resolve(process.env.PULSE_QA_DIST||join(root,'frontend','dist'))
await access(join(dist,'index.html'))
await mkdir(join(root,'tmp'),{recursive:true})
const dir=await mkdtemp(join(root,'tmp','isolated-'))
const key=()=>randomBytes(32).toString('hex')
const hr=key(),method=key()
const env=Object.fromEntries(Object.entries(process.env).filter(([name])=>!/^(PULSE_|GIGACHAT_|TELEGRAM_|BOT_TOKEN)/i.test(name)))
Object.assign(env,{PULSE_HR_TOKEN:hr,PULSE_METHOD_TOKEN:method,PULSE_CABINET_PARTNER:'qa-'+key().slice(0,8),
 PULSE_CABINET_DB:join(dir,'local.sqlite3'),PULSE_ECONOMY_DB:join(dir,'meter.sqlite3'),
 PULSE_VOICE_CACHE:join(dir,'voice-cache'),PULSE_AUDIT_MEMORY:'1',PULSE_QA_DIST:dist,
 PULSE_SIGNING_KEY:key(),PYTHONIOENCODING:'utf-8'})
const voiceTest=process.argv.slice(2).some(s=>s==='voice-ui'||s==='voice-flow')
const app=spawn(py,['-B','-u','-c',[
 'import socket,uvicorn,threading,sys,os,pathlib,cabinet_store',
 'cabinet_store.HOME=pathlib.Path(os.environ["PULSE_CABINET_DB"]).parent',
 'import main',
 ...(voiceTest?['import voice,wave','with wave.open("../qa/reports/voice/0.wav") as wav: voice.recognize(wav.readframes(wav.getnframes()))']:[]),
 'main.DIST=pathlib.Path(os.environ["PULSE_QA_DIST"]).resolve()',
 'sock=socket.socket()',
 'sock.bind(("127.0.0.1",0))',
 'server=uvicorn.Server(uvicorn.Config(main.app,log_level="error",access_log=False))',
 'def stop():',
 '    sys.stdin.readline()',
 '    server.should_exit=True',
 'threading.Thread(target=stop,daemon=True).start()',
 'print("SITE",sock.getsockname()[1])',
 'server.run(sockets=[sock])',
].join('\n')],{cwd:join(root,'backend'),windowsHide:true,env,stdio:['pipe','pipe','inherit']})
try{
 const lines=createInterface({input:app.stdout})
 const port=await new Promise((resolve,reject)=>{
  const timeout=setTimeout(()=>reject(new Error('QA startup timed out')),30000)
  app.once('error',err=>{clearTimeout(timeout);reject(err)})
  lines.on('line',line=>{if(/^SITE \d+$/.test(line)){clearTimeout(timeout);resolve(Number(line.slice(5)))}})
  app.once('exit',()=>{clearTimeout(timeout);reject(new Error('QA server exited'))})
 })
 const base='http://127.0.0.1:'+port+'/'
 let ok=false
 for(let n=0;n<100;n++){
   const health=await fetch(base+'api/health',{redirect:'error'}).catch(()=>null)
   if(health?.ok){
     const result=await health.json()
     assert.equal(result.database,'sqlite')
     assert.equal(result.mode,'local')
     ok=true;break
   }
   await new Promise(resolve=>setTimeout(resolve,80))
 }
 assert.ok(ok,'Test site unavailable')
 const suites=process.argv.slice(2)
 assert(suites.length,'Pass one or more QA file names')
 for(const suite of suites){
   assert(basename(suite)===suite && /^[a-z0-9-]+$/.test(suite))
   const file=join(root,'qa',suite+'.mjs')
   await access(file)
   console.log('Testing',suite)
   const test=spawn(process.execPath,[file],{cwd:root,windowsHide:true,stdio:'inherit',
     env:{...env,PULSE_TEST_PYTHON:py,PULSE_URL:base,PULSE_QA_DISPOSABLE:'1',PULSE_BROWSER:process.env.PULSE_BROWSER||''}})
   const [rc]=await once(test,'exit')
   if(rc!==0){console.error('Failed',suite);process.exitCode=1}
 }
} finally {
 if(app.exitCode===null){app.stdin.end('\n');await once(app,'exit')}
}
