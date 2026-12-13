import {useEffect,useState} from 'react'
import {ChevronDown,Download,FileText,FolderOpen,LockKeyhole,Paperclip,Plus} from 'lucide-react'
import {request,useAction} from './Cabinet'
import {demoHeaders} from './demoStudent'
import type {Dialogue,Journey} from './api'
import './Portfolio.css'

const kinds=['Проект','Диплом','Сертификат','Хакатон','Олимпиада','Стажировка','Конференция','Курс']
const today=()=>new Date(Date.now()+5*3600e3).toISOString().slice(0,10)
const empty=()=>({title:'',kind:kinds[0],summary:'',url:'',skills:[] as string[],when:today(),revision:0})
export type Evidence=Omit<ReturnType<typeof empty>,'revision'>&{verified?:boolean}
type Entry=Evidence&{id:string,shared:boolean,revision:number,file?:{ext:string,size:number}}
type Draft=ReturnType<typeof empty>&{id?:string}
type State={items:Entry[],sharing:boolean,skills:string[],saved?:string}
const showDate=(v:string)=>new Date(v.slice(0,10)+'T12:00:00').toLocaleDateString('ru-RU',{year:'numeric',month:'short',day:'numeric'})

async function attachment(entry:Entry,token:string,file?:File){
 const res=await fetch('/api/v1/cabinet/portfolio/'+entry.id+'/file?revision='+entry.revision,{
  method:file?'POST':'GET',headers:{...demoHeaders(),Authorization:'Bearer '+token},body:file,
  cache:'no-store',redirect:'error',signal:AbortSignal.timeout(30000)
 })
 if(!res.ok)throw Error((await res.json().catch(()=>({}))).detail||'Файл недоступен.')
 return res
}
export function Work({item:e}:{item:Evidence}){
 return <div className="workSummary">
   <small>{e.kind} · {showDate(e.when)} · {e.verified?'Подтвердил партнёр':'Со слов студента'}</small>
   <strong>{e.title}</strong><p>{e.summary}</p>
   {!!e.skills.length&&<div className="workSkills">{e.skills.map(s=><span key={s}>{s}</span>)}</div>}
   {e.url&&<a href={e.url} target="_blank" rel="noopener noreferrer">Открыть проект ↗</a>}
 </div>
}
export function Portfolio({token}:{token:string}){
 const [state,set]=useState<State>()
 const [draft,edit]=useState<Draft>()
 const [file,select]=useState<File>()
 const [confirm,approve]=useState('')
 const [tag,filter]=useState('')
 const {busy,run,warn,info,feedback}=useAction()
 const refresh=()=>run(async()=>{set(await request<State>('/portfolio',token));approve('')})
 useEffect(()=>{refresh()},[token])
 function change(item:Entry,action:'share'|'hide'|'delete'|'remove_file'){
   run(async()=>{
    set(await request<State>('/portfolio/change',token,{id:item.id,revision:item.revision,action}))
    approve('');info(({share:'Запись видна работодателю.',hide:'Запись скрыта.',delete:'Запись удалена.',remove_file:'Вложение удалено.'})[action])
   })
 }
 function start(item?:Entry){
   if(!item)edit(empty())
   else{const {id,title,summary,kind,url,when,skills,revision}=item;edit({id,title,summary,kind,url,when,skills,revision})}
   filter('');select(undefined);approve('');warn('');info('')
 }
 function save(){
   if(!draft)return
   run(async()=>{
    if(file&&file.size>10*1024*1024)throw Error('Выбери файл до 10 МБ.')
    let data=await request<State>('/portfolio',token,draft)
    const saved=data.items.find(e=>e.id===data.saved)
    set(data);edit(undefined)
    if(saved&&file){
      try{data=await (await attachment(saved,token,file)).json();set(data)}
      catch(e){throw Error('Запись сохранена. Файл не добавлен. '+(e instanceof Error?e.message:'Повтори загрузку.'))}
    }
    select(undefined);info('Сохранено в портфолио. Запись видишь только ты.')
   })
 }
 const names=state?.skills.filter(x=>x.toLowerCase().includes(tag.toLowerCase())&&!draft?.skills.includes(x))??[]
 return <div className="cbGroup cbProject workList">
  <div className="cbLine"><h3><FolderOpen/>Портфолио</h3>
   {!draft&&state&&<button type="button" className="cbAction" data-testid="work-add" disabled={busy} onClick={()=>start()}><Plus size={16}/>Добавить</button>}</div>
  {feedback}
  {!state&&!busy&&<button className="cbLink" onClick={refresh}>Повторить</button>}
  {!state&&busy&&<p role="status">Открываю работы…</p>}
  {draft&&<form className="cbGroup" onSubmit={e=>{e.preventDefault();save()}}>
    <div className="workFields"><label>Тип<select value={draft.kind} onChange={e=>edit({...draft,kind:e.target.value})}>{kinds.map(k=><option key={k}>{k}</option>)}</select></label>
    <label>Когда завершил<input type="date" min="1950-01-01" max={today()} value={draft.when} required onChange={e=>edit({...draft,when:e.target.value})}/></label></div>
    <label>Название<input required minLength={3} maxLength={100} data-testid="work-title" value={draft.title} placeholder="Аналитика регистраций" onChange={e=>edit({...draft,title:e.target.value})}/></label>
    <label>Твой вклад<textarea data-testid="work-summary" required minLength={5} maxLength={500} placeholder="Собрал данные в SQL и нашёл причину пропусков" value={draft.summary} onChange={e=>edit({...draft,summary:e.target.value})}/></label>
    <label>Навыки<input placeholder="Например, SQL" autoComplete="off" disabled={draft.skills.length>=8} value={tag} onChange={e=>filter(e.target.value.slice(0,50))}/></label>
    <div className="workSkills">
     {draft.skills.map(s=><button type="button" key={s} aria-label={'Убрать '+s} aria-pressed="true" onClick={()=>edit({...draft,skills:draft.skills.filter(v=>v!==s)})}>{s} ×</button>)}
     {draft.skills.length<8&&names.filter(s=>tag||draft.summary.toLocaleLowerCase().includes(s.toLocaleLowerCase())).slice(0,6).map(s=>
       <button type="button" key={s} onClick={()=>{edit({...draft,skills:[...draft.skills,s]});filter('')}}>+ {s}</button>)}
     {tag&&!names.length&&<small>Выбери другое название навыка.</small>}
    </div>
    <details className="cbFold"><summary><Paperclip size={16}/>Ссылка и файл<ChevronDown size={16}/></summary>
     <div className="cbGroup">
       <label>Ссылка на проект<input type="url" maxLength={240} placeholder="https://github.com/команда/проект" value={draft.url} onChange={e=>edit({...draft,url:e.target.value})}/></label>
       <label>Личное вложение · до 10 МБ<input type="file" accept=".pdf,.png,.jpeg,.jpg" data-testid="work-file" onChange={e=>select(e.currentTarget.files?.[0])}/></label>
       <small>PDF, PNG или JPEG. Файл доступен только тебе. Для замены выбери новый.</small>
     </div>
    </details>
    <small>Не добавляй документы, контакты и личные данные. После правки запись снова станет личной.</small>
    <div className="cbLine"><button className="cbAction" data-testid="work-save" disabled={busy}>Сохранить в портфолио</button>
     <button type="button" className="cbLink" disabled={busy} onClick={()=>{edit(undefined);select(undefined);warn('')}}>Отмена</button></div>
  </form>}
  {!draft&&state&&<>
   {!state.items.length&&<small>Добавь проект, диплом или стажировку. Можно будет показать выбранные работы работодателю.</small>}
   {state.items.map(e=><article key={e.id} className="cbBlock" data-testid="work-entry">
     <Work item={e}/>
     <small>{e.shared?'Видно работодателю':'Только для тебя'}</small>
     {e.file&&<div className="workActions">
       <button className="cbLink" disabled={busy} onClick={()=>run(async()=>{
         const blob=await (await attachment(e,token)).blob()
         const link=document.createElement('a');link.download='pulse-'+e.id+'.'+e.file!.ext;link.href=URL.createObjectURL(blob)
         link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000)
       })}><Download size={15}/>Мой файл · {Math.ceil(e.file.size/1024)} КБ</button>
       <button className="cbLink" disabled={busy} onClick={()=>approve('file'+e.id)}>Убрать файл</button>
     </div>}
     {confirm==='share'+e.id?<div className="cbKey">
      <small>Работодатель увидит эту запись и ссылку на проект. Ссылка может раскрыть имя автора. Файл останется личным.</small>
      <div className="workActions"><button className="cbAction" disabled={busy} onClick={()=>change(e,'share')}>Разрешить показ</button><button className="cbLink" onClick={()=>approve('')}>Отмена</button></div>
     </div>:confirm==='delete'+e.id||confirm==='file'+e.id?<div className="workActions">
      <button className="cbDanger" disabled={busy} onClick={()=>change(e,confirm==='file'+e.id?'remove_file':'delete')}>{confirm==='file'+e.id?'Удалить файл?':'Удалить запись вместе с файлом?'}</button>
      <button className="cbLink" onClick={()=>approve('')}>Отмена</button>
     </div>:<div className="workActions">
      {state.sharing&&(e.shared?<button className="cbLink" disabled={busy} onClick={()=>change(e,'hide')}>Скрыть от HR</button>:<button className="cbAction" disabled={busy} onClick={()=>approve('share'+e.id)}>Показать HR</button>)}
      {!e.verified&&<button className="cbLink" disabled={busy} onClick={()=>start(e)}>Изменить</button>}
      <button className="cbDanger" disabled={busy} onClick={()=>approve('delete'+e.id)}>Удалить</button>
     </div>}
   </article>)}
   {!state.sharing&&!!state.items.length&&<small>Чтобы показать работу HR, открой профиль в разделе «Доступ», затем выбери запись здесь.</small>}
  </>}
 </div>
}

