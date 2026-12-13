import {lazy, Suspense, useEffect, useId, useRef, useState} from 'react'
import {ArrowRight, Bell, BriefcaseBusiness, CalendarDays, ChevronDown, ChevronLeft, Copy, FolderClock, LogOut, QrCode, RefreshCw, Save, UserRound, X} from 'lucide-react'
import type {Journey,ScheduleEvent} from './api'
import './Cabinet.css'
import './CabinetVisibility.css'
import {demoStudent,demoHeaders} from './demoStudent'
import {RoomEntry} from './RoomCheckin'
import {Portfolio,SavedChats,type Evidence} from './Portfolio'

type EventInfo = Pick<ScheduleEvent,'id'|'label'|'title'|'url'|'document_required'|'document_label'>
type Booking = EventInfo & {status:'joined'|'visited'|'cancelled'}
type Card = {id:string, title:string, url:string, deadline:string, kind:'course'|'internship'|'vacancy'}
type Application = Card & {status:'pending'|'accepted'|'declined'|'cancelled', submission:string, when:string}
type Invite = {id:string,topic:string,title?:string,url?:string,offer?:string,demo_contact?:string,status:'pending'|'accepted'|'declined'}
type Version = {version:number, when:string, role:string, done:number, total:number}
type Account = {
 selected?:string|null,demo?:boolean,
 pilot?:boolean,pilot_available?:boolean,
 has_watches?:boolean,
 work_format:string,
 minor:boolean,guardian:boolean, id:string, version:number, versions:Version[], share:boolean, notify:boolean,
 event:EventInfo|null, events:Booking[], invites:Invite[], gaps:string[], follow:string[],
 offers:(Card&{description:string,reason?:string})[], applications:Application[],
 notes:{id:string, text:string, url:string|null, when:string}[],news?:{id:string,text:string,url:string,when:string,unread:boolean}[]
}
type Ticket = {code:string, matrix:string[]}
export type Candidate = Omit<Version,"when"|"version"> & {id:string,shared_at?:string,work_format:string,skills:string[],studying:string[],shortlisted:boolean,artSeed?:string,axes:{id:string,value:number}[], visits:number, progress:Version[], invites:Invite[], applications:Application[],portfolio?:Evidence[]}
type Props = {minor?:boolean,guardian?:boolean,sber?:boolean,onGuardian?:(v:boolean)=>void,onSber?:(v:boolean)=>void,journey?:Journey, onRestore:(j:Journey)=>void}
const path='/api/v1/cabinet'
const keyName=demoStudent?'pulse.demo.cabinet.session':'pulse.cabinet.session'
const clearEvent='pulse:cabinet-clear'
const pageSize=3
const waiting=(a?:Account)=>(a?.invites.filter(i=>i.status==='pending').length??0)+(a?.news?.filter(n=>n.unread).length??0)
const SubscriptionList=lazy(()=>import('./CareerLife').then(m=>({default:m.SubscriptionList})))
const consent='Согласен на хранение до 12 версий карты, прогресса и записей в кабинете до удаления аккаунта.'
const status={pending:'Ожидает ответа',accepted:'Принято',declined:'Отклонено',joined:'Заявка в Пульсе',cancelled:'Отменено',visited:'Посещение подтверждено'}
const tabs=['Карта','Портфолио','События','Заявки','Входящие','Доступ'] as const
const kind={course:'Курс',internship:'Стажировка',vacancy:'Вакансия'}
const deadline=(s:string)=>s.split('-').reverse().join('.')
export {HRPanel} from './HRPanel'
const date=(s:string)=>new Date(s).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})

export async function request<T>(route:string,key:string,data?:unknown,method=data?'POST':'GET'):Promise<T>{
 const res=await fetch(path+route,{method,signal:AbortSignal.timeout(15000),cache:'no-store',redirect:'error',
   headers:{...demoHeaders(),...(data?{'Content-Type':'application/json'}:{}),...(key?{Authorization:'Bearer '+key}:{})},
   body:data?JSON.stringify(data):undefined})
 const obj=await res.json().catch(()=>null)
 if(!res.ok||!obj)throw Object.assign(new Error(typeof obj?.detail==='string'?obj.detail:'Не удалось получить данные. Попробуй ещё раз.'),{status:res.status})
 return obj
}
export function useAction(){
 const [busy,working]=useState(false)
 const [error,warn]=useState('')
 const [notice,info]=useState('')
 async function run(fn:()=>Promise<void>){
   if(busy)return
   working(true);warn('');info('')
   try{await fn()}catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Нет связи с кабинетом. Попробуй ещё раз.')}
   finally{working(false)}
 }
 return {busy,run,info,warn,feedback:error?<p className="cbError" role="alert">{error}</p>:notice?<p role="status" className="cbNotice">{notice}</p>:null}
}
function displayQR(t:Ticket){
 const size=t.matrix.length+8
 return <svg className="cbQR" role="img" aria-label="Пропуск на событие" viewBox={'0 0 '+size+' '+size} shapeRendering="crispEdges">
   <rect width={size} height={size} fill="white"/>
   <path d={t.matrix.flatMap((row,y)=>row.split('').map((bit,x)=>bit==='1'?'M'+(x+4)+' '+(y+4)+'h1v1h-1z':'')).join('')} fill="black" stroke="none"/>
 </svg>
}
let volatileKey=''
export function session(){
 try{return sessionStorage.getItem(keyName)??volatileKey}catch{return volatileKey}
}
function remember(key:string){
 volatileKey=key
 try{if(key)sessionStorage.setItem(keyName,key);else sessionStorage.removeItem(keyName)}catch{/* Restricted embeds keep the key only in memory. */}
  window.dispatchEvent(new Event('pulse:progress-changed'))
}
export function clearCabinetSession(){
 remember('')
 window.dispatchEvent(new Event(clearEvent))
}
function payload(j:Journey){
 const admission=j.admission&&Object.fromEntries(Object.entries(j.admission)
    .filter(([id])=>j.plan.tracks.some(t=>t.id===id&&t.school_area)))
 return {plan:j.plan,selected:j.selected,done:j.done,played:j.played,admission}
}

