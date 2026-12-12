import {useEffect, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import {ArrowLeft, ArrowUpRight, Check, ChevronRight, GraduationCap, Search, X} from 'lucide-react'
import type {Journey, ScheduleEvent, Track} from './api'
import {planRequest} from './api'
import {Sheet} from './GalleryUI'
import './Admission.css'

type Props = {journey:Journey, track:Track, save:(next:Journey)=>void}
type Program = {
 id:string, title:string, university:string, city:string, url:string, admission:string,
 reason:string, online:boolean, level:string, partner:boolean
}
type Options = {programs:Program[], preparation:string[], event:ScheduleEvent|null}

function campus(p:Program) {
 return [p.university,p.city,p.online?'Онлайн':''].filter(Boolean).join(' · ')
}
function normalized(s:string) {
 return s.toLowerCase().replace(/ё/g,'е').replace(/[^а-яa-z0-9]+/g,' ').trim()
}

export default function Admission(props:Props){
 // Saving the choice in the journey keeps archived versions independent.
 return <Picker key={props.journey.plan.signature+props.track.id} {...props}/>
}

function Picker({journey,track,save}:Props){
 const current=journey.admission?.[track.id]
 const [open,show]=useState(false)
 const [view,preview]=useState<string>()
 const [options,store]=useState<Options>()
 const [retry,attempt]=useState(0)
 const [error,warn]=useState('')
 const [query,filter]=useState('')
 const [limit,more]=useState(3)
 const [partner,partners]=useState(false)
 const heading=useRef<HTMLHeadingElement>(null)
 const selected=options?.programs.find(p=>p.id===current)
 const program=options?.programs.find(p=>p.id===view)
 const signed=journey.plan.signature
 useEffect(()=>{
   if(!open)return
   let active=true
   store(undefined)
   warn('')
   planRequest<Options>('admission',journey.plan,track.id,[]).then(data=>{
     if(active)store(data)
   }).catch((e:unknown)=>{
     if(active)warn(e instanceof Error&&e.name==='Error'?e.message:'Не удалось получить список вузов.')
   })
   return ()=>{active=false}
 },[open,signed,track.id,retry])
 useEffect(()=>{if(program)heading.current?.focus()},[program])
 function list(){
   preview(undefined)
   more(3)
   filter('')
   partners(false)
 }
 function change(p?:Program) {
   const admission={...journey.admission}
   if(p)admission[track.id]=p.id
   else delete admission[track.id]
   save({...journey,admission})
   if(p)preview(p.id)
   else list()
 }
 const terms=normalized(query).split(' ')
 const matches=options?.programs.filter(p=>{
   const text=normalized([p.title,campus(p),p.level].join(' '))
   return (!partner||p.partner) && terms.every(t=>text.includes(t))
 })??[]
 const resource=track.steps.find(s=>!journey.done[track.id]?.includes(s.id))??track.steps[0]
 const isChosen=!!program&&program.id===current
 return <>
  <button type="button" className="gText gExport admissionOpen" data-testid="admission" aria-haspopup="dialog"
    title={current?'Мой вуз':'Подобрать вуз'} onClick={()=>{list();preview(current);show(true)}}>
    <GraduationCap size={19} aria-hidden="true"/>{current?'Мой вуз':'Вузы'}
  </button>
  {open&&createPortal(<Sheet wide title={program?'План поступления':'Программы вузов'} close={()=>show(false)}>
   <section className="admission">
    {error?<><p role="alert">{error}</p><button type="button" className="adAction" onClick={()=>attempt(n=>n+1)}>Попробовать снова</button></>:
     !options?<p role="status">Подбираю программы…</p>:
     !options.programs.length?<p role="status">Для этого направления пока нет программ в справочнике.</p>:
     program?<div className="adDetail" data-testid="admission-detail">
       <div className="adBar">
         <button type="button" className="adAction" onClick={()=>preview(undefined)} data-testid="admission-list">
           <ArrowLeft size={16}/>К списку
         </button>
         {isChosen&&<span role="status"><Check size={17}/>В твоей карте</span>}
       </div>
       <div>
        <small>{campus(program)}</small>
        <h3 ref={heading} tabIndex={-1}>{program.title}</h3>
        <small>{program.level}{program.partner?' · В каталоге Сбера':''}</small>
       </div>
       {!isChosen&&<p>{program.reason}</p>}
       <div className="adBar">
         {isChosen?<a className="gPrimary" href={program.admission} target="_blank" rel="noopener noreferrer" data-testid="admission-apply">
          {program.admission.includes('gosuslugi.ru')?'Подача на Госуслугах':'Как поступить'}<ArrowUpRight size={17}/>
         </a>:<button type="button" className="gPrimary" data-testid="admission-choose" onClick={()=>change(program)}>
          <Check size={17}/>{selected?'Заменить в карте':'Добавить в карту'}
         </button>}
         <a className="adAction" href={program.url} target="_blank" rel="noopener noreferrer" data-testid="admission-site">О программе<ArrowUpRight size={16}/></a>
       </div>
       {isChosen&&<>
         <ol className="adSteps">
           {options.preparation.map((step,i)=><li key={step}>
             {step}
             {i===1&&resource&&<a href={resource.url} target="_blank" rel="noopener noreferrer">Материал из карты<ArrowUpRight size={15}/></a>}
           </li>)}
         </ol>
         {options.event&&<details>
           <summary>Событие по теме<ChevronRight size={17}/></summary>
           <a className="adAction" href={options.event.url} target="_blank" rel="noopener noreferrer">{options.event.title}<ArrowUpRight size={16}/></a>
           <small>{options.event.label} · Уточни возраст участников у организатора.</small>
         </details>}
       </>}
       <div className="adBar">
         <small>Набор и условия приёма проверь у вуза.</small>
         {isChosen&&<button type="button" className="adAction" data-testid="admission-remove" onClick={()=>change()}>Снять выбор</button>}
       </div>
     </div>:<>
       {current&&!selected&&<button className="adAction" type="button" onClick={()=>change()}>Убрать устаревшую программу из карты</button>}
       <div className="adFilters">
         <div className="adSearch">
           <Search size={18} aria-hidden="true"/>
           <input aria-label="Город, вуз или программа" placeholder="Город, вуз или программа" type="text" maxLength={70} value={query} data-testid="admission-search"
             onChange={e=>{filter(e.target.value);more(3)}}/>
           {query&&<button type="button" aria-label="Очистить поиск" onClick={()=>{filter('');more(3)}}><X size={17}/></button>}
         </div>
         {options.programs.some(p=>p.partner)&&<button type="button" className="adAction" aria-pressed={partner}
           onClick={()=>{partners(!partner);more(3)}}>{partner&&<Check size={15}/>}Со Сбером</button>}
       </div>
       <small role="status">{track.school_area} · найдено {matches.length}</small>
       <div className="adResults">
         {matches.slice(0,limit).map(p=><button type="button" key={p.id} data-testid="admission-option"
           onClick={()=>preview(p.id)}>
           <span><strong>{p.title}</strong><small>{campus(p)}</small></span>
           {p.id===current?<Check size={20} aria-label="Выбрано"/>:<ChevronRight size={19} aria-hidden="true"/>}
         </button>)}
         {!matches.length&&<><p>В этом направлении совпадений нет.</p><button type="button" className="adAction" onClick={list}>Сбросить фильтры</button></>}
       </div>
       {matches.length>limit&&<button type="button" className="adAction" onClick={()=>more(limit+5)}>Показать ещё {Math.min(5,matches.length-limit)}</button>}
     </>}
   </section>
  </Sheet>,document.body)}
 </>
}