type Saved={id:string,title:string,when:string,version:number,signature:string,track:string}
type ArchiveProps={token:string,journey?:Journey,accountVersion:number,onOpen:(j:Journey)=>void}
export function SavedChats({token,journey,accountVersion,onOpen}:ArchiveProps){
 const [history,set]=useState<Saved[]>([])
 const [allowed,consent]=useState(false)
 const {busy,run,info,feedback}=useAction()
 const load=()=>request<Saved[]>('/conversations',token)
 useEffect(()=>{void run(async()=>set(await load()))},[token,accountVersion])
 const track=journey?.selected
 const lines=track?journey?.history?.[track]:undefined
 const save=()=>run(async()=>{
   if(!allowed||!lines||!journey||!track)return
   const state=await request<Journey>('/versions/'+accountVersion,token)
   if(state.plan.signature!==journey?.plan.signature)throw Error('Сначала сохрани текущую карту.')
   await request('/conversations',token,{version:accountVersion,track,consent:true,messages:lines.map(({role,text,engine,fallback})=>({role,text,engine,fallback}))})
   set(await load());consent(false);info('Диалог сохранён. История доступна по ключу кабинета.')
 })
 const restore=(saved:Saved)=>run(async()=>{
    const [j,reply]=await Promise.all([request<Journey>('/versions/'+saved.version,token),request<{messages:Dialogue[]}>('/conversations/'+saved.id,token)])
    onOpen({...j,selected:saved.track,history:{[saved.track]:reply.messages},openChat:true})
 })
 return <details className="cbFold" data-testid="chat-archive">
  <summary><FileText size={17}/>Мои диалоги · {history.length}<ChevronDown size={16}/></summary>
  <div className="cbGroup">
    {feedback}
    {lines?.length&&accountVersion?<><label className="cbConsent"><input type="checkbox" checked={allowed} onChange={e=>consent(e.target.checked)}/>Сохранить последние {lines.length} сообщений в кабинете. Доступны только по моему ключу до удаления беседы или версии карты.</label>
      <button type="button" className="cbAction" disabled={!allowed||busy} onClick={save}>Сохранить диалог</button>
    </>:<small>После разговора с наставником здесь можно сохранить переписку для другого устройства.</small>}
    {history.map(x=><div key={x.id} className="cbBlock"><strong>{x.title}</strong><small>Карта № {x.version} · {showDate(x.when)}</small>
      <div className="workActions">
        <button className="cbLink" disabled={busy} onClick={()=>restore(x)}>Продолжить беседу</button>
        <button className="cbDanger" disabled={busy} onClick={()=>run(async()=>{set(await request<Saved[]>('/conversations/'+x.id,token,undefined,'DELETE'));info('Беседа удалена из кабинета.')})}>Удалить диалог</button>
      </div>
    </div>)}
    <small><LockKeyhole size={13}/> HR не видит переписку. Хранятся до 12 бесед.</small>
  </div>
 </details>
}