type Draft={goal:string,metric:string,notes:string[],step:number,revision?:string,when?:string}
const projectSteps=['1. Сформулируй гипотезу','2. Проверь данные','3. Объясни вывод']
const projectPrompts=['Что хочешь проверить и почему?','Какие данные понадобятся? Как их проверишь?','Что показал расчёт? Какое решение предложишь?']
const emptyDraft=():Draft=>({goal:'',metric:'',notes:['','',''],step:0})
function Practice(){
 const [fields,setFields]=useState(['150','30',''])
 const {busy,run,warn,info,feedback}=useAction()
 const [visits,actions,answer]=fields
 function change(values:string[]){setFields(values);warn('');info('')}
 function task(){
   const next=visits==='150'?['70','21','']:['150','30','']
   change(next)
 }
 return <section className="cbBlock">
  <h3>Практика · доля заявок</h3>
  <p>Посетитель оставляет не более одной заявки. Какой процент посетителей подал заявку? Округли до сотых. Числа можно изменить.</p>
  <form className="cbGroup" onSubmit={e=>{e.preventDefault();run(async()=>{
    const r=await request<{correct:boolean,explanation:string}>('/project/conversion','',{visits:Number(visits),actions:Number(actions),answer})
    if(r.correct)info('Верно. '+r.explanation)
    else warn('Проверь, что делишь число заявок на число посетителей. '+r.explanation)
  })}}>
   <div className="cbNumbers">{['Посетители','Заявки'].map((label,i)=><label key={label}>{label}
    <input required inputMode="numeric" pattern="[0-9]{1,7}" disabled={busy} value={fields[i]} onChange={e=>change(fields.map((n,j)=>i===j?e.target.value:n))}/></label>)}</div>
   <label>Твой ответ, %<input required disabled={busy} inputMode="decimal" value={answer} maxLength={12}
     onChange={e=>change([visits,actions,e.target.value])} placeholder="Например, 12,5"/></label>
   <div className="cbLine"><button className="cbAction" type="submit" disabled={busy}>Проверить</button>
    <button className="cbLink" disabled={busy} type="button" onClick={task}>Другой пример</button></div>
   {feedback}
   <small>Ответ не сохраняется и не влияет на карьерные рекомендации.</small>
  </form>
 </section>
}
function Project({token}:{token:string}){
 const [draft,setDraft]=useState<Draft>()
 const [remove,askRemove]=useState(false)
 const {busy,run,warn,info,feedback}=useAction()
 const load=()=>run(async()=>{
   const data=await request<{project:Draft|null}>('/project',token)
   setDraft(data.project??emptyDraft());askRemove(false)
 })
 useEffect(()=>{load()},[token])
 function edit(changes:Partial<Draft>){setDraft(d=>d?{...d,...changes}:d);askRemove(false);info('');warn('')}
 return <div className="cbGroup cbProject">
   <h3>Личный учебный проект</h3>
   <small>Необязательный черновик. В кабинет попадут только сохранённые изменения. Не указывай личные данные. Работодатель и нейросеть не видят эти записи.</small>
   {draft&&<form className="cbGroup" onSubmit={e=>{e.preventDefault();run(async()=>{
     const {goal,metric,step,notes,revision}=draft
     const saved=await request<{project:Draft}>('/project',token,{goal,metric,step,notes,revision})
     setDraft(saved.project);info('Проект сохранён. При следующем входе откроется этот шаг.')
   })}}>
    <label>Цель<input value={draft.goal} disabled={busy} required maxLength={240} placeholder="Упростить запись на мероприятие" onChange={e=>edit({goal:e.target.value})}/></label>
    <label>Метрика<input value={draft.metric} disabled={busy} required maxLength={120} placeholder="Доля отправленных заявок, %" onChange={e=>edit({metric:e.target.value})}/></label>
    <label>Текущий шаг<select value={draft.step} disabled={busy} onChange={e=>edit({step:Number(e.target.value)})}>{projectSteps.map((s,i)=><option value={i} key={s}>{s}</option>)}</select></label>
    <label>{projectPrompts[draft.step]}<textarea value={draft.notes[draft.step]} disabled={busy} maxLength={1600} placeholder="Черновик этого шага" onChange={e=>edit({notes:draft.notes.map((s,i)=>i===draft.step?e.target.value:s)})}/></label>
    {draft.when&&<small>Последнее сохранение · {date(draft.when)}</small>}
    <div className="cbLine"><button className="cbAction" disabled={busy||!draft.goal.trim()||!draft.metric.trim()}><Save size={16}/>Сохранить проект</button>
     {draft.revision&&<button type="button" disabled={busy} className="cbDanger" onClick={()=>askRemove(!remove)}>{remove?'Отмена':'Удалить проект'}</button>}</div>
    {remove&&<button type="button" className="cbDanger" disabled={busy} onClick={()=>run(async()=>{
      await request('/project',token,{revision:draft.revision},'DELETE')
      setDraft(emptyDraft());askRemove(false);info('Учебный проект удалён. Карта сохранилась.')
    })}>Удалить цель, метрику и все три черновика</button>}
   </form>}
   {feedback}
   {(!draft||draft.revision)&&<button className="cbLink" disabled={busy} onClick={load}>Открыть последнюю сохранённую версию</button>}
   <details className="cbFold"><summary>Упражнение по метрике<ChevronDown size={16}/></summary><Practice/></details>
 </div>
}

