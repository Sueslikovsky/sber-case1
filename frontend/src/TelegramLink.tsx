import {useEffect, useRef, useState} from 'react'
import {Check, Copy, Send, X} from 'lucide-react'
import type {Plan} from './api'
import './TelegramLink.css'

type Props={plan:Plan, trackId:string, done:string[]}
type Transfer={code:string, username:string|null, expires_in:number}

async function revoke(code:string) {
  try {
    await fetch('/api/v1/telegram/cancel', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({code}), signal:AbortSignal.timeout(6000)})
  } catch { /* The server also expires each code independently. */ }
}

export default function TelegramLink({plan,trackId,done}:Props){
  const [open,show]=useState(false)
  const [busy,working]=useState(false)
  const [transfer,setTransfer]=useState<Transfer>()
  const [seconds,remaining]=useState(0)
  const [copied,mark]=useState(false)
  const [error,warn]=useState('')
  const [until,expires]=useState(0)
  const active=useRef<AbortController|null>(null)
  const field=useRef<HTMLInputElement>(null)
  const key=plan.signature+'-'+trackId+'-'+done.join(',')
  useEffect(()=>{
    active.current?.abort()
    setTransfer(undefined); show(false); working(false); warn(''); mark(false)
    return ()=>active.current?.abort()
  },[key])
  useEffect(()=>()=>{if(transfer)void revoke(transfer.code)},[transfer])
  useEffect(()=>{
    if(!until || !transfer)return
    const id=window.setInterval(()=>{
      const left=Math.max(0, Math.ceil((until-Date.now())/1000))
      remaining(left)
      if(!left){setTransfer(undefined);warn('Время истекло. Запроси новую команду.')}
    },500)
    return ()=>window.clearInterval(id)
  },[until,transfer])

  async function create(){
    if(busy)return
    working(true);warn('');mark(false)
    const controller=new AbortController()
    active.current=controller
    const timeout=window.setTimeout(()=>controller.abort(),10000)
    try{
      const response=await fetch('/api/v1/telegram/code', {
        method:'POST',headers:{'Content-Type':'application/json'}, signal:controller.signal,
        body:JSON.stringify({plan,track_id:trackId,done})
      })
      if(controller!==active.current || controller.signal.aborted)return
      if(!response.ok){
        warn(response.status===409?'Карта устарела. Обнови подбор.':'Не удалось получить код. Попробуй позже.')
        return
      }
      const result:Transfer=await response.json()
      if(controller!==active.current || controller.signal.aborted)return
      remaining(result.expires_in);expires(Date.now()+result.expires_in*1000)
      setTransfer(result)
    }catch{if(controller===active.current)warn('Проверь подключение и повтори попытку.')}
    finally{window.clearTimeout(timeout);if(controller===active.current)working(false)}
  }
  async function copy(){
    if(!transfer)return
    try {await navigator.clipboard.writeText('/link '+transfer.code);mark(true);warn('')}
    catch {field.current?.select();warn('Команда выделена. Скопируй её вручную.')}
  }
  function close(){
    active.current?.abort()
    active.current=null
    show(false);setTransfer(undefined);working(false);warn('');mark(false)
  }
  return <section className="pulseTg" data-testid="tg-link">
    <button className="pulseTgToggle" type="button" aria-expanded={open} onClick={()=>open?close():show(true)}>
      <Send size={17} aria-hidden/>Открыть в Telegram
    </button>
    {open&&<div className="pulseTgBody">
      <button type="button" className="pulseTgClose" onClick={close} aria-label="Закрыть и отменить код"><X size={17}/></button>
      <p>После отправки команды бот получит копию карты с навыками и прогрессом выбранной роли. Переписка останется в Telegram. Изменения на сайте и у бота сохраняются отдельно.</p>
      {!transfer?<button type="button" className="pulseTgCopy" onClick={create} disabled={busy}>{busy?'Готовим команду…':'Получить одноразовый код'}</button>:
        <>
          <p>Отправь команду только в личный чат {transfer.username?<a target="_blank" rel="noopener noreferrer" href={'https://t.me/'+transfer.username}>@{transfer.username}</a>:'с ботом Пульса'}. Не сообщай код другим людям.</p>
          <div className="pulseTgRow">
            <input ref={field} readOnly aria-label="Одноразовая команда Telegram" value={'/link '+transfer.code} onFocus={e=>e.currentTarget.select()}/>
            <button type="button" className="pulseTgCopy" onClick={copy}>
              {copied?<Check size={16}/>:<Copy size={16}/>}{copied?'Скопировано':'Копировать'}
            </button>
          </div>
          <small>Код действует до первого ввода. Осталось {Math.floor(seconds/60)} мин {seconds%60} с.</small>
        </>}
      {error&&<p role="status">{error}</p>}
    </div>}
  </section>
}
