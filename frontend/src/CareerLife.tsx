import {useEffect,useState,useRef} from 'react'
import {ArrowUpRight,Bell,Check,ChevronDown,Copy,Plus,RefreshCw,Send,Trash2,UserRound} from 'lucide-react'
import type {Journey,Track} from './api'
import {request,session} from './Cabinet'
import './CareerLife.css'

const kinds={interview:'Собеседование',internship:'Стажировка',offer:'Оффер',job:'Выход на работу'}
const filters={all:'Все публикации',vacancy:'Вакансии',internship:'Стажировки',event:'События'}
type Outcome=keyof typeof kinds
type Filter=keyof typeof filters
type News={id:string,text:string,url:string,when:string,unread:boolean}
type Data={
  outcomes:{id:string,kind:Outcome,track:string,map:string,title:string,when:string}[],
  watches:{id:string,kind:Filter,city:string,query:string}[],news:News[],
  linked:boolean,available:boolean,restricted:boolean
}
type Link={code:string,username?:string}
type Props={journey:Journey,track:Track,embedded?:boolean}
type PanelProps={token:string,restricted:boolean,journey?:Journey,track?:Track}
const date=(v:string)=>new Date(v).toLocaleDateString('ru-RU',{day:'numeric',month:'short',year:'numeric'})
const message=(err:unknown)=>err instanceof Error&&err.name==='Error'?err.message:'Нет связи с кабинетом. Попробуй ещё раз.'
const refresh=()=>window.dispatchEvent(new Event('pulse:career-refresh'))

export default function CareerLife({journey,track,embedded}:Props){
 const [token,change]=useState(session)
 const restricted=!!(journey.plan.portrait?.minor||journey.plan.portrait?.grade||track.school_area)
 useEffect(()=>{
   const sync=()=>change(session())
   window.addEventListener('pulse:cabinet-closed',sync)
   window.addEventListener('pulse:cabinet-clear',sync)
   return ()=>{
     window.removeEventListener('pulse:cabinet-closed',sync)
     window.removeEventListener('pulse:cabinet-clear',sync)
   }
 },[])
 const standalone=!embedded&&!!document.querySelector('[data-testid=cabinet-open]')
 if(!token||!standalone)return <section className="life">
   <p>{restricted?'О новых событиях сообщим в кабинете.':'В кабинете можно сохранять результаты и получать новые вакансии.'}</p>
   {standalone?<button className="lfMain" onClick={()=>document.querySelector<HTMLButtonElement>('[data-testid=cabinet-open]')?.click()}>
      <UserRound size={17}/>Войти или создать кабинет</button>:
    <a className="lfMain" href="/" target="_blank" rel="noopener noreferrer">Открыть Пульс <ArrowUpRight size={17}/></a>}
 </section>
 return <SubscriptionList key={token+track.id} token={token} restricted={restricted} journey={journey} track={track}/>
}

