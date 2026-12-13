import {demoStudent} from './demoStudent'
import {useEffect,useRef,useState} from 'react'
import {ArrowLeft,ArrowRight,ArrowUp,BookOpen,BriefcaseBusiness,Check,ChevronRight,CircleHelp,Ellipsis,GraduationCap,History,Menu,PenLine,ShieldCheck,Sparkles,Type,X} from 'lucide-react'
import Voice from './Voice'
import {endConversation} from './sessionMetrics'
import Career,{Tuning} from './Career'
import Cabinet,{clearCabinetSession} from './Cabinet'
import {Resume} from './Mentor'
import ScoresImport from './ScoresImport'
import InterestDeck from './InterestDeck'
import Course from './Course'
import Sculpture from './Sculpture'
import {Sheet,Audit,AxisList,Logo,useAccess,Access,Progress,StageArt} from './GalleryUI'
import {makePlan,initial,interview,restore,sample,sensitive,stash,withProject} from './api'
import type {Session,Step,Profile,Answer,Survey,Journey,Track,Axis} from './api'

type Modal='help'|'history'|'reset'|'access'|'menu'|'audit'|'imports'|'sber'|'stage'|null
type Options={embedded?:boolean,onChoice?:(role:string)=>void,notify?:(r:Track)=>void,seed?:Partial<Profile>}
const titles:Record<string,string>={goal:'Цель',interest:'Интересы',experience:'Опыт',behavior:'В команде',values:'Приоритеты',clarify:'Уточнение',trial:'Пробная задача'}
const stages=[
 {id:'school',title:'Учусь в школе',Icon:BookOpen},
 {id:'student',title:'Учусь в вузе или колледже',Icon:GraduationCap},
 {id:'graduate',title:'Учёба уже позади',Icon:BriefcaseBusiness}
] as const
const names={contact:'Начало',education:'Знакомство',chat:'Беседа',review:'Твой профиль',results:'Направления'}
const warning=(e:unknown)=>e instanceof Error&&e.name==='Error'&&/[а-я]/i.test(e.message)?e.message:'Связь прервалась. Попробуй ещё раз.'
export default function App({embedded=false,onChoice,notify,seed}:Options){
 const blank:Session={...initial,person:{...initial.person,...seed},step:'chat'}
 const [s,setS]=useState<Session>(()=>embedded?blank:restore())
 const [nav,setNav]=useState<HTMLDivElement|null>(null)
 const [reason,setReason]=useState('restart')
 const [modal,open]=useState<Modal>(null)
 const [busy,working]=useState(false)
 const [dictating,mic]=useState(false)
 const [err,error]=useState('')
 const [edit,editing]=useState<string>()
 const [correction,correct]=useState('')
 const [full,showAll]=useState(false)
 const [rating,rate]=useState(s.step==='review'?(s.rating??0):0)
 const [tuning,setTuning]=useState<Axis>()
 const [undo,setUndo]=useState<Session>()
 const [branch,setBranch]=useState<{year:string,stage:'school'|'student',answer:Answer}>()
 const [isPlaying,play]=useState(false)
 const {access,toggle}=useAccess()
 const title=useRef<HTMLHeadingElement>(null)
 const answerBox=useRef<HTMLTextAreaElement>(null)
 const {person:p,step,answers,survey,draft,journey}=s
 const school=p.stage==='school'||p.year.endsWith('класс')
 const graduate=p.stage==='graduate'
 const collected=withProject(p,answers)
 const question=survey?.question
 const ready=!!survey&&!question
 const update=(patch:Partial<Session>)=>setS(prev=>({...prev,...patch}))
 function change(fields:Partial<Profile>){error('');setS(prev=>({...prev,person:{...prev.person,...fields}}))}
 const close=()=>open(null)
 const history=()=>{editing(undefined);correct('');error('');open('history')}
 useEffect(()=>{if(!embedded)stash(s===initial?s:{...s,rating})},[s,rating,embedded])
 useEffect(()=>{if(embedded){endConversation();void request([])}else if(s.step==='contact')endConversation()},[])
 useEffect(()=>{
   window.scrollTo({top:0,behavior:'instant'})
   title.current?.focus({preventScroll:true})
   document.title='Пульс · '+names[step]
 },[step,question?.id])
 useEffect(()=>{document.documentElement.toggleAttribute('data-simulation',isPlaying)
  document.documentElement.dataset.theme=access.contrast?'a11y-high-contrast':isPlaying?'simulation-dark':'gallery-light'
  return ()=>document.documentElement.removeAttribute('data-simulation')
 },[isPlaying,access.contrast])
 function go(next:Step){
   if(busy||dictating)return
   if(next==='review')rate(0)
   close();editing(undefined);error('');update({step:next})
 }
 function reset(){
   endConversation(reason);setReason('restart')
   close();error('');editing(undefined);correct('');mic(false);play(false);rate(0);setTuning(undefined);showAll(false);setUndo(undefined)
   try{for(const key of Object.keys(sessionStorage))if(/^pulse\.(lab|rehearsal|admission)\./.test(key))sessionStorage.removeItem(key)}catch{/* optional */}
   if(embedded){setS(blank);void request([],false,undefined,blank.person)}
   else{clearCabinetSession();setS(initial)}
 }
 function loadCabinet(next:Journey){
   endConversation()
   close();error('');editing(undefined);setUndo(undefined);play(false);mic(false)
   setS({...initial,person:{...initial.person,sber:p.sber,minor:next.plan.portrait?.minor},step:'results',journey:next,restored:true})
 }
 function begin(stage:Profile['stage'],demo=false){
   close();error('');mic(false);setUndo(undefined);showAll(false);rate(0)
   const prev=p.stage===stage
   const base=demo?{...sample,firstName:'',lastName:'',email:'',minor:false}:prev?p:{...initial.person,year:stage==='graduate'?'Выпускник':''}
   setS({...initial,person:{...base,stage,sber:p.sber},step:'education'})
 }
 async function request(list:Answer[],finish=false,after?:(r:Survey)=>Partial<Session>,profile=p){
   if(busy)return
   working(true);error('')
   try{
     const r=await interview(profile,list,finish)
     let next:Journey|undefined
     if(!r.question){
       const plan=await makePlan(profile,list,journey?.plan.portrait?.artSeed??journey?.legacyVisual)
       const done:Journey['done']={}
       for(const t of plan.tracks)done[t.id]=(journey?.done[t.id]??[]).filter(id=>t.steps.some(x=>x.id===id))
       next={plan,done,played:{},admission:journey?.admission}
       if(step==='review'&&journey)setUndo(s)
     }
     update({answers:list,journey:next,survey:r,draft:'',forward:[],step:r.question?'chat':'review',person:profile,...after?.(r)})
     editing(undefined);correct('');close()
   }catch(e){error(warning(e))}
   finally{working(false)}
 }
 async function previous(index:number){
    const original=answers[index]
    const saved=question?[{id:question.id,question:question.text,text:draft}]:[]
    const forward=[original,...saved,...(s.forward?.slice(1)??[])]
    await request(answers.slice(0,index),false,()=>({draft:original?.text||'',forward}))
 }
 const alert=err&&<div className="error" role="alert">{err}</div>
 const back=(onBack:()=>void)=><button type="button" className="gBack" disabled={busy||dictating} onClick={onBack}><ArrowLeft size={17}/>Назад</button>
 function choose(){
  return <section className="gPanel gWelcome" key="start">
    <div className="gOver"><span/> Карьерный навигатор</div>
    <h1 ref={title} tabIndex={-1}>На каком ты этапе?</h1>
    <p className="gIntro">Подберём профессии и первые шаги.</p>
    <div className="gStages">{stages.map(({id,title:label,Icon})=><button type="button" className="gStage" key={id} data-testid={'stage-'+id} onClick={()=>begin(id)}>
      <span className={'gIcon '+id}><Icon size={24}/></span>{label}<ArrowRight size={21}/></button>)}</div>
    <button className="gText gDemo" data-testid="demo" onClick={()=>begin('student',true)}><Sparkles size={16}/>Попробовать на примере</button>
  </section>
 }
 function education(){
  return <section className="gPanel" key="education">
   {back(()=>go('contact'))}
   <h1 ref={title} tabIndex={-1}>{school?'Расскажи о школе':graduate?'Что ты изучаешь или уже знаешь?':'Расскажи об учёбе'}</h1>
   <form onSubmit={e=>{e.preventDefault()
      if(!p.year)return error(school?'Выбери класс.':'Выбери курс.')
      if(sensitive(p.area))return error('Оставь только предметы и направление учёбы, без личных сведений.')
      if(p.minor===undefined)return error('Укажи, исполнилось ли тебе 18 лет.')
      void request(answers,ready)
   }}>
    <div className="gFields">
     {!graduate&&<Course school={school} value={p.year} onChange={year=>change({year})}/>}
     <label className="field">{school?'Предметы, кружки или олимпиады':'Направление учёбы'}
       <input value={p.area} name="area" autoComplete="off" maxLength={90} onChange={e=>change({area:e.target.value})} placeholder={school?'Математика, веду блог':'Можно пропустить'}/>
     </label>
    </div>
    <div className="gAge" role="group" aria-label="Возраст"><strong>Тебе уже есть 18?</strong><div className="gSegment">
      {[false,true].map(m=><button key={String(m)} type="button" data-testid={m?'minor':'adult'} aria-pressed={p.minor===m} onClick={()=>change({minor:m,guardian:false})}>{m?'Нет':'Да'}</button>)}
    </div></div>
    {p.minor&&<div className="gGuard"><button type="button" role="checkbox" aria-checked={!!p.guardian} data-testid="guardian" onClick={()=>change({guardian:!p.guardian})}><span>{p.guardian&&<Check size={16}/>}</span>Я законный представитель и разрешаю сохранить карту в кабинете</button><small>Без согласия можно пройти беседу в гостевом режиме.</small></div>}
    {!school&&<button className="gText gAttach" type="button" onClick={()=>open('imports')}><PenLine size={16}/>{p.tests||p.project?'Проверить опыт и баллы':'Добавить резюме или баллы тестов'}</button>}
    {alert}
    <button className="gPrimary" data-testid="next" disabled={busy}>{busy?'Готовим вопрос…':'Начать беседу'}<ArrowRight size={19}/></button>
   </form>
  </section>
 }
 function chat(){
    if(!question)return <section className="gPanel"><h2>{busy?'Начинаем беседу…':'Не удалось начать беседу'}</h2>{alert}{!busy&&<button className="link" onClick={()=>request([])}>Повторить</button>}</section>
    const n=answers.length
    const paired=question.examples.length>=4&&question.examples.every(v=>v.length<=42)
    const compact=question.id==='interest'&&question.examples.length===4&&question.examples.every(v=>v.length<=24)
    const insight=survey?.insights?.at(-1)
    const send=(value:string)=>{
      if(!value.trim()||busy||dictating)return
      if(sensitive(value)){error('Убери личные сведения из ответа. Для подбора хватит описания интересов и задач.');return}
      const grade=value.match(/(?:^|[\s,.])(?:я\s+(?:учусь\s+)?|учусь\s+)в\s+([5-9]|10|11)(?:-?м)?\s+класс[еа]?(?:$|[\s.,!?])/i)
      const course=value.match(/(?:^|[\s,.])(?:я\s+(?:учусь\s+)?|учусь\s+)на\s+([1-6])(?:-?м)?\s+курсе(?:$|[\s.,!?])/i)
      const year=grade?grade[1]+' класс':course?.[1]
      if(!embedded&&year&&p.year!==year){
        setBranch({year,stage:grade?'school':'student',answer:{id:question.id,question:question.text,text:value.trim()}})
        open('stage');return
      }
      const saved=s.forward??[]
      request([...answers,{id:question.id,question:question.text,text:value.trim()}],false,r=>{
        const same=saved[0]?.id===question.id&&saved[0]?.text.trim()===value.trim()
        return same&&saved[1]&&saved[1].id===r.question?.id?{draft:saved[1].text,forward:saved.slice(1)}:{}
      })
    }
    return <section className="gPanel gChat" key={question.id+String(n)} data-testid="interview">
      <div className="questionHead">
        <div className="gOver"><span/>{school&&question.id==='experience'?'Идея проекта':school&&question.id==='behavior'?'Что уже получается':titles[question.id]||'Уточнение'}</div>
        {insight&&<button type="button" className="lastFact" data-testid="last-fact" onClick={history} disabled={busy||dictating}
            title="Проверить и поправить вывод" aria-label={'Мои ответы. '+insight.label+' — '+insight.value}>
          <Check size={15}/><span aria-live="polite">{insight.label} · {insight.value.split(', ')[0]}</span><PenLine size={14}/>
        </button>}
      </div>
      <h1 ref={title} tabIndex={-1}>{question.text}</h1>
      <div className={'gChoices'+(paired?' paired':'')+(compact?' compact':'')}>{question.examples.map(ex=><button key={ex} data-testid="example" onClick={()=>send(ex)} disabled={busy||dictating}>{ex}<ChevronRight size={18}/></button>)}</div>
      <form className="gComposer" onSubmit={e=>{e.preventDefault();send(draft)}}>
       <textarea name="answer" aria-label="Твой ответ" maxLength={700} rows={1} placeholder="Или напиши ответ" value={draft} ref={answerBox}
         onChange={e=>{error('');update({draft:e.target.value})}} disabled={busy}
         onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit()}}}/>
       <Voice disabled={busy||draft.length>=700} onActive={mic} onText={value=>{
         setS(prev=>prev.step==='chat'&&prev.survey?.question?.id===question.id?{...prev,draft:[prev.draft,value].filter(Boolean).join(' ').slice(0,700)}:prev)
         error('');answerBox.current?.focus()
       }}/>
       <button data-testid="send" className="gSend" disabled={!draft.trim()||busy||dictating} aria-label="Отправить ответ"><ArrowUp size={21}/></button>
      </form>
      {alert}
      <div className="gFoot">
       {(!embedded||n>0)?back(()=>n?previous(n-1):go('education')):<span/>}
       {question.id==='interest'&&!busy&&!dictating&&<InterestDeck onApply={value=>{update({draft:value.slice(0,700)});error('');answerBox.current?.focus()}}/>}
       {busy?<span role="status">Сверяю с каталогом…</span>:!!n&&<button className="gText" disabled={dictating} onClick={history}><History size={16}/>Мои ответы</button>}
      </div>
    </section>
 }
 function review(){
  if(!survey||!journey)return null
  const editingAnswer=collected.find(a=>a.id===edit)
  const axes=journey.plan.portrait?.axes||[]
  const facts=survey.profile
  return <section className="gPanel gReview" data-testid="review" key="review">
    <div className="heroArt">
      <Sculpture axes={axes} seed={journey.plan.portrait?.artSeed??journey.legacyVisual} progress={1} still={access.still||access.contrast}/>
    </div>
    <div className="heroIntro">
    <div className="gOver"><span/>Профиль интересов</div>
    <h1 ref={title} tabIndex={-1}>Похоже на тебя?</h1>
    <p className="gIntro">По твоим ответам я собрал профиль. Выбери тему, чтобы проверить мой вывод.</p>
    <div className="gRating" role="group" aria-label="Оцени совпадение">
      {([5,3,1] as const).map((v,i)=><button type="button" key={v} data-testid={'match-'+v}
       disabled={busy||!!edit||dictating} aria-pressed={v===3?rating>1&&rating<5:v===rating} onClick={()=>{rate(v);showAll(false)}}>
       {['Да, это я','Частично','Не похоже'][i]}</button>)}
    </div>
    {!!rating&&rating!==5&&!full&&<div className="gFine">
       <label>Совпадение <span>{rating} из 5</span>
         <input type="range" min="1" max="5" step="1" value={rating} data-testid="match-slider" disabled={busy||dictating} onChange={e=>{const n=Number(e.target.value);rate(n);if(n===5)requestAnimationFrame(()=>document.querySelector<HTMLButtonElement>('[data-testid=confirm]')?.focus())}}/>
       </label>
    </div>}
    {tuning&&<Tuning key={tuning.id} journey={journey} track={journey.plan.tracks[0]} still={access.still||access.contrast} initialAxis={tuning} save={next=>{setUndo(s);update({journey:next});rate(0)}} close={()=>setTuning(undefined)}/>}
    {undo&&<div className="gFoot" role="status">Проверь обновлённый профиль<button className="gText" onClick={()=>{setS(undo);setUndo(undefined);editing(undefined);error('')}}>Отменить правку</button></div>}
    <div className="gReviewActions">
      {rating===5&&<button className="gPrimary" data-testid="confirm" disabled={busy||!!edit} onClick={()=>{update({step:'results',journey:{...journey,selected:undefined}});showAll(false);setUndo(undefined)}}>Показать направления<ArrowRight size={19}/></button>}
      <button className="gText" data-testid="review-edit" aria-expanded={full} disabled={busy||dictating} onClick={()=>{showAll(!full);editing(undefined);rate(0)}}><PenLine size={16}/>{full?'Скрыть ответы':'Уточнить ответы'}</button>
    </div>
    </div>
    <div className="heroTraits">
    {rating>0&&rating<5&&!full?<Tuning inline journey={journey} track={journey.plan.tracks[0]} still={access.still||access.contrast} close={()=>rate(0)}
        save={next=>{setUndo(s);update({journey:next});rate(0)}}/>:full||!axes.length?<div className="gReviewList">{facts.map(f=>{
      const a=collected.find(v=>v.id===f.id)
      return a&&<div key={f.id}>
        <small>{f.label}{f.id==='experience'&&p.project?' · Из профиля':''}</small>
        {editingAnswer&&edit===f.id?<form className="gEdit" onSubmit={e=>{e.preventDefault()
            if(!correction.trim()||dictating)return
            if(sensitive(correction)){error('Убери личные сведения из ответа.');return}
            if(edit==='experience'&&p.project)void request(answers,true,undefined,{...p,project:correction.trim()})
            else void request(answers.map(x=>x.id===edit?{...x,text:correction.trim()}:x),true)
         }}>
           <textarea aria-label={a.question} autoFocus value={correction} name="correction" rows={3} maxLength={700} required onChange={e=>correct(e.target.value)}/>
           <div className="gEditActions"><button type="submit" disabled={busy||dictating||!correction.trim()} className="send" data-testid="save-answer">Сохранить</button>
           <button type="button" className="link" disabled={busy||dictating} onClick={()=>{editing(undefined);error('')}}>Отмена</button>
           <Voice onText={x=>correct(v=>(v+' '+x).trim().slice(0,700))} onActive={mic} disabled={busy}/></div>
         </form>:<button data-testid="edit-answer" disabled={busy||dictating} onClick={()=>{editing(a.id);correct(a.text);error('')}}>{f.value}<PenLine size={16}/></button>}
      </div>
    })}</div>:<><h2>Твои интересы</h2><AxisList axes={axes} onCorrect={edit||busy?undefined:setTuning}/></>}
    {alert}
    </div>
  </section>
 }
 const progress=step==='contact'?0:step==='education'?.12:step==='chat'?Math.min(.93,.22+answers.length*.14):1
 const minor=journey?.plan.portrait?.minor??p.minor
 const Settings= <button className="gRound" data-testid="access" aria-label="Доступность" title="Доступность" onClick={()=>open('access')}><Type size={20}/></button>
 const stage=step==='contact'
 const result=step==='results'&&journey
 return <div className={'shell gallery'+(embedded?' embedded':'')+(isPlaying?' night':'')+(stage?' welcome':'')}>
   {!isPlaying&&<header className="gHeader">
     {demoStudent?<div className="demoIdentity" title="Используй вымышленные ответы. Выбери направление и разреши просмотр в личном кабинете."><Logo/><small>Тестовый студент</small></div>:<Logo/>}
     <div className="gNavSlot" ref={setNav}/>
     <div className="gToolbar">
       {Settings}
       {!embedded&&<Cabinet key={String(s.restored)} journey={journey} minor={minor} guardian={p.guardian} sber={p.sber} onRestore={loadCabinet} onGuardian={guardian=>change({guardian})} onSber={sber=>change({sber})}/>}
       <button className="gRound" data-testid="menu" aria-label="Меню" onClick={()=>open('menu')}><Menu size={20}/></button>
     </div>
     {!stage&&!result&&<Progress progress={progress}/>}
   </header>}
   <main className="gMain" aria-busy={busy}>
     {result?<><Career embedded={embedded} nav={nav} journey={result} save={journey=>update({journey})} restored={s.restored}
        notify={notify} onChoice={onChoice} edit={()=>{if(!s.restored){showAll(true);go('review')}}} reset={()=>open('reset')} refresh={()=>s.restored?open('reset'):request(answers,true,()=>({step:'results'}))}
        still={access.still||access.contrast} onPlaying={play} settings={Settings}/>{alert}</>:
        <div className={'gGrid '+(stage?'start':'')+' '+step}>
          {step!=='review'&&<div className="gArt">
            <StageArt stage={stage} progress={progress} label={step==='chat'?'Знакомимся':'Пульс'}>
              <Sculpture axes={journey?.plan.portrait?.axes} progress={progress} still={access.still||access.contrast}/>
            </StageArt>
          </div>}
          {stage?choose():step==='education'?education():step==='review'?review():chat()}
        </div>}
   </main>
   {modal==='menu'&&<Sheet title="Меню" close={close}><div className="gMenu">
     {!embedded&&!demoStudent&&<button data-testid="sber" onClick={()=>open('sber')}><img src="/mark.svg" width="21" alt=""/>Сбер ID · Демо{p.sber&&<Check size={18}/>}</button>}
     <button onClick={()=>open('help')}><CircleHelp/>Как это работает</button>
     <button onClick={()=>open('audit')}><ShieldCheck/>Данные и ИИ</button>
     {!embedded&&!demoStudent&&<><a href="/hr"><BriefcaseBusiness/>Для работодателей</a><a href="/demo.html" target="_blank" rel="noopener"><Ellipsis/>Демонстрация</a></>}
     {!stage&&<button disabled={busy||dictating} onClick={()=>open('reset')}><X/>Начать заново</button>}
    </div></Sheet>}
   {modal==='sber'&&<Sheet title="Сбер ID · Демо" close={close}>
      <p>Демонстрация подключения. Сервис не запрашивает документы, не обращается в банк и не подтверждает личность.</p>
      <button className="gPrimary" data-testid="sber-toggle" aria-pressed={!!p.sber} onClick={()=>change({sber:!p.sber})}>{p.sber?'Отключить':'Подключить Сбер ID'}</button>
      {p.sber&&<strong role="status">Демо-профиль подключён</strong>}
   </Sheet>}
   {modal==='access'&&<Sheet title="Доступность" close={close}><Access access={access} toggle={toggle}/></Sheet>}
   {modal==='audit'&&<Sheet title="Данные и ИИ" close={close}><Audit/></Sheet>}
   {modal==='imports'&&<Sheet title="Опыт и тесты" close={close}>
     <Resume onApply={value=>change({project:value})}/><ScoresImport onApply={value=>change({tests:true,results:value})}/>
     {p.project&&<p>{p.project} <button className="gText" onClick={()=>change({project:undefined})}>Убрать</button></p>}
     {p.tests&&<p>Логика {p.results?.logic??8}/10 · Числа {p.results?.numeric??9}/12 <button className="gText" onClick={()=>change({results:undefined,tests:false})}>Убрать</button></p>}
     <button className="gPrimary" onClick={close}>Готово</button>
   </Sheet>}
   {modal==='help'&&<Sheet title="Как это работает" close={close}>
     <ol className="gHow"><li>Выбери этап учёбы и расскажи об интересах. Отвечай текстом, голосом или выбери вариант.</li><li>Проверь выводы и попробуй рабочие ситуации в каждой профессии.</li><li>Выбери направление. В карте появятся задания и материалы для старта.</li></ol>
     <p>Черновик остаётся в этой вкладке. Для входа с другого устройства сохрани карту в кабинете.</p>
     <a className="link" href="/api/v1/guide.pdf" target="_blank" rel="noopener noreferrer">Инструкция в PDF</a>
   </Sheet>}
   {modal==='stage'&&branch&&<Sheet title="Изменить этап учёбы?" close={close}>
      <p>В анкете указан {p.year==='Выпускник'?'выпуск':school?p.year:p.year+' курс'}. Продолжить беседу для {branch.stage==='school'?'школьника':'студента'}?</p>
      <div className="gEditActions">
       <button className="gPrimary" data-testid="switch-stage" disabled={busy} onClick={()=>{
         const keep=branch.stage===p.stage?[...answers,branch.answer]:[...answers,branch.answer].filter(a=>!['experience','behavior','values'].includes(a.id))
         void request(keep,false,undefined,{...p,year:branch.year,stage:branch.stage,project:undefined,tests:false,results:undefined})
       }}>Перейти на {branch.stage==='school'?branch.year:branch.year+' курс'}</button>
       <button className="softAction" disabled={busy} onClick={()=>request([...answers,branch.answer])}>Оставить как есть</button>
      </div>
      {alert}
   </Sheet>}
   {modal==='history'&&<Sheet title="Мои ответы" close={()=>{editing(undefined);error('');close()}}>
     {[...collected].reverse().map(a=><div key={a.id} className="historyItem">
      <strong>{a.question}</strong>
      {edit===a.id?<form className="gEdit" onSubmit={e=>{e.preventDefault()
         if(sensitive(correction)){error('Убери личные сведения из ответа.');return}
         const list=answers.map(v=>v.id===a.id?{...v,text:correction.trim()}:v)
         const person=a.id==='experience'&&p.project?{...p,project:correction.trim()}:p
         void request(list,false,r=>r.question?.id===question?.id?{draft}:{},person)
      }}>
       <textarea autoFocus aria-label="Исправить ответ" maxLength={700} rows={2} value={correction} onChange={e=>{error('');correct(e.target.value)}}/>
       {alert}
       <div className="gEditActions"><button type="submit" className="gPrimary" disabled={busy||!correction.trim()}>Сохранить ответ</button>
         <button type="button" className="gText" disabled={busy} onClick={()=>{editing(undefined);error('')}}>Отмена</button></div>
      </form>:<>
        <button className="factEdit" disabled={busy} onClick={()=>{editing(a.id);correct(a.text);error('')}}>
          <span>{survey?.profile.find(x=>x.id===a.id)?.value??a.text}</span><PenLine size={16}/>
        </button>
        {survey?.insights?.filter(f=>f.id===a.id).map((f,i)=><small key={i}>{f.label} · {f.value} · {f.source}</small>)}
      </>}
     </div>)}
   </Sheet>}
   {modal==='reset'&&<Sheet title="Начать заново?" close={close}>
      <p>Беседа и результаты в этой вкладке будут удалены. Сохранённые в кабинете карты останутся.</p>
      {!s.restored&&!journey?.selected&&step!=='education'&&<label className="restartReason">Почему начинаешь заново?
         <select value={reason} onChange={event=>setReason(event.target.value)}>
          <option value="restart">Можно не отвечать</option><option value="unclear">Неясно, что делать</option><option value="irrelevant">Не подходят рекомендации</option><option value="time">Слишком долго</option><option value="technical">Что-то сломалось</option><option value="other">Другая причина</option>
         </select></label>}
      <div className="actions"><button type="button" className="primary" disabled={busy} onClick={reset}>Начать заново</button><button type="button" className="link" onClick={close}>Отмена</button></div>
   </Sheet>}
 </div>
}
