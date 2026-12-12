import {useEffect,useState} from 'react'
import {ArrowUpRight,CalendarPlus,Eye,ChevronDown} from 'lucide-react'
import {calendarLinks,StaleCalendarError,type CalendarLinks,type Plan} from './api'

type Props={
 plan:Plan,trackId:string,done:string[],busy:string,
 file:(kind:'preview'|'next.ics')=>Promise<boolean>,refresh:()=>void
}
const providers=[
 ['outlook','Outlook.com','Личный аккаунт Microsoft'],
 ['office','Microsoft 365','Рабочий или учебный Outlook'],
 ['google','Google Календарь','Аккаунт Google']
] as const

export default function CalendarActions({plan,trackId,done,busy,file,refresh}:Props){
 const [links,setLinks]=useState<CalendarLinks>()
 const [error,setError]=useState<'stale'|'unavailable'>()
 const [retry,setRetry]=useState(0)
 const [downloaded,setDownloaded]=useState(false)
 useEffect(()=>{
   // Only the Pulse API is contacted here. The selected provider opens on user action.
   const controller=new AbortController()
   const timer=setTimeout(()=>controller.abort(),10000)
   let active=true
   setError(undefined)
   calendarLinks(plan,trackId,done,controller.signal)
     .then(data=>{if(active)setLinks(data)})
     .catch(e=>{if(active)setError(e instanceof StaleCalendarError?'stale':'unavailable')})
     .finally(()=>clearTimeout(timer))
   return ()=>{active=false;clearTimeout(timer);controller.abort()}
 },[plan,trackId,done,retry])
 const available=providers.filter(([id])=>links?.[id])
 return <>
  <div className="calendarActions">
   <button data-testid="ics" className="send" disabled={!!busy} onClick={async()=>setDownloaded(await file('next.ics'))}>
    <CalendarPlus size={18}/>{busy==='next.ics'?'Сохраняем…':'Скачать .ics'}
   </button>
   <button data-testid="preview-ics" className="link" disabled={!!busy} onClick={()=>file('preview')}>
    <Eye size={17}/>{busy==='preview'?'Открываем…':'Предпросмотр'}
   </button>
  </div>
  {downloaded&&<p className="calendarHint" role="status" data-testid="ics-help">
    Открой pulse-next.ics из загрузок в приложении календаря и сохрани событие. Если Windows просит выбрать приложение, открой Outlook в браузере и выбери «Добавить календарь» → «Загрузить из файла».
  </p>}
  {error?<p role="alert" className="calendarHint">
    {error==='stale'?<>Карта или расписание изменились. <button className="link" onClick={refresh}>Обновить подбор</button></>:
     <>Ссылки на календари пока недоступны. <button className="link" onClick={()=>setRetry(i=>i+1)}>Повторить</button></>}</p>:
   !links?<p className="calendarHint" role="status">Готовим ссылки на календари…</p>:
   available.length>0?<details className="calendarWeb"><summary>Google и Outlook <ChevronDown size={16}/></summary>
     
     <div role="group" aria-label="Открыть в календаре">
       {available.map(([id,label,hint])=><a key={id} href={links[id]} data-testid={'calendar-'+id}
         target="_blank" rel="noopener noreferrer" title={hint}>{label}<ArrowUpRight size={14}/></a>)}
     </div>
   </details>:<p className="calendarHint">Чтобы перенести все ссылки, импортируй файл .ics в свой календарь.</p>}
 </>
}