function EventJoin({event,busy,join}:{event:EventInfo,busy:boolean,join:(confirmed:boolean)=>void}){
 const [review,showReview]=useState(false)
 const [confirmed,confirm]=useState(false)
 const required=event.document_required===true
 return <section className="cbGroup" data-testid="event-signup">
  <a rel="noopener noreferrer" target="_blank" href={event.url}>{event.title} ↗</a>
  <small>{event.label}</small>
  {required&&review?<div className="cbGroup cbEventDocument" data-testid="event-document">
   <strong>Что взять с собой</strong>
   <p>На входе организатор попросит показать {event.document_label?.trim()?<>документ «{event.document_label.trim()}»</>:'документ из условий участия'}. Номер и скан не нужны.</p>
   <label className="cbConsent">
    <input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>confirm(e.target.checked)}/>
    Возьму документ с собой и покажу на входе
   </label>
   <div className="cbLine">
    <button type="button" className="cbAction" disabled={busy||!confirmed} onClick={()=>join(confirmed)}>Подтвердить запись</button>
    <button type="button" className="cbLink" disabled={busy} onClick={()=>{confirm(false);showReview(false)}}>Назад</button>
   </div>
  </div>:<button type="button" className="cbAction" disabled={busy} onClick={()=>required?showReview(true):join(false)}>Записаться в Пульсе</button>}
 </section>
}

