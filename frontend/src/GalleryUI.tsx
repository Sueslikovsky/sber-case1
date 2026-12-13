import {useEffect,useLayoutEffect,useRef,useState,type ReactNode} from 'react'
import {Check,ChevronDown,X} from 'lucide-react'
import type {Axis} from './api'
import {readMeter} from './sessionMetrics'

type Prefs={contrast:boolean,large:boolean,still:boolean,simple:boolean}
const defaults:Prefs={contrast:false,large:false,still:false,simple:false}
export function useAccess(){
 const [access,set]=useState<Prefs>(()=>{try{return {...defaults,...JSON.parse(localStorage.getItem('pulse.access.v1')||'{}')}}catch{return defaults}})
 useEffect(()=>{
  const html=document.documentElement
  html.dataset.theme=access.contrast?'a11y-high-contrast':html.hasAttribute('data-simulation')?'simulation-dark':'gallery-light'
  for(const [key,value] of Object.entries(access))html.toggleAttribute('data-'+key,!!value)
  try{localStorage.setItem('pulse.access.v1',JSON.stringify(access))}catch{/* optional */}
 },[access])
 return {access,toggle:(key:keyof Prefs|'all')=>set(v=>{
   if(key!=='all')return {...v,[key]:!v[key]}
   const enabled=!(v.contrast&&v.still&&v.large)
   return {contrast:enabled,large:enabled,still:enabled,simple:enabled}
 })}
}
export function Access({access,toggle}:ReturnType<typeof useAccess>){
 return <div className="gAccess">
   <button type="button" className="gAllAccess" data-testid="access-all" onClick={()=>toggle('all')}>{access.contrast&&access.still&&access.large?'Вернуть обычный вид':'Включить всё'}</button>
   {(['contrast','large','still','simple'] as const).map((id,i)=>
   <button key={id} role="switch" aria-checked={access[id]} data-testid={'access-'+id} onClick={()=>toggle(id)}>
     {['Высокий контраст','Крупный текст','Без анимаций и 3D','Объяснять проще'][i]}<i/>
   </button>)}</div>
}
export function Logo(){
 return <div className="gLogo"><svg viewBox="0 0 42 42" width="40" height="40" fill="none" aria-hidden="true">
   <path d="M4 23A17 17 0 1 0 29 6M22 4A17 17 0 0 0 6 14" stroke="currentColor" strokeWidth="4.3" strokeLinecap="round"/>
   <path d="M5 23H13L17 14L22 28L27 17L38 8" stroke="currentColor" strokeWidth="3.6" strokeLinejoin="round" strokeLinecap="round"/>
 </svg>Пульс</div>
}
export function Progress({progress}:{progress:number}){
 return <div className="gProgress" role="progressbar" aria-label="Знакомство" aria-valuenow={Math.round(progress*100)}><i style={{transform:'scaleX('+progress+')'}}/></div>
}
export function Sheet({title,children,close,wide=false}:{title:string,children:ReactNode,close:()=>void,wide?:boolean}){
  const el=useRef<HTMLDialogElement>(null)
  useLayoutEffect(()=>{
    const dialog=el.current!
    const opener=document.activeElement
    dialog.showModal()
    return ()=>{
      dialog.close()
      if(opener instanceof HTMLElement&&opener.isConnected&&document.activeElement===document.body)opener.focus({preventScroll:true})
    }
  },[])
  return <dialog ref={el} className={'gSheet'+(wide?' wide':'')} aria-label={title} onCancel={close} onClick={e=>{if(e.target===el.current)close()}}>
    <div className="dialogBody">
      <div className="split"><h2>{title}</h2><button className="iconBtn" type="button" aria-label="Закрыть" onClick={close}><X size={21}/></button></div>
      {children}
    </div>
  </dialog>
}
type AuditData={total:number,rows:{provider:string,task:string,fields:string[],status:string,count:number}[],policy:string}
export function Audit(){
 const meter=readMeter()
 const [data,set]=useState<AuditData>()
 const [error,warn]=useState(false)
 useEffect(()=>{
   const c=new AbortController()
   fetch('/api/v1/ai/audit',{signal:c.signal,cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(set).catch(()=>{if(!c.signal.aborted)warn(true)})
   return ()=>c.abort()
 },[])
 return <>
  <p>Для подбора нужны только ответы об учёбе, интересах и опыте. Не вводи контакты, номера документов и сведения о здоровье.</p>
  <p>GigaChat получает темы, навыки и задания из карты. Если включить передачу текста в «Диалоге», модель также получит текущий вопрос без переписки. При закрытии диалога разрешение сбрасывается. Диктовка через браузер включается отдельно и может передать запись поставщику браузера.</p>
  {meter&&<div className="gAudit" data-testid="token-meter"><strong>До первой карты · {meter.tokens} из {meter.limit} токенов</strong>
   <p>{meter.limit?'Осталось '+meter.remaining:'Только локальные ответы'}{meter.estimated?' · по оценке '+meter.estimated:''}</p></div>}
  {data?<><strong>Журнал ИИ · {data.total} операций</strong><small>{data.policy}</small>
   {data.rows.map((r,i)=><div className="gAudit" key={i}><strong>{r.task} · {r.count}</strong><p>{r.provider==='local'?'Локально':r.provider} · {r.status}</p>
    {!!r.fields.length&&<small>{r.fields.join(', ')}</small>}</div>)}</>:<p role="status">{error?'Журнал сейчас недоступен.':'Открываю журнал…'}</p>}
 </>
}
export function StageArt({children,progress,stage,label}:{children:ReactNode,progress:number,stage:boolean,label:string}){
 return <div className={'gDisplay'+(stage?' first':'')} aria-hidden="true">
  <div className="gObject">{children}</div>
  <div className="gSignature"><i/><span>{stage?'Твой профиль':label}</span><b>·</b>{stage?'Начальная форма':progress===1?'Собран':'В процессе'}</div>
 </div>
}
export function AxisList({axes,compact=false,onCorrect}:{axes:Axis[],compact?:boolean,onCorrect?:(axis:Axis)=>void}){
 const [active,expand]=useState('')
 const sorted=[...axes].sort((a,b)=>b.value-a.value)
 const [more,setMore]=useState(!compact)
 return <div className="gAxes">
   {(more?sorted:sorted.slice(0,3)).map(a=><div key={a.id} className="gAxis" data-axis={a.id}>
     <button className="gAxisHead" aria-expanded={active===a.id} onClick={()=>expand(active===a.id?'':a.id)}>
       <span>{a.label}</span><i aria-hidden><b style={{width:Math.max(0,Math.min(100,a.value))+'%'}}/></i>
       <small>{a.value>0?a.source:'Нет данных'}</small><ChevronDown size={16}/>
     </button>
     {active===a.id&&<div className="gEvidence"><small className="gEvidenceSource">{a.source}</small><p>{a.evidence}</p>{onCorrect&&<button className="gText" onClick={()=>onCorrect(a)}>Уточнить вывод</button>}</div>}
   </div>)}
   {!more&&sorted.length>3&&<button className="gText" onClick={()=>setMore(true)}>Все темы <ChevronDown size={15}/></button>}
   {more&&<small>Полоса показывает вес темы в профиле.</small>}
 </div>
}
export function Confirm({children,busy=false,onClick}:{children:ReactNode,busy?:boolean,onClick:()=>void}){
 return <button className="gPrimary" disabled={busy} onClick={onClick}><Check size={17}/>{children}</button>
}
