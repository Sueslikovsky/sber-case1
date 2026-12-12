import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {mkdir} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {launchBrowser} from './browser.mjs'
import {url} from './checks.mjs'

const browser=await launchBrowser()
let fixture
try{
 const context=await browser.newContext({locale:'ru-RU',viewport:{width:390,height:844},reducedMotion:'reduce'})
 const p=await context.newPage()
 p.setDefaultTimeout(7500)
 await p.goto(url.href)
 await p.getByTestId('stage-school').waitFor()
 await p.waitForFunction(()=>navigator.serviceWorker?.controller)
 const manifestURL=await p.locator('link[rel=manifest]').getAttribute('href')
 assert.equal(manifestURL,'/manifest.webmanifest')
 const manifest=await p.request.get(new URL(manifestURL,url).href)
 assert.equal(manifest.status(),200)
 const data=await manifest.json()
 assert.equal(data.display,'standalone')
 assert.equal(data.start_url,'/')
 for(const side of [192,512]){
   const icon=data.icons.find(i=>i.sizes===side+'x'+side)
   const img=await p.request.get(new URL(icon.src,url).href)
   assert(img.ok())
   const png=await img.body()
   assert.equal(png.readUInt32BE(16),side)
   assert.equal(png.readUInt32BE(20),side)
 }
 if(browser.browserType().name()==='chromium'){
   const client=await context.newCDPSession(p)
   const manifestCheck=await client.send('Page.getAppManifest')
   assert.deepEqual(manifestCheck.errors.filter(e=>e.critical),[])
   const check=await client.send('Page.getInstallabilityErrors')
   // Playwright's isolated context is always private, where installation is disabled.
   assert.deepEqual(check.installabilityErrors.filter(e=>e.errorId!=='in-incognito'),[])
   if(check.installabilityErrors.length)console.log('Playwright private context blocks OS installation.')
 }
 const health=await p.evaluate(async()=>{
   const r=await fetch('/api/health')
   return r.status
 })
 assert.equal(health,200)
 await p.evaluate(()=>sessionStorage.setItem('pwa-test','test-data-private'))
 await context.setOffline(true)
 await p.reload({waitUntil:'domcontentloaded'})
 await p.getByRole('heading',{name:'Нет связи с сервером'}).waitFor()
 assert(!(await p.content()).includes('test-data-private'))
 assert.equal(await p.locator('script').count(),0)
 assert.deepEqual(await p.evaluate(()=>caches.keys()),[])
 const output=new URL('../output/',import.meta.url)
 await mkdir(output,{recursive:true})
 await p.screenshot({path:fileURLToPath(new URL('pwa-offline.png',output))})
 assert(await p.evaluate(async()=>{try{await fetch('/api/health',{cache:'no-store'});return false}catch{return true}}))
 await context.setOffline(false)
 await p.getByRole('link',{name:'Повторить попытку'}).click()
 await p.getByTestId('stage-school').waitFor()
 console.log('PASS manifest, icons, offline shell and recovery')

 // A disposable origin lets us simulate successive releases and an unavailable server.
 const sw=await (await p.request.get(new URL('/sw.js',url).href)).text()
 let release='one',status=200
 fixture=createServer((req,res)=>{
   if(req.url==='/sw.js'){
     res.setHeader('content-type','text/javascript')
     res.end(sw)
   }else{
     res.writeHead(status,{'content-type':'text/html','cache-control':'max-age=7200'})
     res.end('<!doctype html><title>'+release+'</title><h1>'+release+'</h1>')
   }
 })
 await new Promise(resolve=>fixture.listen(0,'127.0.0.1',resolve))
 const origin='http://127.0.0.1:'+fixture.address().port
 await p.goto(origin+'/')
 await p.evaluate(()=>navigator.serviceWorker.register('/sw.js'))
 await p.waitForFunction(()=>navigator.serviceWorker.controller)
 for(const version of ['two','three']){
   release=version
   const r=await p.goto(origin+'/')
   assert(r.fromServiceWorker())
   assert.equal(await p.title(),version)
 }
 for(const path of ['/admin','/tg','/hr','/embed','/api/health','/api/v1/exports/map.pdf','/?key=qa-only']){
   const r=await p.goto(origin+path)
   assert(!r.fromServiceWorker(),path+' must pass through')
 }
 status=503
 await p.goto(origin+'/')
 await p.getByRole('heading',{name:'Нет связи с сервером'}).waitFor()
 assert.deepEqual(await p.evaluate(()=>caches.keys()),[])
 console.log('PASS two consecutive updates, excluded routes, server failure, zero cached responses')
}finally{
 await browser.close()
 fixture?.close()
}
