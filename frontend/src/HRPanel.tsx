import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {ArrowLeft,ArrowRight,ArrowUpRight,Bookmark,Check,ChevronDown,ChevronRight,ClipboardList,Copy,LogOut,Mail,PenLine,Plus,QrCode,RefreshCw,Search,Type,UsersRound,X} from 'lucide-react'
import {useAccess,Access,Logo,Sheet as Settings} from './GalleryUI'
import {request,useAction,type Candidate} from './Cabinet'
import {openDemoStudent} from './demoStudent'
import {RoomDisplay} from './RoomCheckin'
import Voice from './Voice'
import Sculpture from './Sculpture'
import Economy from './Economy'
import {Work} from './Portfolio'
import {ChartColumn} from 'lucide-react'

const types={vacancy:'Вакансия',internship:'Стажировка',course:'Курс',event:'Событие',article:'Статья',video:'Видео',audio:'Аудио'}
type Category=keyof typeof types
type Post={id?:string,version:number,active:boolean,kind:Category,title:string,url:string,description:string,city?:string,deadline?:string,start?:string,end?:string,roles:string[],skills:string[]}
type Catalog={roles:{id:string,title:string}[],skills:string[],items:Post[],demo?:boolean}
type Results={skills:string[],candidates:Candidate[]}
type Topic='Каталог'|'Кандидаты'|'Приглашения'|'Аналитика'
const sections=[['Кандидаты',UsersRound],['Каталог',ClipboardList],['Приглашения',Mail],['Аналитика',ChartColumn]] as const
const status={pending:'Ожидает ответа',accepted:'Принято',declined:'Отклонено',cancelled:'Отозвано'}
const topics=['Собеседование','Разбор портфолио','Знакомство с командой']
const now=()=>new Date(Date.now()+5*3600e3).toISOString().slice(0,10)
const fresh=():Post=>({version:0,active:true,title:'',kind:'vacancy',description:'',url:'',skills:[],roles:[]})
const recruiting=(post:Post)=>['vacancy','internship','course'].includes(post.kind)
const active=(p:Post)=>p.active&&(!p.deadline||p.deadline>=now())&&(!p.end||p.end>=now())
const label=(p:Post)=>p.deadline?'Приём до '+p.deadline.split('-').reverse().join('.'):p.start?'Начало '+p.start.split('-').reverse().join('.'):''
const id=(p:Candidate)=>'Профиль '+p.id.slice(0,6)
const recent=(p:Candidate)=>Math.max(Date.parse(p.shared_at??'')||0,Date.parse(p.progress[0]?.when??'')||0)
const dates=(when:string)=>new Date(when).toLocaleDateString('ru-RU',{day:'numeric',month:'short'})
const mark=<a className="hrLogo" href="/" aria-label="На главную Пульса"><Logo/></a>

function Sheet({title,close,children}:{title:string,close:()=>void,children:React.ReactNode}){
 const ref=useRef<HTMLDialogElement>(null)
 useLayoutEffect(()=>{const el=ref.current!;el.showModal();return ()=>el.close()},[])
 return <dialog aria-label={title} ref={ref} className="cbModal hrSheet" onCancel={e=>{e.preventDefault();close()}}>
   <div className="cbScope cbGroup">
    <div className="cbLine cbHeading"><h2>{title}</h2><button className="iconBtn" type="button" aria-label="Закрыть" onClick={close}><X size={20}/></button></div>
    {children}
   </div>
 </dialog>
}

