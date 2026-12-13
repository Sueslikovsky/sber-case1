import {demoHeaders} from './demoStudent'
import {useEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {ClipboardCheck,X} from 'lucide-react'
import type {Journey,Track} from './api'
import './SkillLab.css'

type Question={level:number,prompt:string,options:string[]}
type Review=Question&{choice:number,right:number,why:string}
type Result={score:number,total:number,advice:string}
type Attempt={selected:number[],proof:string,review:Review[],next:Question|null,result?:Result}
type Props={journey:Journey,track:Track,save:(j:Journey)=>void}
type Action='show'|'answer'|'apply'

export default function SkillLab({journey,track,save}:Props){
  const current=track as Track&{lab?:Result,labReview?:Review[]}
  const key='pulse.lab.'+journey.plan.signature+'.'+track.id
  const modal=useRef<HTMLDialogElement>(null)
  const body=useRef<HTMLDivElement>(null)
  const running=useRef(false)
  const [attempt,setAttempt]=useState<Attempt>()
  const [feedback,showFeedback]=useState(false)
  const [busy,working]=useState(false)
  const [error,warn]=useState('')
  const [pending,request]=useState<Action>()
  const [retryChoice,setRetry]=useState<number>()
  const last=attempt?.review.at(-1)
  const result=current.lab??attempt?.result
  const question=feedback?last:attempt?.next
  const active=useRef(key)
  active.current=key
  useEffect(()=>{
    if(feedback)body.current?.querySelector('.labReason')?.scrollIntoView({block:'nearest',behavior:'instant'})
    else body.current?.scrollTo(0,0)
  },[question,feedback])
  useEffect(()=>{
    setAttempt(undefined);showFeedback(false);warn('');request(undefined)
    modal.current?.close()
  },[key])
  async function send(action:Action, answer?:number){
    if(running.current)return
    running.current=true
    warn('');working(true);request(action);setRetry(answer)
    let selected=attempt?.selected??[], proof=attempt?.proof??''
    if(action==='show'&&!attempt){
      try{
        const saved=JSON.parse(sessionStorage.getItem(key)??'null')
        selected=saved?.selected??[];proof=saved?.proof??''
      }catch{ /* Без хранилища ответы остаются в открытой вкладке. */ }
    }
    try{
      const response=await fetch('/api/v1/skills/lab',{method:'POST',
        headers:{...demoHeaders(),'Content-Type':'application/json'}, signal:AbortSignal.timeout(15000),
        body:JSON.stringify({plan:journey.plan,track_id:track.id,done:journey.done[track.id]??[],action,selected,proof,answer})})
      const data=await response.json()
      if(active.current!==key)return
      if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Не удалось проверить ответ.')
      if(action==='apply'){
        try{sessionStorage.removeItem(key)}catch{/* optional */}
        save({...journey,plan:data.plan})
        modal.current?.close()
      }else{
        setAttempt(data)
        showFeedback(data.selected.length>0 && (action==='answer'||!data.result))
        try{sessionStorage.setItem(key,JSON.stringify({selected:data.selected,proof:data.proof}))}catch{/* optional */}
      }
      request(undefined)
    }catch(e){warn(e instanceof Error&&e.message.match(/[А-Яа-я]/)?e.message:'Связь прервалась. Повтори отправку.')}
    finally{working(false);running.current=false}
  }
  function open(){
    modal.current?.showModal()
    if(!current.lab&&!attempt&&!busy)void send('show')
  }
  return <div className="labLaunch">
    <button className="labEntry" type="button" onClick={open} data-testid="lab-open">
      <ClipboardCheck size={18}/>{current.lab?'Разбор · '+current.lab.score+' из 6':'Проверить навыки · 6 задач'}
    </button>
    {current.lab&&<p>{current.lab.advice}</p>}
    {createPortal(<dialog className="mDialog skillLab" aria-label="Практическая проверка" ref={modal}
      onCancel={e=>{if(busy)e.preventDefault()}}>
      <div className="mTop"><div><span>Практическая проверка</span><strong>{track.title}</strong></div>
        <button type="button" disabled={busy} aria-label="Закрыть проверку" onClick={()=>modal.current?.close()}><X size={21}/></button>
      </div>
      <div className="mScroll" aria-live="polite" ref={body}>
        {question&&<div key={question.prompt}>
          <div className="labCaption">Уровень {question.level} из 3 · Задача {(attempt?.selected.length??0)+(feedback?0:1)} из 6</div>
          <h3>{question.prompt}</h3>
          {!feedback&&<p>Выбери одно решение. После проверки изменить его нельзя.</p>}
          {question.options.map((text,i)=><button type="button" key={text} data-testid="lab-option"
            disabled={busy||feedback||pending==='answer'} aria-pressed={feedback&&last?.choice===i}
            className={'labOption '+(feedback?last?.right===i?'labGood':'labWrong':'')}
            onClick={()=>void send('answer',i)}>
            {feedback&&last&&(last.choice===i||last.right===i)&&
              <strong>{last.choice===i?'Твой ответ':'Верный ответ'} · </strong>}
            {text}
          </button>)}
          {feedback&&last&&<p className="labReason"><strong>{last.choice===last.right?'Верно. ':'Есть ошибка. '}</strong>{last.why}</p>}
        </div>}
        {!feedback&&result&&<>
          <h3>Правильных решений — {result.score} из {result.total}</h3>
          <p>{result.advice}</p>
          <p>Учебная проверка не присваивает квалификацию. В карту попадут результат, рекомендация и разбор.</p>
          {!current.lab&&<button type="button" className="send" disabled={busy} onClick={()=>void send('apply')}>Учесть в карте</button>}
          {(current.labReview??attempt?.review??[]).map((a,i)=><div key={a.prompt} className="labReview">
            <strong>{i+1}. {a.prompt}</strong>
            <p>{a.choice===a.right?'Верно':'Ошибка'} · {a.options[a.choice]}</p>
            {a.choice!==a.right&&<p>Верный ответ · {a.options[a.right]}</p>}<p>{a.why}</p>
          </div>)}
        </>}
        {busy&&<p>Проверяем…</p>}
        {error&&<p role="alert">{error} {pending&&<button className="link" type="button" onClick={()=>void send(pending,retryChoice)}>Повторить</button>}</p>}
      </div>
      {feedback&&last&&<div className="labFooter">
        <button type="button" className="send" onClick={()=>showFeedback(false)}>{result?'К результату':'Следующая задача'}</button>
      </div>}
    </dialog>,document.body)}
  </div>
}
