// node qa/sculpture.mjs. No service, external images or network needed.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {launchBrowser} from './browser.mjs'

const source=fileURLToPath(new URL('../frontend/src/',import.meta.url))
const {build}=createRequire(import.meta.url)('../frontend/node_modules/esbuild')
const library=await build({bundle:true,format:'esm',write:false,stdin:{contents:
  "export * from './SculptureDesign';export * from './SculptureGeometry'",resolveDir:source}})
const {design,geometry,shapeFor,ids}=await import('data:text/javascript;base64,'+Buffer.from(library.outputFiles[0].contents).toString('base64'))
const examples=['Аналитик данных','Робототехника','Копирайтер','Менеджер','Инженер по защите',
  'Python','Юрист','Финансы','QA','iOS','DevOps']
const roles=examples.map(shapeFor)
assert.equal(new Set(roles).size,examples.length)

const angles=[]
for(const yaw of [-1,1])for(const pitch of [-1,1])for(const roll of [-1,1]){
 const ax=-.075+.122*pitch,ay=.176*yaw,az=.046*roll
 angles.push([Math.cos(ax),Math.sin(ax),Math.cos(ay),Math.sin(ay),Math.cos(az),Math.sin(az)])
}
let max=0
function verify(p){
 const {vertices:v,triangles:t}=geometry(p)
 assert.equal(t.length%3,0)
 assert(v.length>0&&v.every(Number.isFinite))
 assert(t.every(i=>i<v.length/8))
 for(let i=0;i<v.length;i+=8){
   const X=v[i],Y=v[i+1],Z=v[i+2]
   assert(Math.abs(Math.hypot(v[i+3],v[i+4],v[i+5])-1)<.001,'Invalid normal')
   if(p.shape!=='profile')continue
   for(const [a,b,c,d,e,f] of angles){
     const y=a*Y-b*Z,z=a*Z+b*Y,x=c*X-d*z
     max=Math.max(max,Math.abs(e*x-f*y),Math.abs(f*x+e*y))
   }
 }
}
for(const role of roles)verify(design(role,ids.map(()=>.5),1))
for(let family=0;family<ids.length;family++){
 const axes=ids.map((_,k)=>k===family?.92:.17)
 const seen=new Set(),styles=new Set()
 for(let n=0;n<1000&&seen.size<40;n++){
   const seed='test-'+n
   const p=design('profile',axes,1,seed)
   assert.equal(p.family,family)
   assert.deepEqual(p,design('profile',axes.slice(),1,seed))
   if(seen.has(p.variant))continue
   seen.add(p.variant)
   styles.add([p.folds,p.ratio.toFixed(2),p.round.toFixed(2),p.waist,p.taper].join('/'))
   verify(p)
 }
 assert.equal(seen.size,40)
 assert.equal(styles.size,40)
}
console.log('PASS 5 × 40 repeatable profile forms,',roles.length,'role meshes, max projected extent',max)
assert(max<.99,'Clipped sculpture at maximum parallax')

const app=await build({bundle:true,jsx:'automatic',write:false,outfile:'Sculpture.js',
  define:{'process.env.NODE_ENV':'"development"'},
  stdin:{resolveDir:source,loader:'tsx',contents:`
    import {StrictMode} from 'react'
    import {createRoot} from 'react-dom/client'
    import Sculpture from './Sculpture'
    import {paint} from './SculptureGeometry'
    import {design} from './SculptureDesign'
    window.verifyFrames=()=>{
      const canvas=document.createElement('canvas')
      canvas.style.width='140px'
      document.body.appendChild(canvas)
      const gl=canvas.getContext('webgl',{antialias:true,alpha:true,depth:true})
      const axes=[.82,.3,.2,.1,.05]
      const start=design('profile',axes,1,'origin')
      const renderer=paint(canvas,start)
      const opposite=Array.from({length:50},(_,i)=>design('profile',axes,1,String(i)))
        .find(p=>p.twist*start.twist<0&&Math.abs(p.twist)>1.9)
      let count=0,minArea=Infinity
      for(const p of [start,opposite,design('profile',axes.reverse(),1,'next')]){
        for(let i=0;i<8;i++){
          renderer.render(i,Math.sin(i),Math.cos(i),p,.115)
          const w=canvas.width,rgba=new Uint8Array(w*w*4)
          gl.readPixels(0,0,w,w,gl.RGBA,gl.UNSIGNED_BYTE,rgba)
          let area=0
          for(let y=0;y<w;y++)for(let x=0;x<w;x++){
            const offset=(y*w+x)*4
            if(rgba[offset+3]!==255)continue
            if(!x||!y||x+1===w||y+1===w)throw Error('Clipped silhouette')
            if(Math.max(...rgba.subarray(offset,offset+3))<42)throw Error('Black pixel')
            area++
          }
          if(rgba[(Math.floor(w*.5)*w+Math.floor(w*.5))*4+3]<255)throw Error('Transparent centre')
          minArea=Math.min(minArea,area/(w*w));count++
        }
      }
      renderer.dispose()
      canvas.remove()
      return {minArea,count}
    }
    const root=createRoot(document.getElementById('root'))
    window.draw=props=>root.render(<StrictMode><Sculpture {...props}/></StrictMode>)
    window.draw({})
  `}})