function Editor({post,token,catalog,close,save}:{post:Post,token:string,catalog:Catalog,close:()=>void,save:(p:Post)=>void}){
 const [item,put]=useState(post)
 const [suggested,suggest]=useState(!post.id)
 const [pending,wait]=useState(false)
 const [tagged,showTags]=useState(false)
 const {busy,run,warn,feedback}=useAction()
 const modify=(patch:Partial<Post>)=>{put(p=>({...p,...patch}));warn('')}
 useEffect(()=>{
   if(!suggested||!item.title&&!item.description){wait(false);return}
   let live=true
   wait(true)
   const delay=setTimeout(()=>{
     request<{skills:string[]}>('/hr/catalog/skills',token,{title:item.title,description:item.description})
      .then(({skills})=>{if(live)put(p=>({...p,skills}))})
      .catch(()=>{if(live)warn('Не удалось выделить навыки. Выберите их вручную.')})
      .finally(()=>{if(live)wait(false)})
   },260)
   return ()=>{live=false;clearTimeout(delay)}
 },[item.title,item.description,suggested,token])
 function toggle(skill:string){
   suggest(false)
   modify({skills:item.skills.includes(skill)?item.skills.filter(s=>s!==skill):[...item.skills,skill]})
 }
 const dated=item.kind==='event'
 const job=recruiting(item)
 return <Sheet title={!post.id?'Новая публикация':'Редактировать'} close={()=>{if(!busy)close()}}>
  <form className="cbGroup hrEditor" onSubmit={e=>{e.preventDefault();if(!pending)void run(async()=>{
    const {id,version,kind,title,url,description,skills,roles,start,end,deadline,city}=item
    const saved=await request<Post>('/hr/catalog',token,{id,version,kind,title,url,description,roles,skills,active:true,
      ...(job||dated?{city}:{}),
      ...(job?{deadline}:dated?{start,end}:{})})
    save(saved)
  })}}>
   <div className="cbNumbers">
    <label>Тип<select value={item.kind} onChange={e=>modify({kind:e.target.value as Category})} disabled={!!post.id||busy}>
      {Object.entries(types).map(([v,text])=><option key={v} value={v}>{text}</option>)}</select></label>
    <label>Роль<select value={item.roles[0]??''} onChange={e=>modify({roles:e.target.value?[e.target.value]:[]})}>
      <option value="">По навыкам</option>{catalog.roles.map(r=><option key={r.id} value={r.id}>{r.title}</option>)}</select></label>
   </div>
   <label>Название<input required maxLength={180} minLength={3} value={item.title} onChange={e=>modify({title:e.target.value})} placeholder="Например, младший аналитик"/></label>
   <label>Описание<textarea required minLength={8} maxLength={1000} value={item.description} onChange={e=>modify({description:e.target.value})} placeholder="Что предстоит делать, какие навыки пригодятся"/></label>
   <label>Ссылка на источник<input type="url" required maxLength={1024} value={item.url} onChange={e=>modify({url:e.target.value})} placeholder="https://"/></label>
   {(job||dated)&&<div className={job?'cbNumbers':'cbLine'}>
    <label>Город или формат<input maxLength={64} value={item.city??''} onChange={e=>modify({city:e.target.value})} placeholder="Москва или Онлайн"/></label>
    {job&&<label>Заявки до<input type="date" required min={now()} value={item.deadline??''} onChange={e=>modify({deadline:e.target.value})}/></label>}
   </div>}
   {dated&&<div className="cbNumbers">
    <label>Начало<input required type="date" min={now()} value={item.start??''} onChange={e=>modify({start:e.target.value,end:item.end&&item.end>=e.target.value?item.end:e.target.value})}/></label>
    <label>Последний день<input required type="date" min={item.start||now()} value={item.end??''} onChange={e=>modify({end:e.target.value})}/></label>
   </div>}
   <div className="cbLine"><strong>Навыки</strong><small role="status">{pending?'Ищем в описании…':suggested?'Из описания':'Выбраны вручную'}</small></div>
   <div className="hrTags">
    {item.skills.map(s=><button type="button" aria-label={'Убрать '+s} key={s} onClick={()=>toggle(s)}>{s}<X size={12}/></button>)}
    <button className="hrAdd" type="button" aria-expanded={tagged} onClick={()=>showTags(!tagged)}><Plus size={14}/>Добавить</button>
    {!suggested&&<button type="button" onClick={()=>{suggest(true);modify({skills:[]})}}>Из описания</button>}
   </div>
   {tagged&&<label>Добавить навык<select value="" disabled={item.skills.length>=12} onChange={e=>{if(e.target.value)toggle(e.target.value)}}>
    <option value="">Выберите навык</option>{catalog.skills.filter(s=>!item.skills.includes(s)).map(s=><option key={s}>{s}</option>)}
   </select></label>}
   {!item.roles.length&&!item.skills.length&&<small>Без роли и навыков запись доступна всем направлениям.</small>}
   {feedback}
   <div className="cbLine hrCommit"><button type="submit" className="cbAction" disabled={busy||pending}>{busy?'Сохраняем…':'Опубликовать'}<ArrowRight size={17}/></button>
    <button type="button" className="cbLink" disabled={busy} onClick={close}>Отмена</button></div>
  </form>
 </Sheet>
}

