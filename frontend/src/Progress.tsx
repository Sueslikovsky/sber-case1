import {useEffect,useRef,useState} from 'react'
import {request,session} from './Cabinet'
import type {Journey,Item} from './api'

type Progress={matched:boolean,revision:number,done:string[],telegram:boolean,courses:Record<string,number>,course_enabled:boolean,sources:Record<string,string>}
type Grant={enrollment:string,material_id:string}
const updated='pulse:progress-changed'
export const refreshSteps=()=>window.dispatchEvent(new Event(updated))
const same=(a:string[],b:string[])=>a.length===b.length&&a.every(id=>b.includes(id))

export function useProgress(j:Journey,save:(j:Journey)=>void,enabled:boolean){
 const [state,set]=useState<Progress>()
 const [error,warn]=useState('')
 const [busy,work]=useState(false)
 const latest=useRef(j),commit=useRef(save),previous=useRef<Progress|undefined>(undefined),serial=useRef(0)
 latest.current=j;commit.current=save
 const signature=j.plan.signature,track=j.selected
 const [counter,tick]=useState(0)
 useEffect(()=>{
   function refresh(){tick(x=>x+1)}
   window.addEventListener(updated,refresh)
   return ()=>window.removeEventListener(updated,refresh)
 },[])
 const key=enabled&&track?session():''
 useEffect(()=>{
   previous.current=undefined;set(undefined);warn('');work(false)
 },[key,track,signature])
 function receive(r:Progress,explicit=false){
   const current=latest.current
   if(!track||!key||key!==session()||current.plan.signature!==signature||current.selected!==track)return
   const old=previous.current
   if(r.matched&&old?.matched&&old.revision>r.revision)return
   previous.current=r
   set(r.matched?r:undefined)
   if(!r.matched)return
   const local=current.done[track]??[]
   if(same(local,r.done))return
   if(explicit||r.telegram||old?.telegram){
     commit.current({...current,done:{...current.done,[track]:r.done}})
   }else if(Object.values(r.sources).includes('partner')){
     const next=[...new Set([...local,...r.done.filter(id=>r.sources[id]==='partner')])]
     if(!same(next,local))commit.current({...current,done:{...current.done,[track]:next}})
   }
 }
 useEffect(()=>{
   if(!key||!track||busy)return
   let active=true,loading=false
   async function load(){
     if(document.hidden||loading)return
     loading=true
     const seq=serial.current
     try{
       const r=await request<Progress>('/progress',key,{signature,track})
       if(active&&seq===serial.current)receive(r)
     }catch{if(active&&previous.current?.telegram)warn('Связь с кабинетом прервалась. Обнови страницу для синхронизации.')}
     finally{loading=false}
   }
   void load()
   const timer=window.setInterval(()=>{
     const r=previous.current
     if(r?.matched&&(r.telegram||Object.keys(r.courses).length)||Date.now()<waitingUntil)void load()
   },5000)
   window.addEventListener('focus',load);document.addEventListener('visibilitychange',load)
   return ()=>{active=false;clearInterval(timer);window.removeEventListener('focus',load);document.removeEventListener('visibilitychange',load)}
 },[key,track,signature,counter,busy])
 async function toggle(step:string,checked:boolean){
   if(!track||!state?.telegram||busy||key!==session())return
   serial.current++;work(true);warn('')
   try{
     receive(await request<Progress>('/progress/check',key,{signature,track,step,checked,revision:state.revision}),true)
     window.dispatchEvent(new Event('pulse:career-refresh'))
   }catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Не удалось сохранить шаг. Проверь соединение.')}
   finally{work(false)}
 }
 return {state,error,busy,toggle}
}
let waitingUntil=0
export function waitForLink(){waitingUntil=Date.now()+306000;refreshSteps()}
export function ConfirmCourse({step,track,signature,pending}:{step:Item,track:string,signature:string,pending:boolean}){
 const [grant,show]=useState<Grant>()
 const [busy,work]=useState(false)
 const [error,warn]=useState('')
 async function link(cancel=false){
   work(true);warn('')
   try{
    const reply=await request<Grant>('/progress/'+(cancel?'revoke-course':'course'),session(),{signature,track,step:step.id})
    show(cancel?undefined:reply);refreshSteps()
   }catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Попробуй ещё раз.')}
   finally{work(false)}
 }
 return <details className="gMoreSteps"><summary>Подтверждение от учебной платформы</summary>
   <p>Только для платформ с интеграцией «Пульса». Когда платформа подтвердит шаг, он отметится на карте, а в портфолио появится закрытая запись.</p>
   {grant?<label>Код для платформы на 24 часа<input className="courseGrant" readOnly aria-label="Код курса" value={grant.enrollment} onFocus={e=>e.target.select()}/></label>
    :pending?<p>Ждём подтверждения от партнёра.</p>:null}
   <small>Номер материала · {step.id}</small>
   <div className="tryActions"><button type="button" className="softAction" disabled={busy} onClick={()=>link()}>{grant||pending?'Заменить код':'Разрешить и получить код'}</button>
   {(grant||pending)&&<button type="button" className="gText" disabled={busy} onClick={()=>link(true)}>Отозвать код</button>}</div>
   {error&&<p role="alert">{error}</p>}
 </details>
}
