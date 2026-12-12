import {createPortal} from 'react-dom'
import {useEffect,useRef,useState} from 'react'
import {ArrowUp,ArrowUpRight,Check,ChevronRight,FileUp,MessagesSquare,Presentation,RotateCcw,X,Ellipsis,Layers,UserRound,ArrowLeft,ChevronDown,BookOpen,CalendarClock,ListChecks,BriefcaseBusiness,Bell,MoveUpRight,Route,Mic2,Scale} from 'lucide-react'
import type {Item,Journey,Plan,Track,ScheduleEvent} from './api'
import {planRequest,sensitive} from './api'
import Voice from './Voice'
import {Sheet} from './GalleryUI'

type LinkItem=Pick<Item,'id'|'url'|'title'>&{kind?:string,reason?:string,explore?:boolean}
type Suggestion={label:string,plan:Plan,track_id:string}
type Origin={engine?:'local'|'gigachat'|'qwen',fallback?:boolean}
type Chat=Origin&{role:'user'|'assistant',text:string,items?:LinkItem[]}
type Reply=Origin&{answer:string,items:LinkItem[],proposal?:Suggestion,track_id:string,action?:'scene'|'rehearse'}
type Feed={materials:LinkItem[],events:ScheduleEvent[],opportunities?:LinkItem[]}
type Feedback={proposal:Suggestion,feedback:{correct:boolean,why:string}[],focus:string[]}
export type Tab='jobs'|'mentor'|'feed'|'consult'|'test'|'pace'
type Props={onPractice:(track:Track)=>void,onLife?:()=>void,nav:HTMLDivElement|null,overview:()=>void,profile:()=>void,journey:Journey,save:(j:Journey)=>void,track:Track,download:(type:'map.pptx'|'resume.pdf')=>void,refresh:()=>void}
const labels:Record<Tab,string>={jobs:'Стажировки и вакансии',mentor:'Обсудить карту',feed:'Подборка на сегодня',consult:'Для консультанта',test:'Разбор и мини-тест',pace:'Настроить темп'}
const presets=['Как попасть на собеседование?','Сравни направления','Только стажировки']
function nextQuestions(messages:Chat[],paused?:boolean){
 if(paused)return ['Возобновить план']
 const assistant=messages.at(-1)?.text??''
 const prior=messages.at(-2)?.text??''
 if(assistant.startsWith('Не нашёл совпадения.'))return assistant.includes('видео, статья')?['Видео','Статья']:[]
 if(/пример отклика|шаблон письма|пример сообщения|пробный вопрос/i.test(assistant)&&assistant.endsWith('?'))
   return ['Да, давай','А если нет опыта?','Только стажировки']
 if(/собеседован|отклик|ваканс|резюме|портфолио/i.test(prior+' '+assistant))
   return ['Что показать в портфолио?','Как оформить резюме?','А если нет опыта?'].filter(x=>x!==prior)
 return presets.filter(x=>x!==prior)
}
const destinations=[
 {id:'mentor',label:'Диалог',test:'ask',Icon:MessagesSquare},
 {id:'feed',label:'Материалы',test:'feed',Icon:Layers},
 {id:'jobs',label:'Вакансии',test:'jobs',Icon:BriefcaseBusiness},
 {id:'pace',label:labels.pace,test:'pace',Icon:CalendarClock},
 {id:'test',label:labels.test,test:'test',Icon:ListChecks},
 {id:'consult',label:labels.consult,test:'consult',Icon:BookOpen}
] as const
function MessageBody({message:x,latest}:{message:Chat,latest:boolean}){
 const split=x.text.length>195?x.text.slice(0,170).match(/^([\s\S]{60,}[.!?])\s/)?.[1]:undefined
 const follow=split?x.text.slice(split.length).match(/[^.!?\n]+\?$/)?.[0].trim():undefined
 const more=split?x.text.slice(split.length,follow?-follow.length:undefined).trim():''
 const links=x.items??[]
 const source=x.engine==='gigachat'?'GigaChat':x.engine==='qwen'?'Qwen':x.fallback?'Резервный ответ по карте':'Ответ по карте'
 if(x.role==='user')return <p>{x.text}</p>
 return <>
  {x.engine&&<small className="answerSource">{source}</small>}
  <p>{split||x.text}</p>
  {more?<details className="readAnswer"><summary>{links.length?'Подробнее и ссылки':'Подробнее'} <ChevronDown size={16}/></summary>
    <p>{more}</p>{!!links.length&&<Links items={links}/> }
   </details>:!!links.length&&(links.length===1&&latest?<Links items={links}/>:<details className="chatMaterials"><summary>Ссылки · {links.length} <ChevronDown size={16}/></summary><Links items={links}/></details>)}
  {follow&&<p className="chatFollow">{follow}</p>}
 </>
}
function Links({items}:{items:LinkItem[]}){
 return <div>{items.map(i=><a target="_blank" rel="noopener noreferrer" key={i.id} className="mLink" href={i.url}>
  <span>{i.reason&&<small>{i.reason}</small>}{i.title}</span><ArrowUpRight size={17}/></a>)}</div>
}

