import {useEffect,useState} from 'react'
import {Check,QrCode} from 'lucide-react'
import {request,useAction} from './Cabinet'

type Preview={title:string,seconds:number}
type Board=Preview&{code:string,matrix:string[],local:boolean}

function useCountdown(end:number){
 const [tick,update]=useState(Date.now)
 useEffect(()=>{
   if(!end)return
   update(Date.now())
   const timer=setInterval(()=>update(Date.now()),500)
   return ()=>clearInterval(timer)
 },[end])
 return Math.max(0,Math.ceil((end-Math.max(tick,Date.now()))/1000))
}

export function RoomDisplay({token,id}:{token:string,id:string}){
 const [board,show]=useState<Board>()
 const [error,warn]=useState('')
 const [retry,tryAgain]=useState(0)
 const [end,setEnd]=useState(0)
 const seconds=useCountdown(end)
 const expired=seconds===0
 useEffect(()=>{
   if(!expired)return
   let current=true
   show(undefined)
   warn('')
   const start=Date.now()
   request<Board>('/hr/room',token,{id}).then(data=>{
     if(!current)return
     show(data)
     setEnd(start+data.seconds*1000)
   }).catch(e=>{if(current)warn(e.message||'Не удалось получить QR')})
   return ()=>{current=false}
 },[id,token,retry,expired])
 if(error)return <><p className="cbError" role="alert">{error}</p><button className="cbLink" type="button" onClick={()=>tryAgain(retry+1)}>Повторить</button></>
 if(!board||expired)return <p role="status">Обновляем код…</p>
 const size=board.matrix.length+8
 return <div className="cbGroup" style={{textAlign:'center',justifyItems:'center',alignItems:'center'}}>
   <h3>{board.title}</h3>
   <svg role="img" aria-label="QR мероприятия" viewBox={'0 0 '+size+' '+size} style={{width:'min(100%,45dvh,410px)',display:'block',margin:'0 auto'}} shapeRendering="crispEdges">
    <rect width="100%" height="100%" fill="white"/>
    <path d={board.matrix.map((row,y)=>row.split('').map((bit,x)=>bit==='1'?'M'+(x+4)+' '+(y+4)+'h1v1h-1z':'').join('')).join('')} fill="black" stroke="none"/>
   </svg>
   <strong data-testid="room-code" style={{font:'bold clamp(22px,6vw,36px) monospace',letterSpacing:2}}>{board.code}</strong>
   <p>Новый код через {seconds} с</p>
   <p>{board.local?'Локальный стенд. Введи код на этом сайте в кабинете → События.':'Сканируй QR или введи код в кабинете → События.'}</p>
 </div>
}

export function RoomEntry({token,initial='',refresh}:{token:string,initial?:string,refresh:()=>Promise<void>|void}){
 const [open,toggle]=useState(!!initial)
 const [code,edit]=useState(initial)
 const [check,setCheck]=useState('')
 const [title,setTitle]=useState('')
 const [end,setEnd]=useState(0)
 const seconds=useCountdown(end)
 const {run,feedback,busy,warn,info}=useAction()
 useEffect(()=>{
   if(initial){toggle(true);edit(initial);setCheck(initial)}
 },[initial,token])
 useEffect(()=>{
   if(!check)return
   let current=true
   const start=Date.now()
   request<Preview>('/room/preview',token,{code:check}).then(data=>{
     if(current){setTitle(data.title);setEnd(start+data.seconds*1000)}
   }).catch(e=>{if(current){warn(e.message);setCheck('')}})
   return ()=>{current=false}
 },[check,token])
 const confirm=()=>run(async()=>{
   await request('/room/confirm',token,{code:check})
   setCheck('');edit('');setTitle('');setEnd(0)
   toggle(false);info('Посещение отмечено')
   await refresh()
 })
 return <div className="cbGroup">
   <button type="button" className="cbLink" aria-expanded={open} onClick={()=>toggle(!open)}><QrCode size={18}/>{open?'Скрыть код':'Ввести код мероприятия'}</button>
   {open&&<>
    <div className="cbLine">
     <input aria-label="Код мероприятия" data-testid="room-input" placeholder="Код с экрана" value={code} autoComplete="off" disabled={busy}
       maxLength={14} spellCheck={false} style={{width:'15ch',fontFamily:'monospace'}} onChange={e=>{
        edit(e.target.value.toUpperCase().replace(/[\s-]/g,'').slice(0,10));setTitle('');setEnd(0);setCheck('');warn('');info('')
       }}/>
     {!title&&<button type="button" className="cbAction" data-testid="room-preview" disabled={!!check||!/^[A-Z2-7]{10}$/i.test(code)} onClick={()=>{warn('');setCheck(code)}}>Проверить</button>}
    </div>
    {title&&(seconds?<><h3>{title}</h3><div className="cbLine"><button type="button" className="cbAction" data-testid="room-confirm" disabled={busy} onClick={confirm}><Check size={16}/>Подтвердить посещение</button><small>{seconds} с</small></div></>:<p role="status">Введи новый код с экрана.</p>)}
   </>}
   {feedback}
 </div>
}
