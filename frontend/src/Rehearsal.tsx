import {useEffect,useRef,useState} from 'react'
import {ArrowRight,ArrowUp,Check,ChevronDown,RefreshCw,ArrowUpRight} from 'lucide-react'
import {planRequest,sensitive,type Journey,type Track} from './api'
import {Sheet} from './GalleryUI'
import Voice from './Voice'

type Feedback={found:string[],missing:string[],hint:string,engine:'gigachat'|'local'}
type Turn={topic:string,question:string,hint:string,position:number,total:number,feedback?:Feedback}
type Props={journey:Journey,track:Track,close:()=>void}
type Log={topic:string,feedback:Feedback}[]
function previous(key:string):Log{
 try{
   const stored=JSON.parse(sessionStorage.getItem(key)??'[]')
   if(Array.isArray(stored)&&stored.length<=6&&stored.every(r=>typeof r?.topic==='string'&&typeof r.feedback?.hint==='string'&&
      [r.feedback.found,r.feedback.missing].every(a=>Array.isArray(a)&&a.every(s=>typeof s==='string'))))return stored
 }catch{/* No personal text is saved */}
 return []
}
export default function Rehearsal({journey:j,track:t,close}:Props){
 const key='pulse.rehearsal.'+j.plan.signature+'.'+t.id
 const [log,setLog]=useState<Log>(()=>previous(key))
 const [turn,setTurn]=useState<Turn>()
 const [draft,setDraft]=useState('')
 const [error,warn]=useState('')
 const [busy,work]=useState(false)
 const [mic,dictate]=useState(false)
 const answer=useRef<HTMLTextAreaElement>(null)
 const body=useRef<HTMLDivElement>(null)
 const feedback=useRef<HTMLDivElement>(null)
 const active=useRef(0)
 const done=j.done[t.id]??[]
 const finish=log.length===6
 async function request(text?:string){
   const id=++active.current
   warn('');work(true)
   try{
      const data=await planRequest<Turn>('rehearse',j.plan,t.id,done,{position:log.length,answer:text})
      if(id===active.current)setTurn(data)
   }catch(e){if(id===active.current)warn(e instanceof Error&&e.name==='Error'?e.message:'Связь прервалась. Попробуй ещё раз.')}
   finally{if(id===active.current)work(false)}
 }
 useEffect(()=>{
   setTurn(undefined);setDraft('');warn('')
   if(!finish)void request()
   return ()=>{active.current++}
 },[log])
 useEffect(()=>{
   const list=body.current
   if(!list)return
   if(turn?.feedback&&feedback.current){
     // Keep the entire review in view when possible, otherwise start at the first hint.
     list.scrollTop+=feedback.current.getBoundingClientRect().top-list.getBoundingClientRect().top
   }else{
     list.scrollTop=0
     if(turn&&window.matchMedia('(pointer:fine)').matches)answer.current?.focus({preventScroll:true})
   }
 },[turn])
 function commit(rows:Log){
   try{if(rows.length)sessionStorage.setItem(key,JSON.stringify(rows));else sessionStorage.removeItem(key)}catch{/* optional */}
   setLog(rows)
 }
 const weak=log.filter(row=>row.feedback.missing.length)
 const complete=log.length-weak.length
 const resource=t.steps.find(step=>weak.some(w=>w.topic===step.skill))??t.steps.find(step=>!done.includes(step.id))??t.steps[0]
 const grade=turn?.feedback
 return <Sheet title={finish?'Разбор собеседования':'Пробное собеседование'} close={close}>
  <div className="tryInterview" data-testid="rehearsal" ref={body}>
   <div className="tryMeta"><span>{t.title}</span><b>{Math.min(6,log.length+1)} из 6</b></div>
   <div className="tryDots" aria-hidden>{Array.from({length:6},(_,i)=><i key={i} className={i<log.length||i===log.length&&grade?'finished':i===log.length?'here':''}/>)}</div>
   {finish?<div className="trySummary" data-testid="interview-summary">
      <h3>{complete===6?'Ты раскрыл все темы':complete?'Полных ответов — '+complete+' из 6':'Начни с одного примера'}</h3>
      <p>{weak.length?weak[0].feedback.hint:'Попробуй рассказать о проекте за минуту.'}</p>
      {resource&&<a href={resource.url} className="actionTile" target="_blank" rel="noopener noreferrer"><span><small>Потренируйся по карте</small>{resource.title}</span><ArrowUpRight size={18}/></a>}
      <details><summary>Все 6 ответов <ChevronDown size={16}/></summary>
       {log.map((r,i)=><div className="tryResult" key={i}><strong>{i+1}. {r.topic}</strong><p>{r.feedback.hint}</p></div>)}
      </details>
      <div className="tryActions"><button className="gPrimary" onClick={close}>К карте</button><button className="softAction" onClick={()=>commit([])}><RefreshCw size={15}/>Заново</button></div>
   </div>:turn&&<div key={turn.position}>
     <h3 data-testid="interview-question">{turn.question}</h3>
     {grade?<div ref={feedback} role="status" className="tryFeedback" data-testid="interview-feedback">
        {grade.found.length>0&&<div className="tryFound">{grade.found.map(s=><span key={s}><Check size={14}/>{s}</span>)}</div>}
        <p>{grade.hint}</p><small>{grade.engine==='gigachat'?'Вопрос от GigaChat':'Разбор по критериям'}</small>
        <div className="tryActions"><button className="gPrimary" data-testid="interview-next" onClick={()=>commit([...log,{topic:turn.topic,feedback:grade}])}>
         {log.length===5?'К разбору':'Следующий вопрос'} <ArrowRight size={16}/></button>
         <button className="softAction" onClick={()=>setTurn({...turn,feedback:undefined})}>Дополнить</button></div>
     </div>:<form onSubmit={e=>{e.preventDefault();if(!draft.trim()||busy||mic)return
       if(sensitive(draft))return warn('Убери личные сведения из ответа.')
       void request(draft.trim())
     }}>
       <details><summary>Подсказка <ChevronDown size={16}/></summary><p>{turn.hint}</p></details>
       <div className="gComposer">
        <textarea disabled={busy} rows={3} ref={answer} maxLength={700} aria-label="Ответ на собеседовании" placeholder="Ответь без имён и контактов" value={draft} onChange={e=>{warn('');setDraft(e.target.value)}}/>
        <Voice onActive={dictate} disabled={busy||draft.length>=700} onText={x=>setDraft(old=>(old+' '+x).trim().slice(0,700))}/>
        <button type="submit" className="gSend" aria-label="Получить разбор" disabled={!draft.trim()||busy||mic}><ArrowUp size={19}/></button>
       </div>
      </form>}
    </div>}
    {error&&<div role="alert" className="error">{error} {!turn&&<button className="link" onClick={()=>request()}>Повторить</button>}</div>}
    {busy&&<p role="status">{turn?'Разбираю ответ…':'Готовлю вопрос…'}</p>}
  </div>
 </Sheet>
}