export function SubscriptionList({token,restricted,journey,track}:PanelProps){
 const [mode,choose]=useState<'results'|'watches'>(track&&!restricted?'results':'watches')
 const [data,set]=useState<Data>()
 const [error,warn]=useState('')
 const [notice,info]=useState('')
 const [busy,working]=useState(false)
 const [editing,edit]=useState(false)
 const [prompt,show]=useState(false)
 const [link,code]=useState<Link>()
 const [city,town]=useState('')
 const [query,term]=useState('')
 const [filter,pick]=useState<Filter>('all')
 const [more,expand]=useState(false)
 const flight=useRef(false)
 const turn=useRef(0)
 const school=restricted||!!data?.restricted
 const watchOnly=school||!track
 const current=(journey?.plan.portrait?.artSeed||journey?.plan.signature||'').slice(0,24)+':'+track?.id
 const marks=data?.outcomes.filter(row=>row.map===current)||[]
 const other=data?.outcomes.filter(row=>row.map!==current)||[]
 const unread=data?.news.filter(row=>row.unread)||[]

 async function load(){
   if(flight.current)return
   const seq=++turn.current
   try{
    const next=await request<Data>('/life',token)
    if(seq!==turn.current)return
    set(next);warn('')
    if(track&&next.news.some(n=>n.unread))refresh()
    if(next.linked||!next.watches.length){code(undefined);show(false)}
   }catch(e){if(seq===turn.current)warn(message(e))}
 }
 useEffect(()=>{
   void load()
   const handle=()=>{if(!document.hidden)void load()}
   window.addEventListener('focus',handle)
   const timer=window.setInterval(handle,link?3500:60000)
   return ()=>{++turn.current;window.clearInterval(timer);window.removeEventListener('focus',handle)}
 },[token,link])
 useEffect(()=>{
   if(!link)return
   const timer=window.setTimeout(()=>{code(undefined);info('Срок кода истёк. Запроси новый.')},300000)
   return ()=>window.clearTimeout(timer)
 },[link])
 async function apply(path:string,body?:unknown,label='',method=body?'POST':'DELETE'){
    if(flight.current)return
    ++turn.current
    flight.current=true;working(true);info('');warn('')
    try{
     if(path==='/link'&&method==='POST'){
       code(await request<Link>('/life/link',token,{}))
     }else{
       const next=await request<Data>('/life'+path,token,body,method)
       set(next);refresh()
       if(path==='/watches'){edit(false);town('');term('');pick('all')}
       if(path==='/link'||!next.watches.length){code(undefined);show(false)}
       info(label)
     }
    }catch(e){warn(message(e))}
    finally{flight.current=false;working(false)}
 }
 async function copy(){
   try{await navigator.clipboard.writeText('/alerts '+link?.code);info('Команда скопирована.')}
   catch{warn('Выдели и скопируй команду вручную.')}
 }
 if(!data)return <section className="life">{error?<><p role="alert">{error}</p><button className="lfMain" onClick={load}>Повторить</button></>:<p role="status">Загружаем…</p>}</section>
 const formOpen=editing||!data.watches.length
 return <section className="life" data-testid="career-life" aria-busy={busy}>
   {!watchOnly&&<div className="lfNav" role="group" aria-label="Результаты и уведомления">
     <button aria-pressed={mode==='results'} onClick={()=>{choose('results');info('');warn('')}}>Результаты</button>
     <button aria-pressed={mode==='watches'} onClick={()=>{choose('watches');info('');warn('')}}>Подписки{unread.length?' · '+unread.length:''}</button>
   </div>}
   {!watchOnly&&mode==='results'&&journey&&track?<><strong>{track.title}</strong>
    <div className="lfGrid">{(Object.keys(kinds) as Outcome[]).map(kind=>{
      const mark=marks.find(r=>r.kind===kind)
      return <button key={kind} aria-pressed={!!mark} disabled={busy} data-testid={'outcome-'+kind}
        onClick={()=>mark?apply('/outcomes/'+mark.id,undefined,'Отметка снята.'):apply('/outcomes',{kind,journey:{plan:journey.plan,selected:track.id}},'Отметка сохранена.')}>
        <span>{kinds[kind]}{mark&&<small>{date(mark.when)}</small>}</span>
        {mark?<Check size={18}/>:<Plus size={18}/>}
       </button>
    })}</div>
    <small>Повторное нажатие снимает отметку. Организатор увидит только общие числа.</small>
    {!!other.length&&<details><summary>Другие карты · {other.length}<ChevronDown size={16}/></summary>
      {other.map(o=><div className="lfRow" key={o.id}><div>{o.title}<small>{kinds[o.kind]} · {date(o.when)}</small></div>
        <button disabled={busy} onClick={()=>apply('/outcomes/'+o.id,undefined,'Отметка снята.')}>Снять</button></div>)}
    </details>}
   </>:<>
     {!!data.news.length&&<div className="lfGroup">
      <div className="lfLine"><strong>Новое по подпискам</strong>
        {!!unread.length&&<button disabled={busy} onClick={()=>apply('/read',{ids:unread.map(n=>n.id)},'Прочитано.')}>Прочитать всё</button>}</div>
      {(more?data.news:data.news.slice(0,3)).map(n=><a key={n.id} className="lfNews" href={n.url} target="_blank" rel="noopener noreferrer"
        onClick={()=>{if(n.unread)void apply('/read',{ids:[n.id]})}}><span>{n.text}<small>{n.unread?'Новое · ':''}{date(n.when)}</small></span><ArrowUpRight size={17}/></a>)}
      {data.news.length>3&&<button aria-expanded={more} onClick={()=>expand(!more)}>{more?'Свернуть':'Все публикации · '+data.news.length}</button>}
     </div>}
     {!!data.watches.length&&<div className="lfGroup">
       <div className="lfLine"><strong>Фильтры · {data.watches.length}</strong><button onClick={()=>{info('');void load()}} disabled={busy}><RefreshCw size={15}/>Обновить</button></div>
       {data.watches.map(w=><div key={w.id} className="lfRow"><span>{filters[w.kind]}{w.query?' · '+w.query:''}<small>{w.city||'Все города'}</small>
         {data.restricted&&w.kind!=='event'&&<small>{w.kind==='all'?'Только события':'На паузе в школьном режиме'}</small>}</span>
         <button disabled={busy} onClick={()=>apply('/watches/'+w.id,undefined,'Подписка отменена.')} aria-label={'Отписаться · '+[w.query,w.city,filters[w.kind]].filter(Boolean).join(' · ')}><Trash2 size={16}/>Отписаться</button></div>)}
     </div>}
     {formOpen?<form className="lfGroup" onSubmit={e=>{e.preventDefault();void apply('/watches',{kind:school?'event':filter,city,query,consent:true},'Подписка сохранена.')}}>
       <strong>{school?'Новые события':'Новая подписка'}</strong>
       {!school&&<div className="lfChips" role="group" aria-label="Тип публикации">{(Object.keys(filters) as Filter[]).map(f=><button type="button" aria-pressed={filter===f} key={f} onClick={()=>pick(f)}>{f==='all'?'Все':filters[f]}</button>)}</div>}
       <label>Что искать<input maxLength={80} value={query} onChange={e=>term(e.target.value)} placeholder="Например, Python" autoComplete="off"/></label>
       <label>Город<span className="lfTown"><input maxLength={64} value={city} placeholder="Все города" onChange={e=>town(e.target.value)} autoComplete="off"/>
       <button type="button" aria-pressed={city==='Онлайн'} onClick={()=>town(city==='Онлайн'?'':'Онлайн')}>Онлайн</button></span></label>
       <small>Будем сообщать о новых публикациях в кабинете.</small>
       <div className="lfLine"><button className="lfMain" type="submit" disabled={busy}><Bell size={17}/>Подписаться</button>
        {!!data.watches.length&&<button type="button" onClick={()=>edit(false)}>Отмена</button>}</div>
     </form>:<button className="lfMain" disabled={busy||data.watches.length>=12} onClick={()=>edit(true)}><Plus size={18}/>Добавить подписку</button>}
     {!!data.watches.length&&!school&&(data.linked?
      <div className="lfLine"><span>Telegram подключён</span><button disabled={busy} onClick={()=>apply('/link',undefined,'Telegram отключён.')}>Отключить</button></div>:
      !data.available?<small>Telegram сейчас недоступен. Уведомления остаются в кабинете.</small>:
      !prompt?<button onClick={()=>show(true)}><Send size={16}/>Уведомления в Telegram</button>:
      <div className="lfGroup">
       {link?<><small>Отправь команду нашему боту в личный чат. Код действует 5 минут.</small>
         <input aria-label="Команда Telegram" readOnly value={'/alerts '+link.code} onFocus={e=>e.currentTarget.select()}/>
         <div className="lfLine"><button onClick={copy}><Copy size={16}/>Копировать</button>
         {link.username&&<a href={'https://t.me/'+link.username+'?start='+link.code} target="_blank" rel="noopener noreferrer">Открыть бота <ArrowUpRight size={16}/></a>}
         <button disabled={busy} onClick={()=>apply('/link',undefined,'Код отменён.')}>Отмена</button></div>
       </>:<><small>Сохраним номер чата до отключения и будем присылать туда только названия и ссылки новых публикаций.</small>
         <div className="lfLine"><button className="lfMain" disabled={busy} onClick={()=>apply('/link',{})}>Разрешить и получить код</button>
         <button onClick={()=>show(false)}>Отмена</button></div></>}
      </div>)}
   </>}
   {notice&&<small role="status">{notice}</small>}
   {error&&<p role="alert">{error}</p>}
 </section>
}
