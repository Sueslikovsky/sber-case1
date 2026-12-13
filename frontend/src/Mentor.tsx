import {demoHeaders} from './demoStudent'
import {createPortal} from 'react-dom'
import {useEffect,useImperativeHandle,useLayoutEffect,useRef,useState,type Ref} from 'react'
import {ArrowUp,ArrowUpRight,Check,Copy,ChevronRight,FileUp,MessagesSquare,Presentation,RotateCcw,X,Ellipsis,Layers,UserRound,ArrowLeft,ChevronDown,BookOpen,CalendarClock,ListChecks,BriefcaseBusiness,Bell,Route,Mic2,Scale} from 'lucide-react'
import type {Item,Journey,Plan,Track,ScheduleEvent} from './api'
import {planRequest,sensitive} from './api'
import Voice from './Voice'
import {Sheet} from './GalleryUI'
import Vacancy from './Vacancy'

type LinkItem=Pick<Item,'id'|'url'|'title'>&{kind?:string,reason?:string,explore?:boolean}
type Estimate=import('./Insight').Estimate
type Signal={level:Estimate,skill:string,label:string}
type TopicKind='material'|'event'|'offer'
type Topic={id:string,title:string,type:TopicKind}
export type MentorHandle={discuss:(item:Pick<Item,'id'|'title'>,type:TopicKind)=>void}
type Suggestion={label:string,plan:Plan,track_id:string}
const fallbackReasons={
 network:'Нет связи с GigaChat',
 timeout:'GigaChat не успел ответить',
 quota:'Достигнут лимит запросов или токенов',
 authorization:'Не удалось войти в GigaChat',
 validation:'Ответ GigaChat не прошёл проверку',
 unavailable:'GigaChat временно недоступен'
}
type Origin={engine?:'local'|'gigachat'|'qwen',fallback?:boolean,fallback_reason?:keyof typeof fallbackReasons}
type Chat=Origin&{signal?:Signal,role:'user'|'assistant',text:string,items?:LinkItem[]}
type Reply=Origin&{signal?:Signal,answer:string,items:LinkItem[],proposal?:Suggestion,track_id:string,action?:'scene'|'rehearse',status?:string}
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
 if(assistant.includes('```python'))return ['Объясни по шагам','Как проверить результат?']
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
function CodeBlock({code,language}:{code:string,language:string}){
 const content=useRef<HTMLElement>(null)
 const [status,setStatus]=useState<'ready'|'copied'|'selected'|'manual'>('ready')
 useEffect(()=>{
   if(status==='ready')return
   const timer=window.setTimeout(()=>setStatus('ready'),status==='copied'?2500:7000)
   return ()=>window.clearTimeout(timer)
 },[status])
 async function copy(){
   try{
     await navigator.clipboard.writeText(code)
     setStatus('copied')
   }catch{
     // Clipboard access may be disabled in an embedded or non-HTTPS page.
     const selection=window.getSelection()
     if(!selection||!content.current){setStatus('manual');return}
     const range=document.createRange()
     range.selectNodeContents(content.current)
     selection.removeAllRanges()
     selection.addRange(range)
     setStatus(selection.toString()?'selected':'manual')
   }
 }
 return <div className="mentorCode">
   <div className="mentorCodeBar">
     <span>{language||'Код'}</span>
     <button type="button" aria-label={('Копировать код '+language).trim()} onClick={copy}>
       {status==='copied'?<Check size={16} aria-hidden="true"/>:<Copy size={16} aria-hidden="true"/>}
       <span aria-live="polite">{status==='copied'?'Скопировано':'Копировать'}</span>
     </button>
   </div>
   {(status==='selected'||status==='manual')&&<small role="status">{status==='selected'?'Код выделен. Скопируй его вручную.':'Выдели и скопируй код вручную.'}</small>}
   <pre dir="ltr"><code ref={content}>{code}</code></pre>
 </div>
}