export function Resume({onApply}:{onApply:(s:string)=>void}){
 const [skills,show]=useState<string[]>([])
 const [pick,choose]=useState<string[]>([])
 const [info,note]=useState('')
 const [loading,setLoading]=useState(false)
 async function read(file:File){
   show([]);choose([])
   if(file.size>3145728){note('Выбери файл до 3 МБ.');return}
   setLoading(true)
   try{
    const fmt=(file.name.split('.').pop()||'').toLowerCase()
    const res=await fetch('/api/v1/resume/skills?format='+encodeURIComponent(fmt),{method:'POST',body:file,signal:AbortSignal.timeout(16000)})
    const data=await res.json()
    if(!res.ok){note(data.detail);return}
    show(data.skills);choose(data.skills)
    note(data.skills.length?'Оставь только навыки, которые действительно применял.':'Знакомых навыков в тексте не нашлось. Расскажи об опыте в беседе.')
   }catch{note('Не удалось прочитать файл. Расскажи об опыте в беседе.')}
   finally{setLoading(false)}
 }
 return <details className="mResume"><summary><FileUp size={17}/>Добавить опыт из резюме</summary>
   <p>Понадобится обезличенный файл PDF, DOCX или TXT до 3 МБ. Сервер выделит навыки без записи файла на диск и без передачи модели.</p>
   <label className="mPicker">{loading?'Читаем…':'Выбрать файл'}<input type="file" aria-label="Резюме" accept=".docx,.txt,.pdf" disabled={loading} onChange={ev=>{const file=ev.target.files?.[0];ev.target.value='';if(file)void read(file)}}/></label>
   <p role="status">{info}</p>
   {!!skills.length&&<><div className="mPills">{skills.map(x=><button type="button" key={x} aria-pressed={pick.includes(x)} onClick={()=>choose(pick.includes(x)?pick.filter(y=>y!==x):[...pick,x])}>{x}</button>)}</div>
   <button className="link" type="button" disabled={!pick.length} onClick={()=>{onApply('Применял в проектах — '+pick.join(', '));show([]);note('Навыки добавлены. Их можно исправить перед подбором.')}}>Учесть в профиле</button></>}
 </details>
}

