import {createRoot} from 'react-dom/client'
import {ArrowLeft,Download,FolderOpen} from 'lucide-react'
import {useState,useRef} from 'react'
import '@fontsource-variable/onest'
import './styles.css'
import CalendarView from './CalendarView'

function CalendarPage(){
 const [file,setFile]=useState<File>()
 const [error,setError]=useState('')
 const picker=useRef<HTMLInputElement>(null)
 return <div className="calendarPage">
   <nav><a href="/demo.html"><ArrowLeft size={17}/> Все задания</a>
     <div className="calendarTools">
       {file?<button onClick={()=>{setFile(undefined);setError('')}}>Вернуть пример</button>:<a href="/demo/pulse-next.ics" download><Download size={18}/>Скачать пример</a>}
       <input ref={picker} type="file" accept=".ics,text/calendar" hidden data-testid="choose-file" onChange={e=>{
          const chosen=e.target.files?.[0]
          e.target.value=''
          if(!chosen)return
          if(!chosen.name.toLowerCase().endsWith('.ics')||chosen.size>256*1024){setError('Выбери файл .ics из Пульса размером до 256 КБ.');return}
          setError('')
          setFile(chosen)
       }}/>
       <button className="send" onClick={()=>picker.current?.click()}><FolderOpen size={18}/>Открыть свой .ics</button>
     </div>
   </nav>
   <div className="calendarTitle"><img src="/mark.svg" height="38" alt=""/><h1>Календарь</h1></div>
   <p className="calendarHint">{file?file.name:'Пример из карты развития'} · Файл открыт в режиме просмотра</p>
   {error&&<p role="alert">{error}</p>}
   <CalendarView file={file} key={file?file.name+file.lastModified:'demo'}/>
 </div>
}
createRoot(document.getElementById('root')!).render(<CalendarPage/>)