function AnswerText({text}:{text:string}){
 // Only fenced code has special formatting. Both code and prose stay React text nodes.
 return text.split('```').map((part,i)=>{
   if(i%2===0)return part.trim()?<p key={i}>{part.trim()}</p>:null
   const header=part.match(/^[ \t]*([\w.+#-]{1,32})?[ \t]*\r?\n/)
   const tag=header?.[1]??''
   const language=/^py(?:thon)?3?$/i.test(tag)?'Python':tag
   const code=part.slice(header?.[0].length??0).replace(/\r?\n[ \t]*$/,'')
   return code?<CodeBlock key={i} code={code} language={language}/>:null
 })
}

function MessageBody({message:x,latest}:{message:Chat,latest:boolean}){
 if(x.role==='user')return <p>{x.text}</p>
 const compact=(!x.engine||x.engine==='local')&&!x.text.includes('```')
 const split=compact&&x.text.length>195?x.text.slice(0,170).match(/^([\s\S]{60,}[.!?])\s/)?.[1]:undefined
 const follow=split?x.text.slice(split.length).match(/[^.!?\n]+\?$/)?.[0].trim():undefined
 const more=split?x.text.slice(split.length,follow?-follow.length:undefined).trim():''
 const links=x.items??[]
 const reason=x.fallback_reason&&fallbackReasons[x.fallback_reason]
 const source=x.fallback?['Резервный ответ по карте',reason].filter(Boolean).join(' · '):
   x.engine==='gigachat'?'GigaChat':x.engine==='qwen'?'Qwen':'Ответ по карте'
 return <>
  {(x.engine||x.fallback)&&<small className="answerSource">{source}</small>}
  <AnswerText text={split||x.text}/>
  {more?<details className="readAnswer"><summary>{links.length?'Подробнее и ссылки':'Подробнее'} <ChevronDown size={16}/></summary>
    <p>{more}</p>{!!links.length&&<Links items={links}/> }
   </details>:!!links.length&&(links.length===1&&latest?<Links items={links}/>:<details className="chatMaterials"><summary>Ссылки · {links.length} <ChevronDown size={16}/></summary><Links items={links}/></details>)}
  {follow&&<p className="chatFollow">{follow}</p>}
 </>
}
function Links({items,discuss}:{items:LinkItem[],discuss?:(item:LinkItem)=>void}){
 return <div>{items.map(i=><div key={i.id} className={discuss?'discussLink':undefined}>
   <a target="_blank" rel="noopener noreferrer" className="mLink" href={i.url}>
    <span>{i.reason&&<small>{i.reason}</small>}{i.title}</span><ArrowUpRight size={17}/></a>
   {discuss&&<button type="button" className="softAction" data-testid="feed-discuss" onClick={()=>discuss(i)} aria-label={'Обсудить «'+i.title+'»'} title="Обсудить с наставником"><MessagesSquare size={18}/></button>}
  </div>)}</div>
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
    const res=await fetch('/api/v1/resume/skills?format='+encodeURIComponent(fmt),{method:'POST',headers:demoHeaders(),body:file,signal:AbortSignal.timeout(16000)})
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

export default function Mentor({ref,nav,onScene,onPractice,onLife,overview,profile,journey:j,track:t,save,download,refresh,onFocus,onTopic,onEstimate}:Props&{onTopic:(id?:string)=>void,onEstimate:(s:Track['skills'][number],level:Estimate)=>void,onScene:(track:Track)=>void,ref?:Ref<MentorHandle>,onFocus:(s:Track['skills'][number])=>void}){
 const {plan}=j
 const onPracticeFor=(role:Track)=>{modal.current?.close();setMore(false);requestAnimationFrame(()=>onPractice(role))}
 const startPractice=()=>onPracticeFor(t)
 const openLife=()=>{modal.current?.close();setMore(false);if(onLife)requestAnimationFrame(onLife)}
 const current=useRef(j)
 current.current=j
 const active=useRef(false)
 useEffect(()=>{active.current=true;return ()=>{active.current=false}},[])
 const question=useRef<HTMLTextAreaElement>(null)
 const [tab,go]=useState<Tab>('mentor')
 const [visibleDialog,setVisibleDialog]=useState(false)
 const [cloud,setCloud]=useState(false)
 const [shareQuestion,setShareQuestion]=useState(false)
 const canUseCloud=!t.school_area&&!plan.portrait?.minor
 const canShare=canUseCloud&&cloud&&plan.portrait?.minor===false
 useEffect(()=>{
   if(!visibleDialog||tab!=='mentor'||!canUseCloud)return
   const controller=new AbortController()
   fetch('/api/health',{cache:'no-store',signal:controller.signal})
     .then(res=>res.ok?res.json():null)
     .then(data=>{if(!controller.signal.aborted)setCloud(data?.mode==='gigachat')})
     .catch(()=>{if(!controller.signal.aborted)setCloud(false)})
   return ()=>controller.abort()
 },[tab,visibleDialog,canUseCloud])
 const modal=useRef<HTMLDialogElement>(null)
 const scroll=useRef<HTMLDivElement>(null)
 const [more,setMore]=useState(false)
 const [count,display]=useState(2)
 useLayoutEffect(()=>{
   const resize=()=>{
     // Only the two-row header gives navigation the entire viewport width.
     const separate=window.matchMedia('(max-width:919px)').matches
     const size=window.innerWidth/(parseFloat(getComputedStyle(document.documentElement).fontSize)/16)
     display(separate?(size>=690?3:size>=560?2:1):(size>=1200?3:size>=980?2:1))
   }
   resize()
   const observer=new MutationObserver(resize)
   observer.observe(document.documentElement,{attributes:true,attributeFilter:['data-large','style']})
   window.addEventListener('resize',resize)
   return ()=>{window.removeEventListener('resize',resize);observer.disconnect()}
 },[])
 const [limit,showLimit]=useState(3)
 const [input,write]=useState('')
 const [context,attach]=useState<Topic>()
 useEffect(()=>onTopic(context?.type==='material'?context.id:undefined),[context,onTopic])
 const retry=useRef<{payload:string,id:string} | null>(null)
 const [contextAnswered,answered]=useState(false)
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
 useImperativeHandle(ref,()=>({discuss}))
 useEffect(()=>{
   if(j.openChat){
     record(j.history?.[t.id]??[]);setTurn(t.id);write('');attach(undefined);retry.current=null
     save({...j,openChat:false})
     open('mentor')
   }
 },[j.openChat])
 function discuss(item:Pick<Item,'id'|'title'>,type:TopicKind){
   if(busy)return
   setTurn(t.id);answered(false);attach({id:item.id,title:item.title,type})
   write(type==='event'?'Как подготовиться к этому событию?':type==='offer'?'Почему мне подходит это предложение?':'Как применить это на практике?')
   open('mentor')
   requestAnimationFrame(()=>{question.current?.focus();question.current?.select()})
 }
 function detach(){
   attach(undefined)
   if(!contextAnswered)write('')
   answered(false);warn('')
 }
 const played=j.played[t.id]??[]
 const mistakes=t.scene.filter((s,i)=>played[i]!==undefined&&!s.choices[played[i]]?.correct).map(x=>x.skill).filter(Boolean)
 useLayoutEffect(()=>{
   const list=scroll.current
   if(!list||!modal.current?.open||!visibleDialog)return
   const reply=tab==='mentor'&&messages.at(-1)?.role==='assistant'
   if(pending||error||(busy&&tab==='mentor'))list.scrollTop=list.scrollHeight
   else if(reply){
     // Include quick replies when they fit, but never skip the start of a long answer.
     const last=list.querySelector('.mMessage.assistant:last-child')
     if(last)list.scrollTop+=last.getBoundingClientRect().top-list.getBoundingClientRect().top-10
   }else list.scrollTop=0
 },[messages,pending,busy,error,tab,visibleDialog])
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
    setVisibleDialog(true);setMore(false);showLimit(3);go(next);setPending(undefined);grade(undefined);answer([]);warn('')
    if(!modal.current?.open)modal.current?.showModal()
    if(next==='feed'||next==='jobs'){feed(undefined);void request(async()=>feed(await planRequest<Feed>('feed',plan,t.id,done)))}
    if(next==='test'&&!soft.length)void request(async()=>{
       const res=await fetch('/api/v1/skills/quick',{headers:demoHeaders()})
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
     // Turn accepts 1800 Unicode characters, including the text around a code sample.
     const extra={message,program_id:j.admission?.[turn],
       ...(canShare&&shareQuestion?{share_question:true}:{}),
       ...(context?{context_type:context.type,context_id:context.id}:{}),
       history:messages.slice(-8).map(({role,text})=>({role,text:Array.from(text).slice(0,1800).join('')}))}
     const payload=JSON.stringify([turn,j.done[turn],extra,document.documentElement.hasAttribute('data-simple')])
     if(retry.current?.payload!==payload)retry.current={payload,id:Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')}
     try{
       r=await planRequest<Reply>('ask',plan,turn,j.done[turn]??[],{...extra,client_message_id:retry.current.id})
       retry.current=null
       if(context)answered(true)
     }catch(e){record(messages);write(draft||message);throw e}
     if(!active.current)return
     if(r.status==='needs_question'&&modal.current?.open){
       record(messages);write(message);warn(r.answer)
       question.current?.focus({preventScroll:true})
       return
     }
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
     const response={role:'assistant' as const,text:r.answer,engine:r.engine,fallback:r.fallback,fallback_reason:r.fallback_reason}
     const recent:Chat[]=[...messages,{role:'user',text:message},{...response,items:r.items,signal:r.signal}]
     record(recent.slice(-20))
     if(modal.current?.open&&window.matchMedia('(pointer:fine)').matches)question.current?.focus({preventScroll:true})
     if(!sensitive(response.text)&&!/[@]|\d{6}|паспорт|снилс|здоров|инвалид|диагноз|овз|забол|лечени/i.test(message)){
       const history={...latest.history,[t.id]:[...(latest.history?.[t.id]??[]),{role:'user' as const,text:message},response].slice(-12)}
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
 const hint=messages.at(-1)?.signal
 const suggested=hint&&t.skills.find(s=>s.name===hint.skill)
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
   <dialog className="mDialog" data-tab={tab} ref={modal} aria-label={labels[tab]} onClose={()=>{setVisibleDialog(false);setShareQuestion(false);mic(false);setPending(undefined);grade(undefined);if(context)detach()}}>
    <div className="mTop"><div><span>{tab==='mentor'?plan.tracks.find(x=>x.id===turn)?.title??t.title:t.title}</span><h2>{tab==='mentor'&&canUseCloud&&cloud?'Диалог с GigaChat':labels[tab]}</h2></div>
      {tab==='mentor'&&!!messages.length&&<button type="button" className="gText newTopic" disabled={busy||dictating} title="Сохранить текущий диалог можно в кабинете" onClick={()=>{
        const history={...j.history};delete history[t.id]
        save({...j,history});record([]);attach(undefined);write('');answered(false);setPending(undefined);setTurn(t.id);warn('');retry.current=null
        question.current?.focus()
      }}>Новая тема</button>}
      <button className="iconBtn" aria-label="Закрыть панель" onClick={()=>modal.current?.close()}><X/></button></div>
    {tab==='mentor'&&canShare&&<button type="button" className="mentorShare" role="switch" aria-checked={shareQuestion}
      aria-label="Передавать текст вопроса в GigaChat" data-testid="mentor-direct" disabled={busy}
      onClick={()=>{setShareQuestion(value=>!value);warn('')}}>
      <span>Передавать текст вопроса в GigaChat
        <small>{shareQuestion?'До закрытия диалога, без переписки. Не вводи личные данные.':'Сейчас модель получает тему без текста вопроса.'}</small>
      </span><i aria-hidden="true"/>
    </button>}
    <div className="mScroll" ref={scroll}>
    {tab==='mentor'&&<>
      {!messages.length&&!busy&&!context&&<div className="chatPrompts">
       <h3>С чего начнём?</h3>
       <button className="actionTile" disabled={dictating} onClick={()=>ask(t.paused?'Возобновить план':'Какой мой следующий шаг?')}><Route size={19}/><span>{t.paused?'Возобновить план':'Разобрать следующий шаг'}</span><ArrowUp size={17}/></button>
       <button className="actionTile" data-testid="chat-interview" disabled={dictating} onClick={startPractice}><Mic2 size={19}/><span>Пройти собеседование</span><ChevronRight size={17}/></button>
       <button className="actionTile" disabled={dictating} onClick={()=>ask(t.school_area?'Какие вузы подходят для поступления?':'Сравни направления')}><Scale size={19}/><span>{t.school_area?'Узнать о поступлении':'Сравнить направления'}</span><ArrowUp size={17}/></button>
      </div>}
      <div role="log" aria-live="polite">{messages.map((x,i)=><div className={'mMessage '+x.role} key={i}>
        <MessageBody message={x} latest={i===messages.length-1}/>
      </div>)}</div>
      {hint&&suggested&&!pending&&!busy&&!context?<button type="button" className="chatHint" data-testid="chat-clarify"
         onClick={()=>{modal.current?.close();requestAnimationFrame(()=>onEstimate(suggested,hint.level))}}>
          <span><small>{hint.label}</small>Уточнить опыт · {hint.skill}</span><ChevronRight size={18}/>
        </button>:messages.length>0&&!pending&&!busy&&!context&&<div className="mPills chatNext">{nextQuestions(messages,t.paused).slice(0,2).map(x=><button key={x} disabled={dictating} onClick={()=>ask(x)}>{x}<ArrowUp size={14}/></button>)}</div>}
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
       {visibleDialog&&<Vacancy track={t} journey={j} offers={jobs} discuss={discuss}
         focus={skill=>{modal.current?.close();requestAnimationFrame(()=>onFocus(skill))}}/>}
    </>}
    {tab==='feed'&&list&&<>
       {t.paused?<p>Подборка на паузе. Напиши наставнику «Возобновить план».</p>:<>
        <div className="mPills">{['','Видео','Статья','Аудио'].map(x=><button key={x} aria-pressed={selectedKind===x} onClick={()=>filter(x)}>{x||'Все форматы'}</button>)}</div>
        {!!list.materials.find(x=>x.explore)&&<button className="link" onClick={()=>hideExplore(!hide)}>{hide?'Вернуть смежные роли':'Скрыть смежные роли'}</button>}
        {visible.length?<><Links items={visible.slice(0,limit)} discuss={item=>discuss(item,'material')}/>{visible.length>limit&&<button className="gText" onClick={()=>showLimit(n=>n+2)}>Показать ещё {Math.min(visible.length-limit,2)}</button>}</>:<p>Новых материалов такого формата пока нет.</p>}
        {!!courses.length&&<details><summary>Курсы<ChevronDown size={18}/></summary><Links items={courses} discuss={item=>discuss(item,'offer')}/></details>}
        {!!list.events.length&&<details><summary>Ближайшие события<ChevronDown size={18}/></summary><Links items={list.events.map(x=>({...x,reason:new Date(x.start+'T12:00:00').toLocaleDateString('ru-RU')}))} discuss={item=>discuss(item,'event')}/></details>}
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
    {busy&&<p role="status">{tab==='mentor'?'Готовлю ответ…':'Сверяю с картой…'}</p>}
    {error&&<div className="error" role="alert">{error}{error.includes('Обнови')&&<button className="link" onClick={()=>{modal.current?.close();refresh()}}><RotateCcw size={16}/>Обновить</button>}</div>}
    </div>
    {context&&visibleDialog&&tab==='mentor'&&<div className="attachedTopic" data-testid="dialog-topic">
      <span><small>{context.type==='event'?'Событие':context.type==='material'?'Материал':'Предложение'}</small>{context.title}</span>
      <button type="button" className="iconBtn" aria-label="Убрать тему" title="Убрать тему" disabled={busy} onClick={detach}><X size={17}/></button>
    </div>}
    {visibleDialog&&tab==='mentor'&&<form className="mCompose gComposer" onSubmit={e=>{e.preventDefault();ask(input)}}>
      <textarea ref={question} readOnly={busy} rows={1} placeholder="Твой вопрос" aria-label="Вопрос наставнику" maxLength={700} value={input} onChange={e=>{warn('');write(e.target.value)}}
       onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();ask(input)}}}/>
      <Voice disabled={busy||input.length>=700} onActive={mic} onText={x=>write(old=>(old+' '+x).trim().slice(0,700))}/>
        <button className="gSend" disabled={!input.trim()||busy||dictating} aria-label="Спросить наставника"><ArrowUp size={19}/></button>
    </form>}
   </dialog>
 </div>
}