export default function Mentor({nav,onScene,onPractice,onLife,overview,profile,journey:j,track:t,save,download,refresh}:Props&{onScene:(track:Track)=>void}){
 const {plan}=j
 const onPracticeFor=(role:Track)=>{modal.current?.close();setMore(false);requestAnimationFrame(()=>onPractice(role))}
 const startPractice=()=>onPracticeFor(t)
 const openLife=()=>{modal.current?.close();setMore(false);if(onLife)requestAnimationFrame(onLife)}
 const current=useRef(j)
 current.current=j
 const active=useRef(false)
 useEffect(()=>{active.current=true;return ()=>{active.current=false}},[])
 const question=useRef<HTMLTextAreaElement>(null)
 const [visibleDialog,setVisibleDialog]=useState(false)
 const modal=useRef<HTMLDialogElement>(null)
 const tail=useRef<HTMLDivElement>(null)
 const [more,setMore]=useState(false)
 const [count,display]=useState(2)
 useEffect(()=>{
   const resize=()=>{
     const size=window.innerWidth/(parseFloat(getComputedStyle(document.documentElement).fontSize)/16)
     display(size>=1200?3:size>=980?2:size>=690&&size<920?3:1)
   }
   resize()
   const observer=new MutationObserver(resize)
   observer.observe(document.documentElement,{attributes:true,attributeFilter:['data-large','style']})
   window.addEventListener('resize',resize)
   return ()=>{window.removeEventListener('resize',resize);observer.disconnect()}
 },[])
 const [limit,showLimit]=useState(3)
 const [tab,go]=useState<Tab>('mentor')
 const [input,write]=useState('')
 const [messages,record]=useState<Chat[]>(()=>j.history?.[t.id]??[])
 const [pending,setPending]=useState<Suggestion>()
 const [error,warn]=useState('')
 const [busy,working]=useState(false)
 const [list,feed]=useState<Feed>()
 const [turn,setTurn]=useState(t.id)
 const [level,setLevel]=useState(t.hours??3)
 const [answers,answer]=useState<number[]>([])
 const [soft,quiz]=useState<{question:string,options:string[]}[]>([])
 const [feedback,grade]=useState<Feedback>()
 const [dictating,mic]=useState(false)
 const [hide,hideExplore]=useState(false)
 const [selectedKind,filter]=useState('')
 const done=j.done[t.id]??[]
 const played=j.played[t.id]??[]
 const mistakes=t.scene.filter((s,i)=>played[i]!==undefined&&!s.choices[played[i]]?.correct).map(x=>x.skill).filter(Boolean)
 useEffect(()=>{
   const el=modal.current
   if(!el?.open||!visibleDialog)return
   if(!busy&&!pending&&tab==='mentor'&&messages.at(-1)?.role==='assistant'){
     const last=Array.from(el.querySelectorAll('.mMessage.assistant')).at(-1)
     last?.scrollIntoView({block:'nearest'})
   }else if(tab==='mentor'||pending)tail.current?.scrollIntoView({block:'nearest'})
   else el.querySelector('.mScroll')?.scrollTo(0,0)
 },[messages,pending,busy,tab,visibleDialog])
 useEffect(()=>{
   if(visibleDialog&&tab==='mentor'&&window.matchMedia('(pointer:fine)').matches)question.current?.focus({preventScroll:true})
 },[visibleDialog,tab])
 const request=async(fn:()=>Promise<void>)=>{
   if(busy)return
   working(true);warn('')
   try{await fn()}catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Сервис временно недоступен. Попробуй ещё раз.')}
   finally{working(false)}
 }
 function open(next:Tab){
    setVisibleDialog(true);setMore(false);showLimit(3);go(next);setPending(undefined);grade(undefined);answer([]);warn('');modal.current?.showModal()
    if(next==='feed'||next==='jobs'){feed(undefined);void request(async()=>feed(await planRequest<Feed>('feed',plan,t.id,done)))}
    if(next==='test'&&!soft.length)void request(async()=>{
       const res=await fetch('/api/v1/skills/quick')
       if(!res.ok)throw Error('Проверка временно недоступна.')
       quiz(await res.json())
    })
 }
 function adjust(softAnswers:number[]=[],hours?:number){
   void request(async()=>{
     const r=await planRequest<Feedback>('adjust',plan,t.id,done,{soft:softAnswers,played,hours})
     grade(r);setPending(r.proposal)
   })
 }
 function ask(value:string){
   if(busy||!value.trim()||dictating)return
   const message=value.trim()
   if(sensitive(message)){warn('Убери личные сведения из вопроса.');return}
   const draft=input
   write('');setPending(undefined)
   record(old=>[...old,{role:'user',text:message}])
   void request(async()=>{
     let r:Reply
     try{r=await planRequest<Reply>('ask',plan,turn,j.done[turn]??[],{message,program_id:j.admission?.[turn],history:messages.slice(-8).map(({role,text})=>({role,text:text.slice(0,1600)}))})
     }catch(e){record(messages);write(draft||message);throw e}
     if(!active.current)return
     if(r.action&&modal.current?.open){
       const role=plan.tracks.find(x=>x.id===r.track_id)
       if(role){
         record(messages)
         if(r.action==='scene'){modal.current.close();requestAnimationFrame(()=>onScene(role))}
         else onPracticeFor(role)
         return
       }
     }
     const latest=current.current
     const recent:Chat[]=[...messages,{role:'user',text:message},{role:'assistant',text:r.answer,items:r.items,engine:r.engine,fallback:r.fallback}]
     record(recent.slice(-20))
     if(modal.current?.open&&window.matchMedia('(pointer:fine)').matches)question.current?.focus({preventScroll:true})
     if(!/[@]|\d{6}|паспорт|снилс|здоров|инвалид|диагноз|овз|забол|лечени/i.test(message)){
       const history={...latest.history,[t.id]:[...(latest.history?.[t.id]??[]),{role:'user' as const,text:message},{role:'assistant' as const,text:r.answer,engine:r.engine,fallback:r.fallback}].slice(-12)}
       save({...latest,history})
     }
     if(modal.current?.open)setPending(r.proposal)
     setTurn(r.track_id)
   })
 }
 function accept(){
    if(!pending)return
    const next:Journey={plan:pending.plan,admission:j.admission,legacyVisual:j.legacyVisual,selected:pending.track_id,done:{},played:{},history:j.history}
    for(const track of next.plan.tracks){
      if(j.done[track.id])next.done[track.id]=j.done[track.id].filter(id=>track.steps.some(s=>s.id===id))
      if(j.played[track.id])next.played[track.id]=j.played[track.id]
    }
    modal.current?.close();setPending(undefined);save(next)
 }
 const alternative=pending?.plan.tracks.find(x=>x.id===pending.track_id)
 const jobs=list?.opportunities?.filter(x=>x.kind!=='course')??[]
 const courses=list?.opportunities?.filter(x=>x.kind==='course')??[]
 const visible=list?.materials.filter(x=>(!hide||!x.explore)&&(!selectedKind||x.kind===selectedKind))??[]
 return <div className="mentor">
   {nav&&createPortal(<nav className="gNav" aria-label="Разделы карты">
    <button data-testid="all-roles" onClick={overview}><ArrowLeft/>Направления</button>
    <button data-testid="portrait" onClick={profile}><UserRound/>Профиль</button>
    {destinations.slice(0,count).map(({id,Icon,label,test})=><button key={id} data-testid={test} disabled={busy} onClick={()=>open(id)}><Icon/>{label}</button>)}
    <button aria-label="Ещё действия" data-testid="more" disabled={busy} onClick={()=>setMore(true)}><Ellipsis/><span>Ещё</span></button>
   </nav>,nav)}
   {more&&<Sheet title="Инструменты" close={()=>setMore(false)}><div className="gMenu">
     {onLife&&<button data-testid="life" onClick={openLife}><Bell/>{t.school_area||plan.portrait?.minor?'Подписки':'Результаты и подписки'}</button>}
     <button data-testid="menu-interview" onClick={startPractice}><Mic2/>Пробное собеседование</button>
     {destinations.slice(count).map(({id,Icon,label,test})=><button key={id} data-testid={test} onClick={()=>{setMore(false);requestAnimationFrame(()=>open(id))}}><Icon/>{label}</button>)}
   </div></Sheet>}
   <dialog className="mDialog" data-tab={tab} ref={modal} aria-label={labels[tab]} onClose={()=>{setVisibleDialog(false);mic(false);setPending(undefined);grade(undefined)}}>
    <div className="mTop"><div><span>{tab==='mentor'?plan.tracks.find(x=>x.id===turn)?.title??t.title:t.title}</span><h2>{labels[tab]}</h2></div>
      <button className="iconBtn" aria-label="Закрыть панель" onClick={()=>modal.current?.close()}><X/></button></div>
    <div className="mScroll">
    {tab==='mentor'&&<>
      {!messages.length&&!busy&&<div className="chatPrompts">
       <h3>С чего начнём?</h3>
       <button className="actionTile" disabled={dictating} onClick={()=>ask(t.paused?'Возобновить план':'Какой мой следующий шаг?')}><Route size={19}/><span>{t.paused?'Возобновить план':'Разобрать следующий шаг'}</span><MoveUpRight size={17}/></button>
       <button className="actionTile" data-testid="chat-interview" disabled={dictating} onClick={startPractice}><Mic2 size={19}/><span>Пройти собеседование</span><ChevronRight size={17}/></button>
       <button className="actionTile" disabled={dictating} onClick={()=>ask(t.school_area?'Какие вузы подходят для поступления?':'Сравни направления')}><Scale size={19}/><span>{t.school_area?'Узнать о поступлении':'Сравнить направления'}</span><MoveUpRight size={17}/></button>
      </div>}
      <div role="log" aria-live="polite">{messages.map((x,i)=><div className={'mMessage '+x.role} key={i}>
        <MessageBody message={x} latest={i===messages.length-1}/>
      </div>)}</div>
      {messages.length>0&&!pending&&!busy&&<div className="mPills chatNext">{nextQuestions(messages,t.paused).slice(0,2).map(x=><button key={x} disabled={dictating} onClick={()=>ask(x)}>{x}<ArrowUp size={14}/></button>)}</div>}
    </>}
    {tab==='pace'&&<>
       <p>Сколько часов в неделю получится выделить на практику?</p>
       <div className="mPills">{[1,2,3,5,8].map(x=><button key={x} aria-pressed={level===x} onClick={()=>{setLevel(x);setPending(undefined)}}>{x} ч</button>)}</div>
       <details><summary>Как считаются сроки <ChevronDown size={16}/></summary><p>По часу на задание. Сроки считаем с сегодняшнего дня по времени Екатеринбурга. Длительность самих материалов неизвестна.</p></details>
       {!pending&&<button className="send" disabled={busy||done.length===t.steps.length} onClick={()=>adjust([],level)}>Показать новый план</button>}
       {done.length===t.steps.length&&<p>Пока нет шагов для перераспределения.</p>}
       {!pending&&<button type="button" className="gText pausePlan" disabled={busy} onClick={()=>request(async()=>{
          const r=await planRequest<Reply>('ask',plan,t.id,done,{message:t.paused?'Возобновить план':'Взять паузу'})
          if(r.proposal)setPending(r.proposal)
          else warn(r.answer)
       })}>{t.paused?'Возобновить план':'Взять паузу'}</button>}
    </>}
    {tab==='consult'&&<>
      <h3>Основания выбора</h3>
      <p>{plan.portrait?.signals.join(' · ')||'Интересы стоит уточнить на встрече.'}</p>
      {plan.tracks.map(r=><section className="mRole" key={r.id}>
        <h3>{r.title}</h3><p>{r.why}</p>
        {r.lab&&<p>В практикуме верно {r.lab.score} из {r.lab.total}. {r.lab.advice}</p>}
        <div className="mGraph">{r.skills.map(s=><div key={s.name}><i className={/решено|пример/i.test(s.status)?'known':''}/><span>{s.name}</span><small>{s.status}</small></div>)}</div>
        <p>Вопрос для встречи — какой пример работы поможет проверить навык «{r.skills.find(x=>x.status!=='Есть пример')?.name??r.skills[0]?.name}»?</p>
      </section>)}
      <div className="mTools"><button data-testid="pptx" className="send" onClick={()=>{modal.current?.close();download('map.pptx')}}><Presentation size={18}/>Скачать PPTX</button>
      <button data-testid="resume" className="link" onClick={()=>{modal.current?.close();download('resume.pdf')}}>Резюме без контактов · PDF</button></div>
    </>}
    {tab==='jobs'&&list&&<>
       {onLife&&<button className="softAction" onClick={openLife}><Bell size={16}/>Подписки и результаты</button>}
       {jobs.length?<><Links items={jobs.slice(0,limit)}/>
         {jobs.length>limit&&<button className="gText" onClick={()=>showLimit(n=>n+2)}>Показать ещё {Math.min(2,jobs.length-limit)}</button>}</>:
        <p>{t.paused?'Подборка на паузе.':'Сейчас нет подходящих открытых вакансий и стажировок.'}</p>}
    </>}
    {tab==='feed'&&list&&<>
       {t.paused?<p>Подборка на паузе. Напиши наставнику «Возобновить план».</p>:<>
        <div className="mPills">{['','Видео','Статья','Аудио'].map(x=><button key={x} aria-pressed={selectedKind===x} onClick={()=>filter(x)}>{x||'Все форматы'}</button>)}</div>
        {!!list.materials.find(x=>x.explore)&&<button className="link" onClick={()=>hideExplore(!hide)}>{hide?'Вернуть смежные роли':'Скрыть смежные роли'}</button>}
        {visible.length?<><Links items={visible.slice(0,limit)}/>{visible.length>limit&&<button className="gText" onClick={()=>showLimit(n=>n+2)}>Показать ещё {Math.min(visible.length-limit,2)}</button>}</>:<p>Новых материалов такого формата пока нет.</p>}
        {!!courses.length&&<details><summary>Курсы<ChevronDown size={18}/></summary><Links items={courses}/></details>}
        {!!list.events.length&&<details><summary>Ближайшие события<ChevronDown size={18}/></summary><Links items={list.events.map(x=>({...x,reason:new Date(x.start+'T12:00:00').toLocaleDateString('ru-RU')}))}/></details>}
       </>}
    </>}
    {tab==='test'&&<>
      {played.length>0&&<div className="mExercise">
        <h3>По итогам примерки</h3><p>{mistakes.length?'Предлагаю начать с тем, на которых возникли трудности — '+mistakes.join(', ')+'.':'Учту правильные решения в профиле навыков.'}</p>
        {!feedback&&<button className="link" disabled={busy} onClick={()=>adjust()}>Учесть решения в плане <ChevronRight size={16}/></button>}
      </div>}
      {!feedback&&soft.length>0&&<><h3>Общение в команде · {Math.min(3,answers.length+1)} из 3</h3>
       {answers.length<3?<><p>{soft[answers.length].question}</p>
       {soft[answers.length].options.map((s,i)=><button className="mChoice" key={s} onClick={()=>{
         const a=[...answers,i];answer(a);if(a.length===3)adjust(a)
       }}>{s}</button>)}</>:!busy&&<button className="link" onClick={()=>adjust(answers)}>Проверить ответы</button>}</>}
      {feedback?.feedback.map((x,i)=><p key={i}><strong>{x.correct?'Верно. ':'Стоит пересмотреть. '}</strong>{x.why}</p>)}
      {alternative?.exercise&&<p>{alternative.exercise}</p>}
    </>}
    {pending&&alternative&&<section className="mProposal" data-testid="proposal">
       <h3>{alternative.title}</h3>
       <p>{alternative.paused?'Пауза до твоего возвращения':alternative.advice}</p>
       {alternative.steps.map((s,i)=><div key={s.id}>{j.done[alternative.id]?.includes(s.id)?'✓ ':s.week&&!alternative.paused?'Неделя '+s.week+(s.due?' до '+s.due.split('-').reverse().join('.'):'')+' · ':i+1+'. '}{s.title}</div>)}
       <div className="mTools"><button data-testid="accept-change" className="send" onClick={accept}><Check size={17}/>{pending.label}</button>
       <button className="minor" onClick={()=>{setPending(undefined);if(tab==='test')modal.current?.close()}}>Оставить как есть</button></div>
    </section>}
    {busy&&<p role="status">Сверяю с картой…</p>}
    {error&&<div className="error" role="alert">{error}{error.includes('Обнови')&&<button className="link" onClick={()=>{modal.current?.close();refresh()}}><RotateCcw size={16}/>Обновить</button>}</div>}
    <div ref={tail}/>
    </div>
    {visibleDialog&&tab==='mentor'&&<form className="mCompose gComposer" onSubmit={e=>{e.preventDefault();ask(input)}}>
      <textarea ref={question} readOnly={busy} rows={1} placeholder="Задай вопрос о карте" aria-label="Вопрос наставнику" maxLength={700} value={input} onChange={e=>{warn('');write(e.target.value)}}
       onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();ask(input)}}}/>
      <Voice disabled={busy||input.length>=700} onActive={mic} onText={x=>write(old=>(old+' '+x).trim().slice(0,700))}/>
        <button className="gSend" disabled={!input.trim()||busy||dictating} aria-label="Спросить наставника"><ArrowUp size={19}/></button>
    </form>}
   </dialog>
 </div>
}