const browser=await launchBrowser()
try{
 const page=await browser.newPage({viewport:{width:1366,height:768},reducedMotion:'no-preference'})
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 await page.setContent('<div class="heroArt" id="root" style="width:min(500px,90vw);aspect-ratio:1"></div>')
 await page.addStyleTag({content:app.outputFiles.find(f=>f.path.endsWith('.css')).text})
 await page.addScriptTag({content:app.outputFiles.find(f=>f.path.endsWith('.js')).text})
 const canvas=page.locator('canvas'),svg=page.locator('svg')
 const axes=ids.map((id,i)=>({id,value:i===2?90:20}))
 const seed='private-candidate-id'
 async function checkPalette(params){
   const actual=await page.locator('.sculpture').evaluate(el=>{
     const style=getComputedStyle(el)
     return {
       gradient:style.backgroundImage,ring:getComputedStyle(el,'::before').borderColor,
       colors:['ink','body','sky'].map(name=>style.getPropertyValue('--sculpture-'+name).match(/\d+/g).map(Number))
     }
   })
   assert.deepEqual(actual.colors,params.colors.slice(0,3).map(rgb=>rgb.map(v=>Math.round(v*255))))
   assert(actual.gradient.includes('radial-gradient'))
   assert.notEqual(actual.ring,'rgba(0, 0, 0, 0)')
   return actual.gradient
 }
 await page.locator('[data-style=welcome]').waitFor()
 if(await page.evaluate(()=>!!document.createElement('canvas').getContext('webgl'))){
   await canvas.waitFor({timeout:3500})
   await page.evaluate(props=>{window.initial=document.querySelector('canvas');window.draw(props)},{seed,axes})
   await page.locator('[data-style=code]').waitFor()
   await page.waitForTimeout(1000)
   await checkPalette(design('profile',axes.map(a=>a.value/100),0,seed))
   assert.equal(await page.evaluate(()=>window.initial===document.querySelector('canvas')),true)
   assert.equal(await page.evaluate(()=>window.initial.getContext('webgl').getError()),0)
   const frames=await page.evaluate(()=>window.verifyFrames())
   assert(frames.minArea>.18)
   console.log('PASS',frames.count,'actual GL frames, opposite spirals, no holes in the centre or black facets')
   await page.evaluate(()=>window.initial.getContext('webgl').getExtension('WEBGL_lose_context')?.loseContext())
   await svg.waitFor({timeout:3500})
 }else console.log('WebGL unavailable, testing SVG only.')
 await page.evaluate(props=>window.draw(props),{axes,seed,still:true})
 await svg.waitFor()
 const outline=()=>svg.locator('clipPath path').getAttribute('d')
 const before=await outline()
 await page.evaluate(props=>window.draw(props),{axes:[...axes].reverse(),seed,still:true})
 await page.waitForTimeout(90)
 assert.equal(await outline(),before)
 assert(!(await page.content()).includes(seed),'No private ID in the DOM')
 await page.evaluate(props=>window.draw(props),{axes,seed:'other-seed',still:true})
 await page.waitForFunction(path=>document.querySelector('clipPath path')?.getAttribute('d')!==path,before)
 assert.notEqual(await outline(),before)
 await page.evaluate(props=>window.draw(props),{axes,seed,small:true})
 await page.locator('[data-size=small] svg').waitFor()
 await checkPalette(design('profile',axes.map(a=>a.value/100),0,seed))
 assert.equal(await canvas.count(),0)
 await page.setViewportSize({width:375,height:812})
 const washes=new Set()
 for(const family of ids){
   const scores=ids.map(id=>({id,value:id===family?90:20}))
   await page.evaluate(props=>window.draw(props),{axes:scores,seed})
   await page.locator('[data-style='+family+'][data-size=full][data-flat=true] svg').waitFor()
   await page.locator('.sculpture').evaluate(el=>Promise.all(el.getAnimations().map(anim=>anim.finished)))
   washes.add(await checkPalette(design('profile',scores.map(a=>a.value/100),0,seed)))
 }
 assert.equal(washes.size,ids.length)
 await page.evaluate(()=>document.documentElement.toggleAttribute('data-contrast',true))
 assert.equal(await page.locator('.sculpture').evaluate(el=>getComputedStyle(el).backgroundImage),'none')
 await page.evaluate(()=>document.documentElement.removeAttribute('data-contrast'))
 for(const role of examples){
   await page.evaluate(role=>window.draw({role}),role)
   await page.locator('[data-shape='+shapeFor(role)+'] svg').waitFor()
   await checkPalette(design(shapeFor(role),ids.map(()=>.5),0))
   assert.equal(await canvas.count(),0)
 }
 await page.emulateMedia({reducedMotion:'reduce'})
 console.log('PASS matching halo for all five styles and eleven roles, contrast mode and thumbnails')
 await page.setViewportSize({width:1366,height:768})
 await page.evaluate(props=>window.draw(props),{axes,seed})
 await page.locator('[data-shape=profile] svg').waitFor()
 assert.equal(await outline(),before)
 assert.deepEqual(errors,[])
 console.log('PASS StrictMode, live update, recovery, phone, thumbnails and reduced motion')
}finally{await browser.close()}
