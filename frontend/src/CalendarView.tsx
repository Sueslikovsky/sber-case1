import {useEffect,useRef,useState} from 'react'
import {ArrowUpRight} from 'lucide-react'
import {Calendar} from '@fullcalendar/core'
import ru from '@fullcalendar/core/locales/ru'
import month from '@fullcalendar/daygrid'
import ical from '@fullcalendar/icalendar'
import './CalendarView.css'

type EventInfo = {title:string,dates:string,url:string,lines:string[]}
function span(start:Date,end:Date){
  // The ICS end of an all-day event is exclusive.
  const day=new Date(end)
  day.setDate(day.getDate()-1)
  const date=new Intl.DateTimeFormat('ru-RU',{year:'numeric',month:'long',day:'numeric'})
  return date.formatRange(start,day)
}
function safeLink(raw:string){
  try{
    const url=new URL(raw)
    if(url.protocol==='https:' || (url.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(url.hostname)))return url.href
  }catch{ /* Ignore malformed links. */ }
}
export default function CalendarView({file}:{file?:Blob}){
 const root=useRef<HTMLDivElement>(null)
 const [info,show]=useState<EventInfo>()
 const [error,setError]=useState(false)
 useEffect(()=>{
  let active=true
  let calendar:Calendar|undefined
  let fileUrl:string|undefined
  async function load(){
   const data:Blob=file??await fetch('/demo/pulse-next.ics',{cache:'no-store'}).then<Blob>(r=>{if(!r.ok)throw Error();return r.blob()})
   const raw=(await data.text()).replace(/\r?\n[ \t]/g,'')
   const start=/^DTSTART;VALUE=DATE:(\d{4})(\d{2})(\d{2})\r?$/m.exec(raw)
   if(!active)return
   // The viewer is for a single all-day Pulse export, with no recurrence expansion.
   if(!root.current||!start||!/^PRODID:-\/\/Pulse Student\//m.test(raw)||
      raw.match(/^BEGIN:VEVENT\r?$/gmi)?.length!==1||/^(RRULE|RDATE|EXRULE|EXDATE|ATTACH|BEGIN:VALARM)/im.test(raw))throw Error()
   fileUrl=URL.createObjectURL(data)
   calendar=new Calendar(root.current,{
    plugins:[month,ical],locale:ru,initialView:'dayGridMonth',
    initialDate:start.slice(1).join('-'),fixedWeekCount:false,firstDay:1,
    height:'auto',windowResizeDelay:0,headerToolbar:{left:'title',right:'prev,next'},
    events:{url:fileUrl,format:'ics'},
    eventSourceFailure:()=>{if(active)setError(true)},
    eventSourceSuccess:events=>{
     const entry=events[0]
     if(active&&entry?.start&&entry.end&&typeof entry.start==='string'&&typeof entry.end==='string'){
       const lines=String(entry.extendedProps?.description??'').split('\n').filter(Boolean)
       show({title:entry.title||'',url:safeLink(entry.url||'')||'',lines,
        dates:span(new Date(entry.start+'T00:00:00'),new Date(entry.end+'T00:00:00'))})
     }else if(active&&!entry&&calendar?.getDate().getFullYear()===Number(start[1])&&calendar?.getDate().getMonth()===Number(start[2])-1)setError(true)
     return events
    },
    eventDataTransform:e=>({...e,url:safeLink(e.url||'')}),
    eventDidMount:arg=>{
      arg.el.title=arg.event.title
      arg.el.setAttribute('aria-label',arg.event.title)
    },
    eventClick:arg=>{arg.jsEvent.preventDefault();root.current?.parentElement?.querySelector('aside')?.focus()},
    dayHeaderFormat:{weekday:'short'}
   })
   calendar.render()
  }
  load().catch(()=>{if(active)setError(true)})
  return ()=>{active=false;calendar?.destroy();if(fileUrl)URL.revokeObjectURL(fileUrl)}
 },[file])
 return <div className="icsViewer">
    <div className="month" ref={root}/>
    {error?<p role="alert">Выбери файл .ics, скачанный из карты развития Пульса.</p>:info?
    <aside tabIndex={-1} data-testid="event-read">
      <small>Весь день · {info.dates}</small>
      <h2>{info.title}</h2><p>{info.lines[0]}</p>
      {info.url&&<a href={info.url} target="_blank" rel="noopener noreferrer">Условия участия <ArrowUpRight size={16}/></a>}
      {info.lines[2]&&<h3>{info.lines[2]}</h3>}
      <ol>{info.lines.slice(3).map((text,index,lines)=> index%2===0&&
        <li key={index}>{/^\d+\.\s*\[x\]/.test(text)&&<span className="icsChecked">✓ Выполнено</span>}
          <a href={safeLink(lines[index+1])} target="_blank" rel="noopener noreferrer">{text.replace(/^\d+\.\s*(?:\[[x ]\]\s*)?/,'')}</a></li>)}</ol>
    </aside>:<p role="status">Читаем файл календаря…</p>}
    <div className="localCalendar">FullCalendar · Просмотр .ics без добавления в личный календарь</div>
  </div>
}