export default function Cabinet({journey,onRestore,minor=false,guardian=false,sber=false,onGuardian,onSber}:Props){
 const [locked,lock]=useState(false)
 const [confirmGuardian,allowGuardian]=useState(false)
 const [removeGuardian,revoke]=useState(false)
 const [demo,connect]=useState(false)
 const child=minor||Boolean((journey?.plan.portrait as {minor?:boolean}|undefined)?.minor)
 const linked=onSber?sber:(demo||sber)
 const modal=useRef<HTMLDialogElement>(null)
 const content=useRef<HTMLDivElement>(null)
 const [account,setAccount]=useState<Account>()
 const [key,store]=useState(session)
 const restoredKey=useRef(key)
 const [pending,setPending]=useState(0)
 const [checkInbox,watch]=useState(false)
 const [offset,setOffset]=useState(0)
 const [newsExpanded,expandNews]=useState(false)
 const [older,showOlder]=useState(false)
 const noticeId=useId()
 const [entry,type]=useState('')
 const [tab,go]=useState<typeof tabs[number]>('Карта')
 const [attendance,joinRoom]=useState<string>()
 const {busy,run,warn,info,feedback}=useAction()
 type Hint={title:string,url:string,version:number,adaptive:boolean}
 const [nudge,remind]=useState<Hint>()
 useEffect(()=>{
   const route=()=>{
     const match=location.hash.match(/^#attend=([a-z2-7]{10})$/i)
     if(!match||busy)return
     history.replaceState(history.state,'',location.pathname+location.search)
     joinRoom(match[1].toUpperCase())
     if(!modal.current?.open)open()
     go('События')
   }
   route()
   window.addEventListener('hashchange',route)
   return ()=>window.removeEventListener('hashchange',route)
 },[key,busy])
 const [agree,approve]=useState(false)
 const [ticket,show]=useState<Ticket>()
 const [reveal,visible]=useState(false)
 const [created,firstSave]=useState(false)
 const [confirm,confirmDelete]=useState(false)
 const current=account?.versions[0]
 const chosen=journey?.plan.tracks.find(track=>track.id===journey.selected)
 const shareRole=chosen?.title||(account?.selected?current?.role:undefined)
 const test=demoStudent||!!account?.demo
 const visibility=account?.share?(test?'Профиль виден тестовому HR':'Профиль виден работодателю'):(test?'Профиль скрыт от тестового HR':'Профиль скрыт от работодателя')
 function set(a?:Account){
   // A closed cabinet needs only the pending count, never the invitation contents.
   setAccount(modal.current?.open?a:undefined)
   setPending(waiting(a))
   watch(!!(a?.has_watches||a?.share))
 }
 function start(token:string,a:Account){
   lock(false);allowGuardian(false);set(a);store(token);remember(token);type('');approve(false)
 }
 function exit(){
   remind(undefined);joinRoom(undefined)
   lock(false);connect(false);allowGuardian(false);revoke(false);set(undefined);store('');remember('');visible(false);show(undefined);go('Карта')
   approve(false);confirmDelete(false);warn('');info('');type('');firstSave(false);setOffset(0)
 }
 useEffect(()=>{
   window.addEventListener(clearEvent,exit)
   return ()=>window.removeEventListener(clearEvent,exit)
 },[])
 useEffect(()=>{
   if(!key||busy)return
   let live=true,loading=false
   async function refresh(){
     if(document.hidden||loading)return
     loading=true
     try{
       const state=await request<Account|{locked:true}>('/me',key)
       if(!live)return
       if('locked' in state){
         lock(true);set();show(undefined);visible(false);allowGuardian(false)
       }else{lock(false);set(state)}
     }catch(error){
       if(!live)return
       if(error instanceof Error&&'status' in error&&error.status===401)exit()
       else setPending(0)
     }finally{loading=false}
   }
   if(restoredKey.current===key){restoredKey.current='';void refresh()}
   document.addEventListener('visibilitychange',refresh)
   window.addEventListener('focus',refresh)
   window.addEventListener('pulse:career-refresh',refresh)
   const timer=checkInbox?window.setInterval(refresh,30000):undefined
   return ()=>{
     live=false
     window.clearInterval(timer)
     window.removeEventListener('pulse:career-refresh',refresh)
     document.removeEventListener('visibilitychange',refresh)
     window.removeEventListener('focus',refresh)
   }
 },[key,busy,checkInbox])
 function login(token:string){
   run(async()=>{
     try{
       const state=await request<Account|{locked:true}>('/me',token)
       if('locked' in state){set(undefined);lock(true);store(token);remember(token);type('');return}
       start(token,state)
       remind(undefined)
       if(state.pilot){
         const r=await request<{hint:Hint|null}>('/pilot/visit',token,{}).catch(()=>null)
         if(r?.hint)remind(r.hint)
       }
     }
     catch(e){set(undefined);throw e}
   })
 }
 function open(){
   expandNews(false)
   showOlder(false)
   go(pending?'Входящие':'Карта');setOffset(0);warn('');info('');show(undefined);visible(false);confirmDelete(false);firstSave(false);allowGuardian(false);revoke(false)
   modal.current?.showModal()
   if(key){setAccount(undefined);login(key)}
   else lock(false)
 }
 function saveData(token:string,version:number,j:Journey){
   return request<Account>('/versions',token,{version,journey:payload(j)}).then(a=>{window.dispatchEvent(new Event('pulse:progress-changed'));return a})
 }
 function openVersion(version:number){
   if(!account)return
   run(async()=>{
     const j=await request<Journey>('/versions/'+version,key)
     onRestore(j.plan.portrait?.artSeed?j:{...j,legacyVisual:account.id});modal.current?.close()
   })
 }
 function saveMap(){
   if(!account||!journey)return
   run(async()=>{
     const a=await saveData(key,account.version,journey);set(a)
     info(account.share&&!a.share?'Карта сохранена без направления. Профиль скрыт.':
       a.version===account.version?'Эта версия уже сохранена.':'Сохранена версия '+a.version+'.')
   })
 }
 function shareProfile(){
   if(!account||account.share||!shareRole)return
   run(async()=>{
     // Never publish an earlier role if this tab contains a newer selection.
     const saved=journey&&chosen?await saveData(key,account.version,journey):account
     set(saved)
     if(!saved.selected)throw Error('Выбери направление и сохрани карту.')
     const shared=await request<Account>('/preferences',key,{share:true,version:saved.version})
     set(shared)
     info(test?'Ты в тестовом списке кандидатов.':'Ты в списке кандидатов.')
   })
 }
 function create(){
   run(async()=>{
     const r=await request<{token:string,state:Account}>('/create','',{consent:agree,minor:child,guardian:child&&(guardian||confirmGuardian)})
     start(r.token,r.state);firstSave(true);visible(false);if(child)onGuardian?.(true)
     if(journey)set(await saveData(r.token,0,journey))
     info(journey?'Карта сохранена. Скопируй ключ для входа.':'Сохрани ключ доступа для входа с другого устройства.')
   })
 }
 function update(route:string,data:unknown,text:string){
   run(async()=>{set(await request<Account>(route,key,data));info(text)})
 }
 function eventAction(id:string,action:'join'|'cancel'|'ticket',confirmed=false){
   run(async()=>{
     const r=await request<{state:Account,ticket?:Ticket}>('/events',key,{
       id,action,...(action==='join'&&confirmed?{document_confirmed:true}:{})
     })
     set(r.state);show(r.ticket)
     if(!r.ticket)info(action==='join'?'Заявка сохранена в Пульсе. Для участия открой страницу организатора.':'Заявка в Пульсе отменена.')
   })
 }
 function change(t:typeof tabs[number]){
   modal.current?.scrollTo({top:0,behavior:'instant'})
   content.current?.scrollTo({top:0,behavior:'instant'})
   showOlder(false)
   go(t);setOffset(0);show(undefined);visible(false);confirmDelete(false);warn('');info('')
 }
 function copy(text:string){
   run(async()=>{try{await navigator.clipboard.writeText(text);info('Скопировано.')}catch{throw Error('Выдели и скопируй код вручную.')}})
 }
 const access=<div className="cbKey">
   <small>Ключ открывает весь кабинет. Никому его не передавай.</small>
   <div className="cbLine"><input aria-label="Ключ кабинета" autoComplete="off" readOnly value={reveal?key:'••••••••••••'} type={reveal?'text':'password'} onFocus={e=>e.currentTarget.select()}/>
    <button className="cbAction" type="button" onClick={()=>copy(key)}><Copy size={16}/>Копировать</button></div>
   <button className="cbLink" onClick={()=>visible(!reveal)}>{reveal?'Скрыть':'Показать'} ключ</button>
 </div>
 return <>
  <button type="button" className="minor cbOpen" onClick={open} data-testid="cabinet-open"
    aria-label="Мой кабинет" aria-describedby={noticeId} title={pending?'Мой кабинет · Есть новые сообщения':'Мой кабинет'}>
    <UserRound size={17}/>Мой кабинет
    {pending>0&&<span className="cbInviteDot" data-testid="cabinet-pending" aria-hidden="true"/>}
  </button>
  <span id={noticeId} className="cbInviteHint" aria-live="polite">{pending>0?'Новых сообщений — '+pending:''}</span>
  <dialog ref={modal} className="cbModal" aria-label="Мой кабинет" onClose={()=>{if(modal.current?.open)return;visible(false);joinRoom(undefined);show(undefined);type('');approve(false);setAccount(undefined);window.dispatchEvent(new Event('pulse:cabinet-closed'))}}>
   <div className="cbScope cbStudent" aria-busy={busy}>
    <div className="cbLine cbHeading"><h2>Мой кабинет</h2><button className="iconBtn" type="button" aria-label="Закрыть кабинет" onClick={()=>modal.current?.close()}><X/></button></div>
    <div className="cbContent" ref={content}>
    {locked?<div className="cbGroup">
      <h3>Кабинет приостановлен</h3>
      <p>Профиль скрыт. Чтобы снова открыть карту, нужно согласие законного представителя.</p>
      <label className="cbConsent"><input type="checkbox" checked={confirmGuardian} onChange={e=>allowGuardian(e.target.checked)}/>Я законный представитель и разрешаю хранение карты в этом кабинете.</label>
      <button className="cbAction" disabled={busy||!confirmGuardian} onClick={()=>run(async()=>{start(key,await request<Account>('/guardian',key,{agree:true}));onGuardian?.(true)})}>Возобновить доступ</button>
      <button className="cbLink" disabled={busy} onClick={exit}>Выйти</button>
      <button className="cbDanger" disabled={busy} onClick={()=>confirmDelete(!confirm)}>{confirm?'Отмена':'Удалить кабинет'}</button>
      {confirm&&<button className="cbDanger" disabled={busy} onClick={()=>run(async()=>{await request('/me',key,undefined,'DELETE');exit();info('Кабинет удалён.')})}>Удалить все сохранения навсегда</button>}
    </div>:!account?<div className="cbGroup">
      <p>{attendance?'Войди в кабинет с записью на мероприятие. Затем подтверди посещение.':'Введи личный ключ, чтобы открыть карту.'}</p>
      <form className="cbLine" onSubmit={e=>{e.preventDefault();login(entry.trim())}}>
       <input aria-label="Ключ доступа" type="password" autoComplete="off" placeholder="Ключ доступа" value={entry} onChange={e=>type(e.target.value)}/>
       <button className="cbAction" disabled={!entry.trim()||busy}>Войти <ArrowRight size={16}/></button>
      </form>
       {journey&&<section className="cbBlock"><h3>Первое сохранение</h3>
        <small>{test?'Используй вымышленные данные. После сохранения разреши просмотр тестовому HR во вкладке «Доступ».':'После сохранения профиль останется скрытым. Открыть его работодателю можно во вкладке «Доступ».'}</small>
       <label className="cbConsent"><input type="checkbox" checked={agree} onChange={e=>approve(e.target.checked)}/>{consent}</label>
       {child&&!guardian&&<label className="cbConsent"><input type="checkbox" checked={confirmGuardian} onChange={e=>allowGuardian(e.target.checked)}/>Я законный представитель и разрешаю хранение карты в этом кабинете. Профиль скрыт от работодателя.</label>}
       <button type="button" className="cbAction" onClick={create} disabled={!agree||busy||(child&&!guardian&&!confirmGuardian)}><Save size={17}/>Создать кабинет и сохранить</button>
      </section>}
    </div>:<>
     <div className="cbTabs" role="group" aria-label="Разделы кабинета">{tabs.map(t=><button type="button" key={t} aria-pressed={tab===t} disabled={busy} onClick={()=>change(t)}>{t}{t==='Входящие'&&pending>0?' •':''}</button>)}</div>
     <div className="cbLine"><small>Профиль {account.id.slice(0,6)} · {current?.role||'Без сохранений'}</small>
      <button className="cbLink" disabled={busy} onClick={()=>{show(undefined);login(key)}}><RefreshCw size={14}/>Обновить</button>
     </div>
     {tab==='Карта'&&<div className="cbGroup">
       <button type="button" className="cbVisibility" data-testid="profile-visibility" disabled={busy} onClick={()=>change('Доступ')}>
        <span><small>{visibility}</small>Настроить доступ</span><ArrowRight size={17} aria-hidden="true"/>
       </button>
       {created&&access}
       {nudge&&account.pilot&&account.notify&&account.version===nudge.version&&<section className="cbBlock">
         <h3>Продолжить с этого шага?</h3>
         <a className="cbAction" target="_blank" rel="noopener noreferrer" href={nudge.url}>{nudge.title} ↗</a>
         {nudge.adaptive&&<button type="button" className="cbLink" onClick={()=>{info('Открой версию карты и выбери «Ещё» → «Настроить темп».');remind(undefined)}}>Хочу изменить темп</button>}
         <button type="button" className="cbLink" onClick={()=>remind(undefined)}>Пока пропустить</button>
       </section>}
       {journey&&<>
         {account.share&&<small>{chosen?'После сохранения работодатель увидит обновлённый профиль.':'Если сохранить сравнение без направления, профиль скроется.'}</small>}
         <div className="cbLine"><button className="cbAction" disabled={busy} onClick={saveMap}><Save size={17}/>Сохранить текущую карту</button></div>
       </>}
       <SavedChats token={key} journey={journey} accountVersion={account.version} onOpen={j=>{modal.current?.close();onRestore(j)}}/>
       {account.versions.length>0?<div className="cbGroup"><h3><FolderClock/>Версии карты</h3>
       {account.versions.slice(0,older?undefined:3).map(v=><div key={v.version} className="cbLine cbRow">
          <div><strong>{v.role}</strong><small>№ {v.version} · {date(v.when)}{v.total?' · '+v.done+' из '+v.total+' шагов':''}</small></div>
          <button className="cbLink" disabled={busy} onClick={()=>openVersion(v.version)}>Открыть <ArrowRight size={15}/></button>
       </div>)}
       {account.versions.length>3&&<button type="button" className="cbLink" aria-expanded={older} onClick={()=>showOlder(!older)}>{older?'Скрыть прежние версии':'Все версии · '+account.versions.length}</button>}
       </div>:<p>Архив пока пуст.</p>}
       
     </div>}
     {tab==='Портфолио'&&<div className="cbGroup">
       <Portfolio token={key}/>
       <details className="cbFold"><summary>Личный учебный проект<ChevronDown size={16}/></summary><Project token={key}/></details>
     </div>}
     {tab==='События'&&<div className="cbGroup">
       {!ticket&&<RoomEntry token={key} initial={attendance} refresh={async()=>{
         const result=await request<Account|{locked:true}>('/me',key)
         if('locked' in result){lock(true);set();return}
         set(result)
       }}/>}
       {ticket?<section className="cbGroup">
         <button className="cbLink" onClick={()=>show(undefined)}><ChevronLeft size={16}/>Все события</button>
         <h3>Одноразовый пропуск</h3>{displayQR(ticket)}
         <p>Покажи организатору код для отметки в Пульсе. Действует 5 минут.</p>
         <div className="cbLine"><code>{ticket.code}</code><button className="cbLink" onClick={()=>copy(ticket.code)}>Скопировать</button></div>
       </section>:<>
         <h3><CalendarDays/>Участие</h3>
         <p>Здесь хранится запись в Пульсе. Регистрация у организатора — по ссылке события.</p>
         {account.event&&!account.events.some(e=>e.id===account.event?.id&&e.status!=='cancelled')&&
           <EventJoin event={account.event} busy={busy} key={JSON.stringify([account.id,account.version,account.event])}
            join={confirmed=>eventAction(account.event!.id,'join',confirmed)}/>}
         {account.events.map(e=><section className="cbBlock" key={e.id}>
           <a target="_blank" rel="noopener noreferrer" href={e.url}>{e.title} ↗</a><small>{e.label} · {status[e.status]}</small>
           {e.status==='joined'&&<div className="cbLine">
             <button className="cbAction" disabled={busy} onClick={()=>eventAction(e.id,'ticket')}><QrCode size={18}/>Пропуск</button>
             <button className="cbLink" disabled={busy} onClick={()=>eventAction(e.id,'cancel')}>Отменить запись</button></div>}
         </section>)}
         {!account.event&&<small>Сохрани направление с предстоящим событием, чтобы подать заявку.</small>}
       </>}
     </div>}
     {tab==='Заявки'&&<div className="cbGroup">
       <h3>Курсы и работа</h3>
       <p>Заявку увидит организатор Пульса.</p>
       {account.applications.map(a=><section className="cbBlock" key={a.submission}>
         <a href={a.url} target="_blank" rel="noopener noreferrer">{a.title} ↗</a>
         <small>{kind[a.kind]} · {status[a.status]} · {date(a.when)}</small>
         {['pending','accepted'].includes(a.status)&&<button disabled={busy} className="cbLink" onClick={()=>update('/applications',{id:a.id,action:'cancel'},'Заявка в Пульсе отменена.')}>Отозвать заявку</button>}
       </section>)}
       {!account.offers.length&&<small>Открытых предложений партнёра для выбранного направления пока нет.</small>}
       {!account.share&&account.offers.length>0&&<button className="cbLink" onClick={()=>change('Доступ')}>Для подачи заявки разреши просмотр профиля работодателем →</button>}
       {account.offers.filter(o=>!account.applications.some(a=>a.id===o.id&&a.status!=='cancelled')).map(o=>
        <section className="cbBlock" key={o.id}><small>{kind[o.kind]} · до {deadline(o.deadline)} включительно</small>
        <a href={o.url} target="_blank" rel="noopener noreferrer">{o.title} ↗</a>
        {o.reason&&<small className="cbKey">{o.reason}</small>}
        {o.description.length<=120?<p>{o.description}</p>:<details className="cbFold"><summary>Описание<ChevronDown size={16}/></summary><p>{o.description}</p></details>}
        <button className="cbAction" disabled={busy||!account.share} onClick={()=>update('/applications',{id:o.id,action:'apply'},'Заявка доступна организатору в Пульсе.')}>Подать заявку в Пульсе</button>
        </section>)}
     </div>}
     {tab==='Входящие'&&<div className="cbGroup">
       <details className="cbFold" open={newsExpanded||account.news?.some(n=>n.unread)||undefined}
         onToggle={e=>expandNews(e.currentTarget.open)}>
         <summary><Bell size={17}/>Подписки{account.news?.some(n=>n.unread)?' · Есть новое':''}<ChevronDown size={16}/></summary>
         <Suspense fallback={<p role="status">Загружаем…</p>}><SubscriptionList token={key} restricted={account.minor}/></Suspense>
       </details>
       <h3><BriefcaseBusiness/>Приглашения</h3>
       {account.invites.length===0&&<small>{account.share?'Приглашений пока нет.':'Чтобы получать приглашения, открой профиль работодателю во вкладке «Доступ».'}</small>}
       {account.invites.slice(offset,offset+pageSize).map(i=><section key={i.id} className="cbBlock" data-testid="cabinet-invite">
         <strong>{i.topic}</strong>
         {i.title&&<a href={i.url} target="_blank" rel="noopener noreferrer">{i.title} ↗</a>}
         {i.status==='pending'?<div className="cbLine">
          <button className="cbAction" disabled={busy} onClick={()=>update('/reply',{id:i.id,answer:'accepted'},'Приглашение принято.')}>Принять</button>
          <button className="cbLink" disabled={busy} onClick={()=>update('/reply',{id:i.id,answer:'declined'},'Приглашение отклонено.')}>Отклонить</button>
         </div>:<p>{status[i.status]}</p>}
         {i.status==='accepted'&&account.share&&!test&&<div className="cbGroup">
           {i.demo_contact?<><small>Работодателю виден только демо-адрес {i.demo_contact}</small>
            <button type="button" className="cbLink" disabled={busy} onClick={()=>update('/contact',{id:i.id,consent:false},'Демо-контакт скрыт.')}>Скрыть контакт</button></>:
           <><small>Демо Сбер ID. Работодатель получит вымышленный адрес только для этого приглашения.</small>
            {!linked?<button type="button" className="cbAction" onClick={()=>{connect(true);onSber?.(true)}}>Подключить Сбер ID · Демо</button>:
             <button type="button" className="cbAction" disabled={busy} onClick={()=>update('/contact',{id:i.id,consent:true,sber_demo:true},'Демо-контакт открыт.')}>Разрешить показ демо-контакта</button>}</>}
         </div>}
       </section>)}
       {account.invites.length>pageSize&&<div className="cbLine">
         {offset>0&&<button className="cbLink" disabled={busy} onClick={()=>setOffset(offset-pageSize)}>Назад</button>}
         <small aria-live="polite">{offset+1}–{Math.min(offset+pageSize,account.invites.length)} из {account.invites.length}</small>
         {offset+pageSize<account.invites.length&&<button className="cbLink" disabled={busy} onClick={()=>setOffset(offset+pageSize)}>Показать ещё</button>}
       </div>}
       <details className="cbFold"><summary><Bell size={17}/>Напоминания{account.notes.length?' · '+account.notes.length:''}<ChevronDown size={16}/></summary><div className="cbGroup">
        <p>При обновлении кабинета напомним о событиях и материалах. Отключение очистит подписки.</p>
        <button className="cbLink" disabled={busy} onClick={()=>update('/preferences',{notify:!account.notify},account.notify?'Уведомления отключены.':'Уведомления включены.')}>{account.notify?'Отключить':'Разрешить уведомления'}</button>
        {account.notify&&[...new Set([...account.gaps,...account.follow])].map(name=>{
          const enabled=account.follow.includes(name)
          return <div key={name} className="cbLine"><strong>{name}</strong><button className="cbLink" disabled={busy}
           onClick={()=>update('/follow',{name,enabled:!enabled},enabled?'Подписка отменена.':'Проверим наличие материала при следующем обновлении.')}>
           {enabled?'Отписаться':'Сообщить, когда появится'}</button></div>
        })}
        {account.notes.map(n=><div key={n.id} className="cbRow">
         {n.url?<a href={n.url} target="_blank" rel="noopener noreferrer">{n.text} ↗</a>:<p>{n.text}</p>}<small>{date(n.when)}</small>
        </div>)}
       </div></details>
     </div>}
     {tab==='Доступ'&&<div className="cbGroup">
       <section className="cbGroup cbSharePanel" aria-label="Видимость для HR" data-testid="hr-access">
        <h3>{visibility}</h3>
        {account.share?<>
          {journey&&chosen&&<button className="cbLink" disabled={busy} onClick={saveMap}>{account.selected===chosen.id?'Обновить прогресс':`Сменить направление на «${chosen.title}»`}</button>}
          <button className="cbAction" disabled={busy} onClick={()=>update('/preferences',{share:false},'Профиль скрыт.')}>Скрыть профиль и закрыть приглашения</button>
        </>:shareRole?<><p>{chosen?'Сохраним карту':'Откроем сохранённую карту'} «{shareRole}». {test?'Тестовый HR':'Работодатель'} увидит роль, навыки, интересы, формат работы, прогресс, посещения и заявки. Имя и ответы скрыты.</p>
          <button className="cbAction" data-testid="share-profile" disabled={busy} onClick={shareProfile}>Разрешить просмотр и приглашения</button>
        </>:<><p>Чтобы попасть в список кандидатов, сначала выбери направление.</p>
          <button className="cbAction" disabled={busy} onClick={()=>!journey&&current?openVersion(current.version):modal.current?.close()}>{journey||current?'К выбору направления':'Вернуться на платформу'}</button>
        </>}
        <label className="cbGroup">Желаемый формат работы<select disabled={busy} value={account.work_format} onChange={e=>update('/preferences',{work_format:e.target.value},'Формат работы сохранён.')}>
          <option value="">Не указывать</option><option>Удалённо</option><option>Гибрид</option><option>В офисе</option>
        </select></label>
       </section>
       {account.pilot_available&&<details className="cbFold"><summary>Исследование напоминаний <ChevronDown size={16}/></summary><div className="cbGroup">
         <p>30 дней сравниваем три случайные группы. В первой нет подсказок, во второй после недели без шагов предложим материал, в третьей ещё подскажем, как сменить темп.</p>
         <p>С твоего согласия учтём открытие кабинета и действия по карте. Организатор увидит только итоги групп. Выход удаляет твои отметки исследования.</p>
         {!account.notify&&<small>Подсказки появятся только при включённых напоминаниях во «Входящих».</small>}
         <button type="button" className="cbAction" disabled={busy} onClick={()=>update('/preferences',{pilot_consent:!account.pilot},account.pilot?'Участие отменено.':'Участие подтверждено.')}>{account.pilot?'Выйти из исследования':'Согласен участвовать'}</button>
       </div></details>}
       {account.minor&&<section className="cbBlock">
         <h3>Согласие представителя</h3>
         <small>При отзыве профиль скроется, кабинет приостановится, пропуска и подписки отключатся.</small>
         <button className="cbLink" disabled={busy} onClick={()=>revoke(!removeGuardian)}>{removeGuardian?'Отмена':'Отозвать согласие'}</button>
         {removeGuardian&&<button className="cbDanger" disabled={busy} onClick={()=>run(async()=>{
           await request('/guardian',key,{agree:false});set(undefined);lock(true);revoke(false);allowGuardian(false);connect(false);onGuardian?.(false)
         })}>Подтверждаю отзыв согласия</button>}
       </section>}
       <details className="cbFold" onToggle={e=>{if(!e.currentTarget.open)visible(false)}}><summary>Вход на другом устройстве<ChevronDown size={16}/></summary>{access}</details>
       <section className="cbBlock"><div className="cbLine">
         <button className="cbLink" disabled={busy} onClick={exit}><LogOut size={15}/>Выйти</button>
         <button className="cbDanger" disabled={busy} onClick={()=>confirmDelete(!confirm)}>{confirm?'Отмена':'Удалить кабинет'}</button>
       </div>
       {confirm&&<><p>Все серверные версии, записи и приглашения будут удалены без восстановления. Открытая карта останется на устройстве.</p>
         <button className="cbDanger" disabled={busy} onClick={()=>run(async()=>{
           await request('/me',key,undefined,'DELETE');exit();info('Кабинет удалён.')
         })}>Подтверждаю удаление</button></>}</section>
     </div>}
    </>}
    </div>
    {feedback}
   </div>
  </dialog>
 </>
}