export function HRPanel(){
 const {access,toggle}=useAccess()
 const [settings,openSettings]=useState(false)
 const [key,store]=useState('')
 const [catalog,change]=useState<Catalog>()
 const [section,go]=useState<Topic>(()=>/^\/admin\/?$/.test(location.pathname)?'Аналитика':'Кандидаты')
 const [type,choose]=useState('')
 const [query,filter]=useState('')
 const [position,select]=useState('')
 const [favorites,bookmark]=useState(false)
 const [threshold,requirePractice]=useState(false)
 const [page,show]=useState(6)
 const [results,set]=useState<Results>({skills:[],candidates:[]})
 const [editor,edit]=useState<Post>()
 const [details,expand]=useState('')
 const [code,scan]=useState(()=>location.hash.match(/^#checkin=([0-9a-f]{32})$/)?.[1]??'')
 const [scanner,showScanner]=useState(!!code)
 const [room,setRoom]=useState<Post>()
 const [dictating,recording]=useState(false)
 const [refresh,refetch]=useState(0)
 const {busy,run,warn,info,feedback}=useAction()
 const token=key.trim()
 useEffect(()=>{document.title='Пульс · Кабинет партнёра'},[])
 useEffect(()=>{if(code&&location.hash.startsWith('#checkin='))history.replaceState(null,'',location.pathname)},[code])
 const cats=section==='Каталог'
 const offers=catalog?.items.filter(p=>active(p)&&recruiting(p))??[]
 const current=offers.find(p=>p.id===position)
 const items=catalog?.items.filter(p=>!type||p.kind===type)??[]
 const categories=[['','Все публикации'],...Object.entries(types)]
 const count=(p:Candidate)=>results.skills.filter(s=>p.skills.includes(s)).length
 const visible=results.candidates.filter(p=>(!favorites||p.shortlisted)&&(section!=='Приглашения'||p.invites.length>0)&&
   (!threshold||!results.skills.length||count(p)*100>=60*results.skills.length))
 // Keep the server's relevance ranking for role and skill searches.
 if(section==='Кандидаты'&&!current&&!query.trim()){
   visible.sort((a,b)=>recent(b)-recent(a))
 }
 const candidate=visible.find(p=>p.id===details)
 const filtered=!!(position||query.trim()||favorites||(threshold&&results.skills.length))
 const [searching,wait]=useState(false)
 const [searchError,searchFailed]=useState('')
 const edits=useRef(0)
 useEffect(()=>{
   if(details&&!candidate&&!searching)expand('')
 },[candidate,details,searching])
 useEffect(()=>{
   if(!catalog||cats||section==='Аналитика')return
   let live=true,pending=false,started=false
   wait(true)
   searchFailed('')
   async function load(background=false){
     if(pending||!live||(background&&(!started||document.hidden)))return
     started=true;pending=true
     const revision=edits.current
     try{
       const next=await request<Results>('/hr/search',token,{text:current?'':query.trim(),offer:current?.id})
       // An older poll must not undo an invitation or bookmark that just succeeded.
       if(!live||background&&revision!==edits.current)return
       set(next);searchFailed('')
       if(!background)show(6)
     }catch(e){
       if(!live)return
       set({skills:[],candidates:[]})
       searchFailed(e instanceof Error&&e.name==='Error'?e.message:'Не удалось загрузить профили. Проверьте соединение.')
     }finally{
       pending=false
       if(live)wait(false)
     }
   }
   const delay=window.setTimeout(()=>void load(),query&&!current?240:0)
   const sync=()=>void load(true)
   const timer=window.setInterval(sync,10000)
   window.addEventListener('focus',sync)
   document.addEventListener('visibilitychange',sync)
   return ()=>{
     live=false;clearTimeout(delay);clearInterval(timer)
     window.removeEventListener('focus',sync)
     document.removeEventListener('visibilitychange',sync)
   }
 },[catalog,cats,section,query,current,token,refresh])
 function enter(tab:Topic){
   go(tab);show(6);filter('');select('');choose('');bookmark(false);requirePractice(false);expand('');warn('');info('')
   history.replaceState(null,'',tab==='Аналитика'?'/admin':'/hr')
   window.scrollTo({top:0,behavior:'instant'})
 }
 function chooseOffer(k:string){select(k);filter('');warn('');info('')}
 function reload(){
   run(async()=>{
    const next=await request<Catalog>('/hr/catalog',token)
    change(next)
    if(!next.items.some(p=>p.id===position&&active(p)))select('')
   })
 }
 function replace(p:Post){
   change(c=>c?{...c,items:[p,...c.items.filter(x=>x.id!==p.id)]}:c)
 }
 function update(p:Candidate,action:string,fields:Record<string,string|boolean>,message:string){
   run(async()=>{
     const updated=await request<Candidate>('/hr/'+action,token,{candidate:p.id,...fields})
     edits.current++
     set(old=>({...old,candidates:old.candidates.map(item=>item.id===p.id?updated:item)}))
     info(message)
   })
 }
 const invite=(p:Candidate,topic:string)=>update(p,'invite',{topic,...(current?.id?{offer:current.id}:{})},'Приглашение отправлено в Пульсе.')
 const starred=(p:Candidate)=><button type="button" aria-pressed={p.shortlisted} aria-label={p.shortlisted?'Убрать из избранного':'В избранное'} className="hrStar" disabled={busy}
     onClick={()=>update(p,'shortlist',{selected:!p.shortlisted},p.shortlisted?'Убрано из избранного.':'Добавлено в избранное.')}><Bookmark size={18} fill={p.shortlisted?'currentColor':'none'}/></button>
 const coverage=(p:Candidate)=>'Примерка · '+count(p)+' из '+results.skills.length+' навыков ('+Math.round(count(p)*100/results.skills.length)+'%)'
 const avatar=(p:Candidate)=><div className="hrAvatar"><Sculpture axes={p.axes} seed={p.artSeed??p.id} small/></div>
 function invitation(p:Candidate,topic:string){
   const sent=p.invites.find(i=>i.topic===topic&&i.offer===current?.id)
   return <button type="button" key={topic} className="cbLink" disabled={busy||!!sent} onClick={()=>invite(p,topic)}>
    {sent&&<Check size={14}/>}{topic}{sent?' · '+status[sent.status]:''}</button>
 }
 const progress=(p:Candidate)=><small>Шагов {p.done} из {p.total} · Посещений {p.visits}</small>
 function decision(p:Candidate){
   return p.applications.map(a=><div key={a.submission} className="hrDecision">
     <strong>{a.title}</strong>
     {a.status==='pending'?<div className="cbLine">{(['accepted','declined'] as const).map(answer=>
      <button key={answer} disabled={busy} className="cbLink" onClick={()=>update(p,'decision',{id:a.id,submission:a.submission,answer},'Решение сохранено.')}>
        {answer==='accepted'?'Одобрить заявку':'Отклонить заявку'}</button>
     )}</div>:<small>{status[a.status]}</small>}
   </div>)
 }
 return <main className="cbScope cbHR" aria-busy={busy}>
  {settings&&<Settings title="Доступность" close={()=>openSettings(false)}><Access access={access} toggle={toggle}/></Settings>}
  <header className="hrTop">{catalog?.demo?<div>{mark}<small>Тестовый кабинет</small></div>:mark}
   {catalog&&<div className="cbTabs" role="group" aria-label="Рабочее место">{sections.map(([title,Icon])=>
     <button key={title} type="button" aria-pressed={section===title} onClick={()=>enter(title)}><Icon size={16}/>{title}</button>)}</div>}
   <div className="cbLine">
    <button className="hrStar" data-testid="access" aria-label="Доступность" title="Доступность" onClick={()=>openSettings(true)}><Type size={20}/></button>
    {catalog?<button className="cbLink" disabled={busy} onClick={()=>{store('');change(undefined);scan('');showScanner(false);enter('Кандидаты');set({skills:[],candidates:[]})}}><LogOut size={16}/>Выйти</button>:<a href="/" className="cbLink"><ArrowLeft size={16}/>Студентам</a>}
   </div>
  </header>
  {!catalog?<div className="hrGate">
   <div className="hrArt"><Sculpture role="Аналитик данных" progress={.9} still={access.still||access.contrast}/></div>
   <form className="cbGroup" onSubmit={e=>{e.preventDefault();reload()}}>
    <small>{section==='Аналитика'?'Пульс для организаторов':'Пульс для работодателей'}</small>
    <h1>{section==='Аналитика'?'Экономика диалога':'Кабинет партнёра'}</h1>
    <p>{section==='Аналитика'?'Войдите, чтобы увидеть расходы и конверсию.':'Публикуйте вакансии и приглашайте студентов с открытым профилем.'}</p>
    <label>Ключ организатора<input type="password" autoComplete="off" disabled={busy} aria-label="Ключ организатора" placeholder="Введите ключ" value={key} onChange={e=>store(e.target.value)}/></label>
    {feedback}<button className="cbAction" disabled={busy||!token}>{busy?'Открываем…':'Войти'}<ArrowRight size={18}/></button>
    <a className="cbLink" href="/method">Вход для методиста</a>
   </form>
  </div>:section==='Аналитика'?<Economy token={token}/>:<>
   <div className="hrBody">
    <aside className="hrSide">
     <div className="cbLine"><h1>{section}</h1>
      <button type="button" className="hrStar" aria-label="Обновить" title="Обновить" disabled={busy} onClick={reload}><RefreshCw size={17}/></button>
     </div>
     {cats?<><button className="cbAction" onClick={()=>edit(fresh())}><Plus size={18}/>Добавить запись</button>
      <select className="hrFilterSelect" aria-label="Тип публикации" value={type} onChange={e=>{choose(e.target.value);show(6)}}>
       {categories.map(([k,l])=><option key={k} value={k}>{l} · {catalog.items.filter(item=>!k||item.kind===k).length}</option>)}
      </select>
      <div className="hrFilters" role="group" aria-label="Тип публикации">
       {categories.map(([k,l])=><button key={k} aria-pressed={k===type} onClick={()=>{choose(k);show(6)}}>
         {l}<small>{catalog.items.filter(item=>!k||item.kind===k).length}</small></button>)}
      </div></>:<>
      <div className="hrSearch"><Search size={18}/><input aria-label="Поиск кандидатов" disabled={dictating} value={query} maxLength={200} placeholder="Роль или навык" onChange={e=>{filter(e.target.value);select('');warn('')}}/>
       <Voice onActive={recording} onText={text=>{filter(text.slice(0,200));select('')}} disabled={busy}/>
      </div>
      {section==='Кандидаты'&&<label>Подбор по позиции<select aria-label="Подбор по позиции" value={current?.id||''} onChange={e=>chooseOffer(e.target.value)}>
       <option value="">Все направления</option>
       {offers.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}</select></label>}
      <div className="hrOptions">
       <button className="cbLink" onClick={()=>{bookmark(!favorites);show(6)}} aria-pressed={favorites}><Bookmark size={16} fill={favorites?'currentColor':'none'}/>{favorites?'Показать всех':'Только избранные'}</button>
       {!!results.skills.length&&<button type="button" className="cbLink" data-testid="practice-filter" aria-pressed={threshold} onClick={()=>{requirePractice(!threshold);show(6)}}>{threshold&&<Check size={16}/>}Решено от 60% требований</button>}
      </div>
     </>}
     <div className="hrCheck"><button className="cbLink" onClick={()=>showScanner(!scanner)} aria-expanded={scanner}><QrCode size={17}/>Отметить посещение<ChevronDown size={14}/></button>
      {scanner&&<form className="cbGroup" onSubmit={e=>{e.preventDefault();run(async()=>{
       const v=await request<{title:string}>('/hr/checkin',token,{code:code.trim()})
       scan('');info('Посещение подтверждено · '+v.title);refetch(n=>n+1)
      })}}>
       <input placeholder="Код пропуска" aria-label="Код пропуска" value={code} onChange={e=>scan(e.target.value.split('#checkin=').pop()??'')}/>
       <button className="cbAction" disabled={busy||!/^[a-f0-9]{32}$/.test(code.trim())}>Подтвердить</button>
      </form>}
     </div>
     {!details&&feedback}
    </aside>
    <section className="hrContent" aria-busy={searching&&!cats}>
     {cats?<><h2>Публикации <span>{items.length}</span></h2>
      {!items.length&&<div className="hrEmpty"><ClipboardList size={28}/><h3>Здесь появятся публикации</h3><p>Добавьте запись. Пульс выделит навыки по описанию, и вы сможете их проверить.</p></div>}
      <div className="hrPosts">{items.slice(0,page).map(p=><article className="hrPost" key={p.id}>
       <small>{types[p.kind]} · {active(p)?'Опубликовано':p.active?'Завершено':'Снято'}{label(p)&&' · '+label(p)}</small>
       <a href={p.url} rel="noreferrer noopener" target="_blank">{p.title} <ArrowUpRight size={15}/></a>
       {p.description.length<=120?<p>{p.description}</p>:<details className="cbFold"><summary>Описание<ChevronDown size={16}/></summary><p>{p.description}</p></details>}
       <div className="hrTags">{p.skills.slice(0,3).map(s=><span key={s}>{s}</span>)}
        {p.skills.length>3&&<details className="cbFold"><summary>Ещё {p.skills.length-3}<ChevronDown size={14}/></summary>
         <div className="hrTags">{p.skills.slice(3).map(s=><span key={s}>{s}</span>)}</div></details>}</div>
       <div className="hrActions">
        {p.kind==='event'&&p.id&&p.active&&p.start&&p.end&&p.start<=now()&&p.end>=now()&&<button type="button" className="cbAction" data-testid="room-qr" onClick={()=>setRoom(p)}><QrCode size={16}/> QR для зала</button>}
        {recruiting(p)&&active(p)&&<button className="cbLink" disabled={busy} onClick={()=>{enter('Кандидаты');chooseOffer(p.id!)}}><UsersRound size={16}/>Подобрать кандидатов</button>}
        <button className="cbLink" disabled={busy} onClick={()=>edit(p)}><PenLine size={15}/>Изменить</button>
        <button className="cbLink" disabled={busy} onClick={()=>run(async()=>{
         const updated=await request<Post>('/hr/catalog/visibility',token,{id:p.id,version:p.version,active:!p.active})
         replace(updated);info(updated.active?'Публикация доступна.':'Запись снята с публикации.')
        })}>{p.active?'Снять с публикации':'Опубликовать'}</button>
       </div>
      </article>)}</div></>:<>
      <h2>{current?.title|| (favorites?'Избранные':section==='Приглашения'?'По приглашениям':'Открытые профили')} <span aria-live="polite">{searching?'…':searchError?'':visible.length}</span></h2>
      {catalog.demo&&section==='Кандидаты'&&<div className="hrDemo">
        <p>Студенты основной площадки видны по основному ключу. Для проверки выберите направление в новой вкладке и разрешите просмотр в «Мой кабинет» → «Доступ».</p>
        <button type="button" className="cbAction" disabled={busy} onClick={()=>run(async()=>{
          await openDemoStudent(token)
          if(filtered)enter('Кандидаты')
        })}>
          <Plus size={16}/>Добавить тестового студента
        </button>
      </div>}
      {searchError&&<p role="alert" className="cbError">{searchError}</p>}
      {!!results.skills.length&&<div className="hrTags">{results.skills.map(s=><span key={s}>{s}</span>)}</div>}
      {!searching&&!searchError&&!visible.length&&<div className="hrEmpty"><UsersRound size={30}/><h3>{filtered?'Совпадений пока нет':section==='Приглашения'?'Пока нет приглашений':'Нет открытых профилей'}</h3>
       <p>{filtered?'Попробуйте убрать фильтр.':section==='Приглашения'?'Пригласите студента из раздела «Кандидаты».':'Студенту нужно сохранить карту с выбранным направлением и разрешить просмотр в разделе «Мой кабинет» → «Доступ».'}</p>
       {filtered&&<button className="cbLink" onClick={()=>enter(section)}>Сбросить фильтры</button>}</div>}
      {!searching&&<div className="hrCards">
       {visible.slice(0,page).map(p=><article key={p.id} className="hrPerson">
        <div className="cbLine">{avatar(p)}{starred(p)}</div>
        <button className="hrName" onClick={()=>expand(p.id)}><small>{id(p)}</small><b>{p.role}<ChevronRight size={16}/></b></button>
        <div className="hrSummary">
         {p.work_format&&<small>{p.work_format}</small>}
         {results.skills.length>0?<strong>{coverage(p)}</strong>:
          <strong>{p.skills.length?'Решено в примерке · '+p.skills.length:'Без решённых заданий'}</strong>}
         {progress(p)}
        </div>
        {p.applications.length>0&&<button type="button" className="cbLink" onClick={()=>expand(p.id)}>Заявки · {p.applications.length}<ChevronRight size={16}/></button>}
        {section==='Приглашения'?p.invites.map(inv=><div key={inv.id}><strong>{inv.title||inv.topic}</strong><small>{status[inv.status]}</small>
          {inv.demo_contact&&<small>Демо · {inv.demo_contact}</small>}</div>):invitation(p,topics[0])}
       </article>)}
      </div>}
     </>}
     {(cats?items.length:visible.length)>page&&<button type="button" className="cbLink" onClick={()=>show(page+6)}>Показать ещё {Math.min(6,(cats?items.length:visible.length)-page)}<ChevronDown size={15}/></button>}
    </section>
   </div>
   {room?.id&&<Sheet title="Отметка в зале" close={()=>setRoom(undefined)}><RoomDisplay token={token} id={room.id}/></Sheet>}
   {editor&&<Editor post={editor} catalog={catalog} token={token} close={()=>edit(undefined)} save={p=>{replace(p);edit(undefined);choose('');show(6);info('Опубликовано. Запись появилась в подборе.')}}/>}
   {candidate&&<Sheet title={id(candidate)} close={()=>{expand('');info('');warn('')}}>
     <div className="cbLine">{avatar(candidate)}<h3>{candidate.role}</h3>{starred(candidate)}</div>
     {candidate.work_format&&<p>Предпочтение · {candidate.work_format}</p>}
     {!!candidate.portfolio?.length&&<details className="cbFold" data-testid="hr-portfolio">
       <summary>Портфолио · {candidate.portfolio.length}<ChevronDown size={16}/></summary>
       {candidate.portfolio.map((item,index)=><div className="cbBlock" key={index}><Work item={item}/></div>)}
     </details>}
     {current&&<p>{current.title}</p>}
     {results.skills.length>0&&<div className="cbKey">
       <strong>Решено в примерке · {count(candidate)} из {results.skills.length}</strong>
       <small>Процент показывает долю навыков из запроса с верным решением.</small>
       {results.skills.map(s=><div className="cbLine" key={s}>{s}<small>{candidate.skills.includes(s)?'Есть решение':candidate.studying.includes(s)?'В плане':'Нет данных'}</small></div>)}
     </div>}
     <div className="cbNumbers">
      <div className="hrSummary"><h3>Практика</h3><p>{candidate.skills.join(' · ')||'Нет решённых заданий'}</p></div>
      <div className="hrSummary"><h3>В плане</h3><p>{candidate.studying.join(' · ')||'По каждому навыку есть решение'}</p></div>
     </div>
     <details className="cbFold"><summary>История развития<ChevronDown size={16}/></summary>
      <div className="cbGroup">{progress(candidate)}
       {candidate.progress.map((v,i)=><div key={i} className="cbLine"><small>{dates(v.when)} · {v.role}</small><strong>{v.done}/{v.total}</strong></div>)}
      </div>
     </details>
     {!!candidate.applications.length&&<section className="cbBlock"><h3>Заявки</h3>{decision(candidate)}</section>}
     <section className="cbBlock"><h3>Пригласить</h3>
      <div className="cbTopics">{topics.map(topic=>invitation(candidate,topic))}</div>
     </section>
     {candidate.invites.filter(i=>i.demo_contact).map(i=><div className="cbKey" key={i.id}>
       <strong>{i.title||i.topic}</strong><small>Открыт демо-контакт</small><span>{i.demo_contact}</span>
       <button className="cbLink" onClick={()=>run(async()=>{await navigator.clipboard.writeText(i.demo_contact!);info('Скопировано.')})}><Copy size={14}/>Копировать</button>
     </div>)}
     {feedback}
   </Sheet>}
  </>}
 </main>
}
